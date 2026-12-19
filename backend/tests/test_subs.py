"""v0.97.0 (batch 17, 15) forgotten subscriptions."""
import asyncio
from datetime import date

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


STATEMENT = """Date,Description,Amount,Balance
03/09/2026,NETFLIX.COM 8473*,-10.99,500
05/09/2026,Tesco Stores,-42.10,480
03/10/2026,NETFLIX.COM 2291*,-10.99,460
12/10/2026,Salary,1500.00,1960
03/11/2026,Netflix.com,-12.99,1900
14/11/2026,GYM DIRECT DEBIT,-30.00,1870
14/12/2026,GYM DIRECT DEBIT,-30.00,1840
01/06/2026,OldMag subscription,-5.00,2000
01/07/2026,OldMag subscription,-5.00,1995
"""


def test_finds_repeating_charges():
    from burrow import subs
    rows = subs.read_statement(STATEMENT)
    assert len(rows) == 8 and all(r["total"] > 0 for r in rows)  # the salary coming in is left out
    assert rows[0] == {"day": "2026-09-03", "shop": "NETFLIX.COM 8473*", "total": 10.99}
    found = {s["key"]: s for s in subs.find(rows, today=date(2026, 12, 18))}
    assert subs.payee("NETFLIX.COM 8473*") == subs.payee("Netflix.com") == "netflix"
    n = found["netflix"]
    assert n["every"] == "month" and n["times"] == 3 and n["price_up"] == 2.0 and not n["stopped"]
    assert n["per_year"] == round(12.99 * 12, 2) and n["next"] == "2026-12-03"
    assert found["gym"]["every"] == "month" and not found["gym"]["stopped"]
    assert found["oldmag"]["stopped"]  # no charge since July
    assert "tesco stores" not in found
    assert "price went up" in subs.summary(list(found.values()))


def test_statement_chat_card_and_buttons(client, monkeypatch):
    from burrow import chatfirst, db, everyday, flows, subs

    class Dec10(subs.date):  # the statement's charges are "current" on this day, whatever day the tests run
        @classmethod
        def today(cls):
            return cls(2026, 12, 10)
    monkeypatch.setattr(subs, "date", Dec10)
    assert client.post("/api/everyday/statement", json={"text": "hello,world\n1,2"}).status_code == 422
    r = client.post("/api/everyday/statement", json={"text": STATEMENT}).json()
    assert r == {"read": 8, "added": 8}
    assert client.post("/api/everyday/statement", json={"text": STATEMENT}).json()["added"] == 0  # no doubles
    got = client.get("/api/everyday/subscriptions").json()
    assert {"netflix", "gym"} <= {s["key"] for s in got["subs"]}
    conv = db.create_conversation("subs", None, "")
    out = asyncio.run(subs._a_find({}, {"cid": conv["id"]}))
    assert "repeating charge" in out and "card under your reply" in out
    f = flows.get(db.get_conversation(conv["id"])["settings"]["flows_pending"][-1])
    labels = [o["label"] for o in flows.view(f)["choice"]["options"]]
    assert labels[-1] == "They're all fine" and any("cancel" in x.lower() for x in labels)
    i = next(i for i, x in enumerate(labels) if "Netflix" in x or "NETFLIX" in x)
    note = asyncio.run(chatfirst.act_choice(f, i))
    assert "to-do" in str(note) and any("Cancel" in t["text"] for t in everyday.todos())
    client.post("/api/everyday/subscriptions/keep", json={"key": "gym", "keep": True})
    assert next(s for s in client.get("/api/everyday/subscriptions").json()["subs"] if s["key"] == "gym")["kept"]
    from burrow import agent
    assert agent.wants("can you find my forgotten subscriptions?") and "find_subscriptions" in agent.ACTIONS


def test_card_statement_with_plus_amounts():
    from burrow import subs
    rows = subs.read_statement("Date,Description,Amount\n2026-10-05,SPOTIFY,11.99\n2026-11-05,SPOTIFY,11.99\n")
    assert [r["total"] for r in rows] == [11.99, 11.99]
