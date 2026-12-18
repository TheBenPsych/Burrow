"""v0.97.0 (batch 17, idea 15): forgotten subscriptions.

Burrow looks through the spending it knows about (receipts, things typed in, and bank statements the user drops in a
chat or on the Spending page) and finds charges that repeat: the same payee for about the same amount every week,
month, three months or year. It lists each one with what it costs a year and when it's next due, flags ones whose
price went up, and offers to put "cancel X" on the to-do list. Everything stays on this PC; nothing goes online.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, timedelta
from statistics import median
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db, everyday

router = APIRouter()
KEEP_KEY = "subs_kept"

# (name, days between charges, how far off a gap may be)
PERIODS = [("week", 7, 1.5), ("month", 30.4, 4), ("3 months", 91, 8), ("year", 365, 12)]
PER_YEAR = {"week": 52, "month": 12, "3 months": 4, "year": 1}
NOISE = re.compile(r"\b(direct debit|dd|card payment|payment|purchase|pos|visa|debit|recurring|subscription|sub|"
                   r"ref|www|com|co|uk|inc|ltd|llc|gmbh|online|bill|monthly|annual|to|from)\b|[^a-z ]", re.I)


def payee(name: str) -> str:
    """A shop or payee name made comparable: "NETFLIX.COM 8473*" and "Netflix" are the same."""
    words = NOISE.sub(" ", (name or "").lower()).split()
    return " ".join(w for w in words if len(w) > 1)[:40]


def _day(s: str) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def _period(gaps: list[int]) -> str:
    if not gaps:
        return ""
    g = median(gaps)
    for name, days, slack in PERIODS:
        if abs(g - days) <= slack and all(abs(x - days) <= slack * 2.5 for x in gaps):
            return name
    return ""


def find(rows: list[dict[str, Any]], today: date | None = None) -> list[dict[str, Any]]:
    """Repeating charges in spending rows ({day, shop, total}). Newest-costliest first."""
    today = today or date.today()
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        key, d = payee(r.get("shop", "")), _day(r.get("day", ""))
        try:
            amount = abs(float(r.get("total") or 0))
        except (TypeError, ValueError):
            continue
        if key and d and amount > 0:
            groups.setdefault(key, []).append({"day": d, "total": round(amount, 2), "shop": r.get("shop", "")})
    kept = set(db.get_setting(KEEP_KEY, []) or [])
    out = []
    for key, charges in groups.items():
        charges.sort(key=lambda c: c["day"])
        typical = median(c["total"] for c in charges)
        same = [c for c in charges if abs(c["total"] - typical) <= max(1.0, typical * 0.2)]
        days = sorted({c["day"] for c in same})
        if len(days) < 2:
            continue
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        every = _period(gaps)
        if not every or (every == "week" and len(days) < 3):
            continue
        last = same[-1]
        nxt = last["day"] + timedelta(days=round(dict((p[0], p[1]) for p in PERIODS)[every]))
        late = (today - nxt).days
        first_amt, last_amt = same[0]["total"], last["total"]
        out.append({
            "key": key, "name": last["shop"] or key, "amount": last_amt, "every": every, "times": len(same),
            "first": same[0]["day"].isoformat(), "last": last["day"].isoformat(), "next": nxt.isoformat(),
            "per_year": round(last_amt * PER_YEAR[every], 2),
            "price_up": round(last_amt - first_amt, 2) if last_amt > first_amt * 1.04 else 0,
            "stopped": late > max(7, dict((p[0], p[1]) for p in PERIODS)[every] * 0.5),
            "kept": key in kept,
        })
    out.sort(key=lambda s: (s["stopped"], s["kept"], -s["per_year"]))
    return out


def all_rows() -> list[dict[str, Any]]:
    return everyday._rows("SELECT day, shop, total FROM spending ORDER BY day")


def summary(subs: list[dict[str, Any]]) -> str:
    live = [s for s in subs if not s["stopped"]]
    if not subs:
        return ("No repeating charges found yet. Burrow needs at least two charges from the same place, so add a few "
                "months of a bank statement (a .csv from your bank's website) in a chat or on Helpers → Spending.")
    lines = [f"Found {len(live)} repeating charge{'s' if len(live) != 1 else ''}, about "
             f"{sum(s['per_year'] for s in live):.2f} a year in all:"]
    for s in live[:15]:
        extra = []
        if s["price_up"]:
            extra.append(f"price went up by {s['price_up']:.2f}")
        if s["kept"]:
            extra.append("you said keep it")
        lines.append(f"- {s['name']}: {s['amount']:.2f} every {s['every']} ({s['per_year']:.2f} a year), "
                     f"seen {s['times']} times, next about {s['next']}" + (f" ({'; '.join(extra)})" if extra else ""))
    gone = [s for s in subs if s["stopped"]]
    if gone:
        lines.append("Looks stopped already (no charge when one was due): " + ", ".join(s["name"] for s in gone[:6]))
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------- bank statements

DATE_COL = re.compile(r"date|posted|when", re.I)
NAME_COL = re.compile(r"desc|payee|merchant|name|details|narrative|memo|transaction|reference|counterparty", re.I)
OUT_COL = re.compile(r"debit|paid out|money out|withdraw|spent|out\b", re.I)
IN_COL = re.compile(r"credit|paid in|money in|deposit|\bin\b", re.I)
AMT_COL = re.compile(r"amount|value|sum|total", re.I)


def _date_any(s: str, dmy: bool) -> date | None:
    s = s.strip()
    m = re.match(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.match(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", s)
        if not m:
            return None
        a, b, y = map(int, m.groups())
        y += 2000 if y < 100 else 0
        d, mo = (a, b) if dmy else (b, a)
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def _money(s: str) -> float | None:
    t = re.sub(r"[^\d.,()-]", "", s or "")
    if not t:
        return None
    neg = t.startswith("-") or t.startswith("(")
    t = t.strip("()-")
    if re.search(r",\d{2}$", t) and "." not in t[-3:]:
        t = t.replace(".", "").replace(",", ".")
    t = t.replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def read_statement(text: str) -> list[dict[str, Any]]:
    """Money going out in a bank statement CSV: [{day, shop, total}]. Works with most banks' columns."""
    sample = text[:4000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    head_i = next((i for i, r in enumerate(rows[:15]) if any(DATE_COL.search(c) for c in r)
                   and any(NAME_COL.search(c) for c in r)), -1)
    if head_i < 0:
        raise ValueError("That doesn't look like a bank statement: Burrow needs columns for the date, who was paid and "
                         "the amount.")
    head = [c.strip() for c in rows[head_i]]

    def col(rx: re.Pattern[str], skip: set[int] = frozenset()) -> int:  # type: ignore[assignment]
        return next((i for i, c in enumerate(head) if rx.search(c) and i not in skip), -1)
    di = col(DATE_COL)
    ni = col(NAME_COL, {di})
    oi, ii = col(OUT_COL, {di, ni}), col(IN_COL, {di, ni})
    ai = col(AMT_COL, {di, ni, oi, ii})
    if ai < 0 and oi < 0:
        raise ValueError("Burrow couldn't find the amount column in that statement.")
    body = [r for r in rows[head_i + 1:] if len(r) > max(di, ni)]
    dmy = not any(re.match(r"\d{1,2}[-/.](1[3-9]|2\d|3[01])[-/.]", r[di].strip()) for r in body)
    # card statements (Amex and others) list what you spent as plus amounts and payments to the card as minus
    plus_is_spend = oi < 0 <= ai and not any((_money(r[ai]) or 0) < 0 for r in body if ai < len(r))
    out = []
    for r in body:
        d = _date_any(r[di], dmy)
        if not d:
            continue
        if oi >= 0 and oi < len(r) and (v := _money(r[oi])):
            amount = abs(v)
        elif ai >= 0 and ai < len(r) and (v := _money(r[ai])) is not None and (v > 0 if plus_is_spend else v < 0):
            amount = abs(v)
        else:
            continue  # money coming in
        out.append({"day": d.isoformat(), "shop": r[ni].strip()[:120], "total": round(amount, 2)})
    return out


def add_statement(text: str) -> dict[str, int]:
    got = read_statement(text)
    have = {(r["day"], r["shop"], round(float(r["total"]), 2)) for r in all_rows()}
    added = 0
    for r in got:
        if (r["day"], r["shop"], r["total"]) not in have:
            everyday.add_spend(r["day"], r["shop"], r["total"], "Other", note="From a bank statement")
            have.add((r["day"], r["shop"], r["total"]))
            added += 1
    return {"read": len(got), "added": added}


# ---------------------------------------------------------------------------------------------- chat tool

def _statement_in_chat(cid: str) -> str:
    from . import attachments
    for m in reversed(db.list_messages(cid)[-12:]):
        for a in attachments.of(m):
            if str(a.get("name", "")).lower().endswith((".csv", ".tsv")):
                return attachments.text_of(cid, a.get("id", ""))
    return ""


async def _a_find(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    cid = ctx.get("cid") or ""
    note = ""
    text = _statement_in_chat(cid) if cid else ""
    if text:
        try:
            got = add_statement(text)
            note = f"Read the bank statement in this chat: {got['read']} payments out, {got['added']} new.\n"
        except ValueError as e:
            note = f"{e}\n"
    subs = find(all_rows())
    out = note + summary(subs)
    live = [s for s in subs if not s["stopped"] and not s["kept"]][:3]
    if cid and live:
        from .chatfirst import _card
        opts = [{"label": f"Remind me to cancel {s['name'][:30]}",
                 "detail": f"{s['amount']:.2f} every {s['every']}, next about {s['next']}",
                 "cost": f"{s['per_year']:.2f} a year", "do": {"type": "subs_cancel", "value": s["key"]}} for s in live]
        opts.append({"label": "They're all fine", "detail": "Burrow won't raise these again.",
                     "do": {"type": "subs_keep", "value": json.dumps([s["key"] for s in live])}})
        _card(cid, "Any of these you don't use any more?", opts, recommended=len(opts) - 1, kind="ask",
              context="Repeating charges found in your spending.",
              why="Only you know which ones you still use.")
        out += "\nA card under your reply lets the user pick one to cancel. Don't list the options again."
    return out


def act(kind: str, value: str) -> str:
    """The card's buttons (chatfirst.act_choice sends subs_* here)."""
    if kind == "subs_keep":
        try:
            keys = [str(k) for k in json.loads(value)]
        except ValueError:
            keys = []
        db.set_setting(KEEP_KEY, sorted(set(db.get_setting(KEEP_KEY, []) or []) | set(keys)))
        return "Noted. Burrow won't raise those again."
    s = next((x for x in find(all_rows()) if x["key"] == value), None)
    if not s:
        return "Burrow can't find that charge any more."
    everyday.add_todo(f"Cancel {s['name']} ({s['amount']:.2f} every {s['every']}, next about {s['next']})", "To-do",
                      (date.fromisoformat(s["next"]) - timedelta(days=3)).isoformat())
    return f"Added \"Cancel {s['name']}\" to your to-do list, due 3 days before the next charge."


ACTIONS = {
    "find_subscriptions": {
        "fn": _a_find, "changes": False, "say": "Looking for repeating charges",
        "desc": "Find subscriptions and other repeating charges in the user's spending (and in a bank statement .csv "
                "attached to this chat): what each costs a year, when it's next due, price rises. Offers a card to "
                "put 'cancel X' on the to-do list.",
        "params": {}, "required": []},
}
WANTS = r"subscriptions?|recurring|repeat(ing)? (charges?|payments?)|direct debits?|bank statement|standing orders?"


# ---------------------------------------------------------------------------------------------- API

class StatementIn(BaseModel):
    text: str = Field(..., max_length=5_000_000)


@router.get("/api/everyday/subscriptions")
def api_subs() -> dict[str, Any]:
    subs = find(all_rows())
    live = [s for s in subs if not s["stopped"]]
    return {"subs": subs, "per_year": round(sum(s["per_year"] for s in live), 2)}


@router.post("/api/everyday/statement")
def api_statement(body: StatementIn) -> dict[str, int]:
    try:
        return add_statement(body.text)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


class SubIn(BaseModel):
    key: str = Field(..., max_length=60)
    keep: bool = True


@router.post("/api/everyday/subscriptions/keep")
def api_keep(body: SubIn) -> dict[str, bool]:
    kept = set(db.get_setting(KEEP_KEY, []) or [])
    kept = kept | {body.key} if body.keep else kept - {body.key}
    db.set_setting(KEEP_KEY, sorted(kept))
    return {"ok": True}


@router.post("/api/everyday/subscriptions/remind")
def api_remind(body: SubIn) -> dict[str, str]:
    return {"note": act("subs_cancel", body.key)}
