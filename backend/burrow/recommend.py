"""Recommended setups: the best model combo for a kind of project on your graphics card.

The list lives in recommendations.json. Burrow ships a copy, and once a day it fetches the newest copy from GitHub
(main branch), so picks can improve without an app update. A downloaded copy is only used when it is valid, made for
this version of the file format, and not older than the copy that came with the app.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import httpx

from . import config, db, downloads, families, fit, gpu, helper, hf, images

SCHEMA = 1
BUNDLED_FILE = Path(__file__).with_name("recommendations.json")
CACHE_FILE = config.DATA_DIR / "recommendations.json"
REMOTE_PATH = "backend/burrow/recommendations.json"
REFRESH_S = 24 * 3600
SLOTS = ("chat", "image", "lora", "video_fast", "video_quality")
ROLES = {"chat": ("chat",), "image": ("image",), "lora": ("lora",), "video_fast": ("video",),
         "video_quality": ("video",)}

transport: httpx.AsyncBaseTransport | None = None  # tests can swap in a fake GitHub
_lock = asyncio.Lock()
_state: dict[str, Any] = {"data": None, "source": "", "checked_at": 0.0, "error": ""}


class RecError(RuntimeError):
    pass


# ---------------- loading and checking the file ----------------

KNOWN_ROLES = ("chat", "image", "lora", "video")


def drop_future(data: Any) -> Any:
    """The list without the model kinds and slots this Burrow doesn't know yet (v0.88.2).

    The list on GitHub is read by every Burrow, old and new. When a newer Burrow adds a model kind (for example
    picture-to-3D models) or a new slot, older ones skip those entries instead of throwing the whole list away.
    """
    if not isinstance(data, dict) or not isinstance(data.get("models"), dict):
        return data
    gone = {k for k, m in data["models"].items() if isinstance(m, dict) and isinstance(m.get("role"), str)
            and m["role"] not in KNOWN_ROLES}  # anything else odd is left for validate() to report
    future_slot = any(isinstance(s, dict) and any(isinstance(p, dict) and isinstance(p.get("slot"), str)
                                                  and p["slot"] not in SLOTS for p in s.get("picks", []))
                      for s in data.get("setups", []) or [])
    if not gone and not future_slot:
        return data

    def keep(p: Any) -> bool:
        return not (isinstance(p, dict) and (p.get("model") in gone or (isinstance(p.get("slot"), str)
                                                                         and p["slot"] not in SLOTS)))
    models = {k: ({**m, "fallbacks": [f for f in m["fallbacks"] if f not in gone]}
                  if isinstance(m, dict) and isinstance(m.get("fallbacks"), list) else m)
              for k, m in data["models"].items() if k not in gone}
    out = {**data, "models": models}
    if isinstance(data.get("setups"), list):
        out["setups"] = [{**s, **{k: [x for x in s[k] if x not in gone] for k in ("alternatives", "chat_alternatives")
                                  if isinstance(s.get(k), list)},
                          **({"picks": [p for p in s["picks"] if keep(p)]} if isinstance(s.get("picks"), list) else {})}
                         if isinstance(s, dict) else s for s in data["setups"]]
    if isinstance(data.get("ram_picks"), list):
        out["ram_picks"] = [r for r in data["ram_picks"] if not isinstance(r, dict) or r.get("model") not in gone]
    return out


def validate(data: Any) -> list[str]:
    """Problems that make a recommendations file unusable (empty list = fine)."""
    if not isinstance(data, dict):
        return ["not an object"]
    errs: list[str] = []
    if data.get("schema") != SCHEMA:
        errs.append(f"schema must be {SCHEMA}")
    if not isinstance(data.get("revision"), int):
        errs.append("revision must be a whole number")
    models = data.get("models")
    tiers = data.get("tiers")
    projects = data.get("projects")
    setups = data.get("setups")
    if not isinstance(models, dict) or not isinstance(tiers, list) or not isinstance(projects, list) \
            or not isinstance(setups, list):
        return errs + ["models, tiers, projects and setups are required"]
    for key, m in models.items():
        if not isinstance(m, dict) or m.get("role") not in KNOWN_ROLES:
            errs.append(f"model {key}: bad role")
            continue
        src = m.get("source")
        if src == "hf" and m["role"] == "chat" and not (m.get("repo") and m.get("quants")):
            errs.append(f"model {key}: chat models need repo and quants")
        elif src == "hf" and m["role"] != "chat" and not (m.get("repo") and (m.get("path") or m.get("match"))):
            errs.append(f"model {key}: needs repo and path or match")
        elif src == "civitai" and not isinstance(m.get("civitai_model"), int):
            errs.append(f"model {key}: needs civitai_model")
        elif src not in ("hf", "civitai", "soon"):
            errs.append(f"model {key}: unknown source")
        for fb in m.get("fallbacks", []):
            if fb not in models:
                errs.append(f"model {key}: unknown fallback {fb}")
    tier_ids = {t.get("id") for t in tiers if isinstance(t, dict)}
    project_ids = {p.get("id") for p in projects if isinstance(p, dict)}
    seen = set()
    for s in setups:
        if not isinstance(s, dict):
            errs.append("setup is not an object")
            continue
        sid = (s.get("project"), s.get("tier"), s.get("variant"))
        if s.get("project") not in project_ids or s.get("tier") not in tier_ids \
                or s.get("variant") not in ("uncensored", "standard"):
            errs.append(f"setup {sid}: unknown project, tier or variant")
        if sid in seen:
            errs.append(f"setup {sid}: listed twice")
        seen.add(sid)
        for p in s.get("picks", []):
            if p.get("slot") not in SLOTS or p.get("model") not in models:
                errs.append(f"setup {sid}: bad pick {p}")
            elif models[p["model"]]["role"] not in ROLES[p["slot"]]:
                errs.append(f"setup {sid}: {p['model']} can't fill the {p['slot']} slot")
        inst = s.get("instant")  # v1.2.1 optional "instant pictures" choice
        if inst is not None and not (isinstance(inst, dict) and inst.get("picks")):
            errs.append(f"setup {sid}: instant needs picks")
        for p in (inst.get("picks") or []) if isinstance(inst, dict) else []:
            if p.get("slot") not in SLOTS or p.get("model") not in models \
                    or models[p["model"]]["role"] not in ROLES[p["slot"]]:
                errs.append(f"setup {sid}: bad instant pick {p}")
        for a in s.get("alternatives", []):
            if a not in models:
                errs.append(f"setup {sid}: unknown alternative {a}")
        for a in s.get("chat_alternatives", []):  # v0.55.0: other chat models for the same job
            if a not in models or models[a]["role"] != "chat":
                errs.append(f"setup {sid}: bad chat alternative {a}")
    for r in data.get("ram_picks", []) or []:  # v0.83.5: bigger models that keep some experts in normal RAM
        if not isinstance(r, dict) or r.get("tier") not in tier_ids or r.get("variant") not in ("uncensored", "standard") \
                or r.get("model") not in models or models[r["model"]]["role"] != "chat" \
                or not models[r["model"]].get("experts"):
            errs.append(f"ram pick {r}: needs a tier, a variant and an expert chat model")
    return errs


def _read(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    data = drop_future(data)
    return data if not validate(data) else None


def bundled() -> dict[str, Any]:
    data = json.loads(BUNDLED_FILE.read_text(encoding="utf-8"))
    errs = validate(data)
    if errs:  # a broken bundled file is a bug; tests catch it
        raise RuntimeError("recommendations.json: " + "; ".join(errs[:5]))
    return data


# v0.75.2: PCs with no separate graphics card. The list on GitHub only knows card sizes (older Burrows read the same
# file), so this tier is added here, in memory: the chat-only setups of the smallest card, with a small model that a
# processor can run at a usable speed.
NO_CARD = {"id": "cpu", "label": "No graphics card", "min_gb": 0,
           "examples": "Laptops and office PCs: chat runs on the processor (pictures and clips need a graphics card)"}
NO_CARD_MODEL = "qwen35-4b"
NO_CARD_CTX = 8192


def plus_no_card(data: dict[str, Any]) -> dict[str, Any]:
    if NO_CARD_MODEL not in data.get("models", {}) or any(t.get("id") == "cpu" for t in data["tiers"]):
        return data
    smallest = min(data["tiers"], key=lambda t: t["min_gb"])["id"]
    extra = []
    for s in data["setups"]:
        if s.get("tier") != smallest or s.get("mode") != "chat_only" or s.get("variant") != "standard":
            continue
        extra.append({**s, "tier": "cpu", "picks": [{"slot": "chat", "model": NO_CARD_MODEL}],
                      "chat": {**(s.get("chat") or {}), "ctx": NO_CARD_CTX}, "alternatives": [],
                      "chat_alternatives": [p["model"] for p in s.get("picks", []) if p.get("slot") == "chat"],
                      "summary": "A small, quick model that runs on the processor. " + s.get("summary", ""),
                      "tips": ["Without a graphics card replies are slower: a few words a second. Bigger models "
                               "work too if you have the RAM, only slower still."]})
    if not extra:
        return data
    return {**data, "tiers": [NO_CARD, *data["tiers"]], "setups": [*data["setups"], *extra]}


LIGHT_RAM_MB = 34 * 1024  # v1.0.4: PCs with this much RAM or less get the INT8 copy of a picture model as main pick
LIGHT_SUFFIX = "-int8"


def light_picks(data: dict[str, Any], ram_total_mb: int) -> dict[str, Any]:
    """v1.0.4 (methods check-up: swaps from chat to pictures took 87-112 s on a 32 GB PC, 67 s of it reading the
    12 GB Z-Image file): where a picture model has an INT8 copy in the list ("<key>-int8", half the size), PCs with
    32 GB of RAM or less get the copy as the main pick and the full one moves to the other picks."""
    if not ram_total_mb or ram_total_mb > LIGHT_RAM_MB:
        return data
    models = data.get("models", {})
    light = {k: k + LIGHT_SUFFIX for k, m in models.items()
             if m.get("role") == "image" and (k + LIGHT_SUFFIX) in models}
    if not light:
        return data
    setups = []
    for st in data["setups"]:
        picks = st.get("picks", [])
        swapped = [p["model"] for p in picks if p.get("model") in light]
        if not swapped:
            setups.append(st)
            continue
        alts = [a for a in st.get("alternatives", []) if a not in {light[k] for k in swapped}]
        setups.append({**st, "picks": [{**p, "model": light.get(p["model"], p["model"])} for p in picks],
                       "alternatives": [*swapped, *[a for a in alts if a not in swapped]]})
    return {**data, "setups": setups}


def _ram_total_mb() -> int:
    try:
        from . import warm
        return int(warm.ram().get("total_mb") or 0)
    except Exception:  # noqa: BLE001
        return 0


def current() -> dict[str, Any]:
    """The newest valid list we have: the downloaded copy if it's at least as new as the bundled one."""
    if _state["data"] is None:
        base = bundled()
        cached = _read(CACHE_FILE)
        if cached and cached["revision"] >= base["revision"]:
            _state.update(data=light_picks(plus_no_card(cached), _ram_total_mb()), source="downloaded")
            try:
                _state["checked_at"] = CACHE_FILE.stat().st_mtime
            except OSError:
                pass
        else:
            _state.update(data=light_picks(plus_no_card(base), _ram_total_mb()), source="built in")
    return _state["data"]


async def refresh(force: bool = False) -> dict[str, Any]:
    """Fetch the newest list from GitHub (at most once a day unless forced). Never raises."""
    data = current()
    if not force and time.time() - _state["checked_at"] < REFRESH_S:
        return data
    async with _lock:
        if not force and time.time() - _state["checked_at"] < REFRESH_S:
            return _state["data"]
        from . import updater  # same GitHub repo and branch the app updates from
        _state["checked_at"] = time.time()
        try:
            async with httpx.AsyncClient(
                base_url="https://api.github.com", timeout=15, transport=transport, follow_redirects=True,
                headers={"Accept": "application/vnd.github.raw", "User-Agent": f"{config.APP_NAME}/{config.VERSION}"},
            ) as c:
                r = await c.get(f"/repos/{updater.REPO}/contents/{REMOTE_PATH}", params={"ref": updater.BRANCH})
            if r.status_code != 200:
                raise RecError(f"GitHub answered {r.status_code}")
            new = r.json() if r.headers.get("content-type", "").startswith("application/json") else json.loads(r.text)
            new = drop_future(new)
            errs = validate(new)
            if errs:
                raise RecError("the newest list has a problem (" + errs[0] + ")")
            if new["revision"] >= _state["data"]["revision"]:
                CACHE_FILE.write_text(json.dumps(new, indent=1), encoding="utf-8")
                _state.update(data=light_picks(plus_no_card(new), _ram_total_mb()), source="downloaded")
            _state["error"] = ""
        except (httpx.HTTPError, ValueError, RecError, OSError) as e:
            _state["error"] = f"Couldn't get the newest recommendations ({e}). Using the saved list."
        return _state["data"]


# ---------------- picking for your GPU ----------------

def tier_for(gpu_status: dict[str, Any], data: dict[str, Any]) -> dict[str, Any] | None:
    """The biggest tier your card reaches (None if the card couldn't be read)."""
    if not gpu_status.get("available"):
        # v0.75.2: a PC that surely has no separate card gets the "No graphics card" picks
        return next((t for t in data["tiers"] if t["id"] == "cpu"), None) if gpu_status.get("no_card") else None
    gb = gpu_status.get("total_mb", 0) / 1024
    cards = [t for t in data["tiers"] if t["id"] != "cpu"]
    ok = [t for t in cards if gb + 0.75 >= t["min_gb"]]  # an "8 GB" card reports a little under 8
    return max(ok, key=lambda t: t["min_gb"]) if ok else min(cards, key=lambda t: t["min_gb"])


def _installed_civitai(model_id: int) -> dict[str, Any] | None:
    for kind in ("checkpoint", "diffusion_model", "lora"):
        for m in db.list_models(kind):
            if (m.get("meta") or {}).get("civitai_model") == model_id:
                return m
    return None


def _installed_llm(m: dict[str, Any]) -> dict[str, Any] | None:
    prefix = downloads.repo_dir(m["repo"]) + "/"
    quants = [q.upper() for q in m["quants"]]
    for x in db.list_models("llm"):
        if x["repo"] == m["repo"] or (x["files"] and x["files"][0].startswith(prefix)):
            if hf.quant_label(x["files"][0]) in quants:
                return x
    return None


def installed(model: dict[str, Any]) -> dict[str, Any] | None:
    if model["source"] == "civitai":
        return _installed_civitai(model["civitai_model"])
    if model["source"] != "hf":
        return None
    if model["role"] == "chat":
        return _installed_llm(model)
    if model.get("path"):
        return db.get_model(downloads.model_id_for(model["repo"], model["path"]))
    for kind in ("checkpoint", "diffusion_model", "lora"):  # matched by name
        for x in db.list_models(kind):
            if x["repo"] == model["repo"] and model["match"].lower() in x["files"][0].lower():
                return x
    return None


def _fit(model: dict[str, Any], ctx: int, budget_mb: int) -> str:
    if model["source"] == "soon":
        return "soon"
    if model["role"] == "chat":
        kv = model.get("kv_kb_per_token")
        # v0.48.0: gpu_gb = what goes on the graphics card when part of the download stays on the disk (Qwen4)
        size, kvb = int(model.get("gpu_gb", model.get("size_gb", 0)) * 1024 ** 3), int(kv * 1024) if kv else None
        need = fit.estimate_mb(size, ctx, kvb)
        if fit.classify(need, budget_mb) == "too_big" and fit.auto_fit(size, ctx, kvb, budget_mb):
            return "tight"  # Burrow fits it on load (8-bit KV cache / smaller context), so never call it too big
        if fit.classify(need, budget_mb) == "too_big" and model.get("experts"):
            from . import llm, warm  # a mixture-of-experts model can keep some experts in normal RAM
            info = {"experts": model["experts"], "layers": model.get("layers", 40)}
            if llm.moe_spill(info, size, ctx, kvb, budget_mb, warm.ram().get("available_mb", 0)):
                return "tight"
    else:
        need = int(model.get("vram_gb", model.get("size_gb", 0) + 1.5) * 1024)
    return fit.classify(need, budget_mb)


def _card_gb(model: dict[str, Any], ctx: int) -> float:
    """v0.83.6: about how much of the graphics card this chat model takes on this PC at the setup's memory size."""
    if model["role"] != "chat" or model["source"] == "soon":
        return 0.0
    kv = model.get("kv_kb_per_token")
    size = int(model.get("gpu_gb", model.get("size_gb", 0)) * 1024 ** 3)
    return round(fit.estimate_mb(size, ctx, int(kv * 1024) if kv else None) / 1024, 1)


def _model_out(key: str, model: dict[str, Any], ctx: int, budget_mb: int) -> dict[str, Any]:
    have = installed(model)
    return {
        "key": key, "name": model.get("name", key), "role": model["role"], "source": model["source"],
        "repo": model.get("repo", ""), "civitai_model": model.get("civitai_model"),
        "quant": (model.get("quants") or [""])[0], "size_gb": model.get("size_gb", 0),
        "family": model.get("family", ""), "uncensored": bool(model.get("uncensored")),
        "why": model.get("why", ""), "link": model.get("link", ""), "soon": model["source"] == "soon",
        "installed": bool(have), "installed_id": have["id"] if have else None,
        "fit": _fit(model, ctx, budget_mb),
        "card_gb": _card_gb(model, ctx),
        "tree": model.get("tree", model.get("family", "")) if model["role"] in ("image", "lora") else "",
    }


def trained_trees() -> dict[str, list[str]]:
    """{family tree: [names of characters whose trained look was made on it]} for the user's trained looks."""
    from . import lineage
    out: dict[str, list[str]] = {}
    for c in db.list_characters():
        t = c.get("trained") or {}
        lo = db.get_model(t.get("lora_id") or "") if t.get("lora_id") and not t.get("off") else None
        tr = lineage.tree(lo) if lo else ""
        if tr:
            out.setdefault(tr, []).append(c["name"])
    return out


def _trained_notes(picks: list[dict[str, Any]], trees: dict[str, list[str]]) -> list[str]:
    """v0.51: the pairing matters. Says which picture models of a setup work with your trained character looks."""
    from . import lineage
    if not trees:
        return []
    notes = []
    for p in picks:
        if p["slot"] != "image" or p["soon"] or not p.get("tree"):
            continue
        fits = trees.get(p["tree"], [])
        p["trained_fit"] = len(fits)
        if fits:
            notes.append(f"{p['name']} works with your trained looks ({', '.join(fits[:4])}"
                         f"{' and more' if len(fits) > 4 else ''}): it's from the same family "
                         f"({lineage.label(p['tree'])}).")
        else:
            made = ", ".join(sorted(lineage.label(t) for t in trees))
            notes.append(f"{p['name']} is {lineage.label(p['tree'])}, and your trained looks were made on {made} "
                         "models, so they won't show on it. Pictures of those characters keep using a model they fit.")
    return notes


def setup_id(s: dict[str, Any]) -> str:
    return f"{s['project']}.{s['tier']}.{s['variant']}" + (".instant" if s.get("is_instant") else "")


def instant_of(s: dict[str, Any]) -> dict[str, Any] | None:
    """v1.2.1 (batch 27, 6) a setup's optional "instant pictures" choice: a smaller writer and a picture model that
    share the card (no swap). The main setup stays the default; this is offered beside it."""
    inst = s.get("instant")
    if not isinstance(inst, dict) or s.get("is_instant"):
        return None
    return {**{k: v for k, v in s.items() if k not in ("instant", "alternatives", "chat_alternatives")},
            **inst, "is_instant": True, "alternatives": [], "chat_alternatives": []}


def _pick_keys(s: dict[str, Any]) -> list[str]:
    return [p["model"] for p in s.get("picks", [])]


def describe_setup(s: dict[str, Any], data: dict[str, Any], budget_mb: int) -> dict[str, Any]:
    ctx = int((s.get("chat") or {}).get("ctx", 8192))
    picks = []
    for p in s.get("picks", []):
        m = data["models"][p["model"]]
        picks.append({**_model_out(p["model"], m, ctx, budget_mb), "slot": p["slot"],
                      "strength": p.get("strength"), "note": p.get("note", "")})
    real = [p for p in picks if not p["soon"]]
    trees = trained_trees()
    tips = [*s.get("tips", []), *_trained_notes(picks, trees)]
    # v0.53.0: other strong picks for the same job (another family or look), with the same family check
    alternatives = [{**_model_out(k, data["models"][k], ctx, budget_mb), "slot": "image"}
                    for k in s.get("alternatives", []) if k in data["models"]]
    # v0.55.0: other chat models for the same job (kept in their own list so older Burrows ignore them)
    alternatives = [{**_model_out(k, data["models"][k], ctx, budget_mb), "slot": "chat"}
                    for k in s.get("chat_alternatives", []) if k in data["models"]] + alternatives
    _trained_notes(alternatives, trees)
    applied = (db.get_setting("applied_setups", {}) or {}).get(s["project"])
    return {
        "id": setup_id(s), "project": s["project"], "tier": s["tier"], "variant": s["variant"],
        "mode": s.get("mode", "swap"), "summary": s.get("summary", ""), "tips": tips,
        "chat": s.get("chat", {}), "image": s.get("image", {}), "picks": picks, "alternatives": alternatives,
        "download_gb": round(sum(p["size_gb"] for p in real if not p["installed"]), 1),
        "ready": bool(real) and all(p["installed"] for p in real),
        # v1.2.3: Civitai refuses most downloads without a (free) account key: ask for it before starting
        "needs_civitai_key": civitai_key_missing() and any(p["source"] == "civitai" and not p["installed"] for p in real),
        "applied": bool(applied and applied.get("id") == setup_id(s)),
        "instant": describe_setup(instant_of(s), data, budget_mb) if instant_of(s) else None,
    }


def civitai_key_missing() -> bool:
    return not (db.get_setting("civitai_token", "") or "").strip()


def overview(uncensored: bool | None = None, tier: str | None = None) -> dict[str, Any]:
    data = current()
    g = gpu.status()
    if uncensored is None:
        uncensored = bool(db.get_setting("rec_uncensored", True))
    from . import memlimit
    card = memlimit.card_budget(fit.total_budget_mb(g))  # 2026-12-19: the Models page's memory slider
    if g.get("available") and card < fit.total_budget_mb(g):
        g = {**g, "total_mb": card + config.VRAM_SAFETY_MB}  # a lower slider picks from a smaller card's tier
    detected = tier_for(g, data)
    chosen = next((t for t in data["tiers"] if t["id"] == tier), None) or detected \
        or max(data["tiers"], key=lambda t: t["min_gb"])
    # Use the real card's budget when showing its own tier, else the tier's nominal size.
    budget = fit.total_budget_mb(g) if detected and chosen["id"] == detected["id"] \
        else max(int(chosen["min_gb"] * 1024) - config.VRAM_SAFETY_MB, 0)
    want = "uncensored" if uncensored else "standard"
    by = {(s["project"], s["tier"], s["variant"]): s for s in data["setups"]}
    projects = []
    for p in data["projects"]:
        s = by.get((p["id"], chosen["id"], want)) or by.get((p["id"], chosen["id"], "standard")) \
            or by.get((p["id"], chosen["id"], "uncensored"))
        setup = describe_setup(s, data, budget) if s else None
        if setup:
            setup["own_card"] = bool(detected and chosen["id"] == detected["id"])
        projects.append({**p, "setup": setup})
    return {
        "revision": data["revision"], "updated": data.get("updated", ""), "source": _state["source"],
        "error": _state["error"], "uncensored": uncensored, "tiers": data["tiers"],
        "detected_tier": detected["id"] if detected else None, "tier": chosen["id"],
        "gpu_name": g.get("name", ""), "budget_mb": budget, "projects": projects,
        "newer": newer_available(),
        "ram_picks": ram_picks(data, chosen["id"], want, budget),
        "picks_collapsed": bool(db.get_setting("rec_picks_collapsed", False)),
    }


# v0.83.5: RAM Burrow counts on for Windows, the browser and Burrow itself when it plans experts in normal RAM.
RAM_PICK_RESERVE_MB = 8 * 1024
RAM_PICK_CTX = 32768


def ram_plan(model: dict[str, Any], budget_mb: int, ram_total_mb: int, ctx: int = RAM_PICK_CTX) -> dict[str, Any]:
    """How a bigger expert model splits between the graphics card and normal RAM on this PC.
    ram_gb = experts that sit in normal RAM; ok = this PC has the RAM for it (with Windows and the browser open)."""
    from . import llm
    kv = model.get("kv_kb_per_token")
    size, kvb = int(model.get("gpu_gb", model.get("size_gb", 0)) * 1024 ** 3), int(kv * 1024) if kv else None
    need = fit.estimate_mb(size, ctx, kvb, "q8_0")
    if budget_mb > 0 and need <= budget_mb * 0.9:
        return {"ram_gb": 0.0, "ok": True, "on_card": True, "card_gb": round(need / 1024, 1), "speed": ""}
    info = {"experts": model["experts"], "layers": model.get("layers", 40)}
    usable = max(ram_total_mb - RAM_PICK_RESERVE_MB + llm.MOE_RAM_FLOOR_MB, 0)  # moe_spill keeps its own floor
    spill = llm.moe_spill(info, size, ctx, kvb, budget_mb, usable) if budget_mb > 0 else None
    if spill:
        share = spill["n_cpu_moe"] / max(int(info["layers"]), 1)
        # v0.83.6: speed in words for this PC, from how much of the model sits in RAM (published runs: a fifth of the
        # layers in RAM costs about a third of the speed, all of them about two thirds)
        speed = ("A little slower than a model that fits on your card." if share <= 0.25 else
                 "Slower than a model that fits on your card: roughly half speed." if share <= 0.6 else
                 "Much slower than a model that fits on your card, but it runs.")
        return {"ram_gb": round(spill["ram_mb"] / 1024, 1), "ok": True, "on_card": False,
                "card_gb": round(spill["need_mb"] / 1024, 1), "speed": speed}
    over = max(need - int(budget_mb * 0.9), 0)
    return {"ram_gb": round(over / 1024, 1), "ok": False, "on_card": False, "card_gb": 0.0, "speed": ""}


def ram_picks(data: dict[str, Any], tier: str, want: str, budget_mb: int) -> list[dict[str, Any]]:
    """The list's "uses your RAM too" chat picks for this tier, standard or uncensored, best first."""
    from . import warm
    from . import memlimit
    total = int(warm.ram().get("total_mb", 0) or 0)
    allowed = memlimit.ram_allowed_mb()
    plan_total = total if allowed is None else min(total, allowed + RAM_PICK_RESERVE_MB)  # 2026-12-19: the slider
    out = []
    for r in data.get("ram_picks", []) or []:
        if r.get("tier") != tier or r.get("variant") != want or r.get("model") not in data["models"]:
            continue
        m = data["models"][r["model"]]
        plan = ram_plan(m, budget_mb, plan_total)
        out.append({**_model_out(r["model"], m, RAM_PICK_CTX, budget_mb), "slot": "chat",
                    "ram_gb": plan["ram_gb"], "ram_ok": plan["ok"], "ram_total_gb": round(total / 1024),
                    "card_gb": plan["card_gb"], "speed": plan["speed"]})
    return out


def find_setup(sid: str) -> dict[str, Any] | None:
    if sid.endswith(".instant"):
        base = find_setup(sid[:-len(".instant")])
        return instant_of(base) if base else None
    return next((s for s in current()["setups"] if setup_id(s) == sid), None)


def newer_available() -> list[dict[str, Any]]:
    """Projects whose recommended setup changed since you installed it (a better model came out)."""
    data = current()
    out = []
    for project, rec in (db.get_setting("applied_setups", {}) or {}).items():
        s = find_setup(rec.get("id", ""))
        if s and _pick_keys(s) != rec.get("picks"):
            label = next((p["label"] for p in data["projects"] if p["id"] == project), project)
            out.append({"project": project, "label": label, "id": rec["id"]})
    return out


# ---------------- one-click install ----------------

async def _start_chat(key: str, m: dict[str, Any], ctx: int) -> dict[str, Any]:
    # v1.2.2: only the file list is needed to start a known size. The full repo_files() also reads the header of
    # every size on Hugging Face to rate its fit, which took minutes for Qwen4 before the download even began.
    info = await hf.repo_file_list(m["repo"], ctx)
    files = info["files"]
    vision = info.get("vision") if m.get("vision") else None  # v0.48.0: its picture reader comes along
    for q in m["quants"]:
        grp = next((g for g in files if g["quant"].upper() == q.upper()), None)
        if grp:
            more = {"extras": [vision["path"]]} if vision else {}
            job = downloads.manager.start(m["repo"], grp["key"], grp["files"], grp["size_bytes"], grp["oids"],
                                          grp["quant"], **more)
            return {"state": "started", "job_id": job["id"], "detail": f"{grp['quant']}"}
    raise RecError(f"none of the sizes {', '.join(m['quants'])} are in {m['repo']} any more")


async def _start_image(m: dict[str, Any]) -> dict[str, Any]:
    from .main import ImageDownloadIn, start_image_download  # reuse the normal download paths
    if m["source"] == "civitai":
        job = await start_image_download(ImageDownloadIn(source="civitai", civitai_model=m["civitai_model"]))
    else:
        path = m.get("path", "")
        size, oid = 0, ""
        if not path or not m.get("size_bytes"):
            info = await hf.image_repo_files(m["repo"])
            files = info["files"]
            if path:
                f = next((f for f in files if f["path"] == path), None)
            else:
                cands = [f for f in files if m["match"].lower() in f["path"].lower()]
                f = max(cands, key=lambda f: f["size_bytes"]) if cands else None
            if not f:
                raise RecError(f"the file isn't in {m['repo']} any more")
            path, size, oid = f["path"], f["size_bytes"], f["oid"]
        job = await start_image_download(ImageDownloadIn(
            source="hf", repo=m["repo"], path=path, size_bytes=size or int(m.get("size_gb", 0) * 1024 ** 3),
            family=m.get("family", ""), kind=m.get("kind", ""), oid=oid))
    return {"state": "started", "job_id": job["id"], "detail": ""}


async def _start_one(key: str, data: dict[str, Any], ctx: int) -> dict[str, Any]:
    """Start one pick, falling back to its listed alternatives if it's gone."""
    tried = [key] + list(data["models"][key].get("fallbacks", []))
    last = ""
    for k in tried:
        m = data["models"][k]
        if installed(m):
            return {"state": "installed", "model": k}
        try:
            res = await (_start_chat(k, m, ctx) if m["role"] == "chat" else _start_image(m))
            return {**res, "model": k}
        except (RecError, hf.HubError) as e:
            last = str(e)
        except Exception as e:  # noqa: BLE001  (Civitai errors, HTTP errors from the normal download paths)
            last = getattr(e, "detail", None) or str(e) or e.__class__.__name__
    raise RecError(last or "couldn't start the download")


async def get_model(key: str) -> dict[str, Any]:
    """v0.55.0: download one model from the list on its own (the Get button on "Other strong picks")."""
    data = current()
    m = data["models"].get(key)
    if not m or m["source"] == "soon":
        raise RecError("That model isn't in the list any more. Refresh the page.")
    budget = fit.total_budget_mb(gpu.status())
    if m["role"] == "chat" and budget and _fit(m, 8192, budget) == "too_big":
        from . import warm
        if not (m.get("experts") and ram_plan(m, budget, int(warm.ram().get("total_mb", 0) or 0))["ok"]):
            raise RecError("Too big for your graphics card and RAM together.")
    r = await _start_one(key, data, 32768)
    return {**r, "name": data["models"][r["model"]].get("name", r["model"])}


def _helpers_for(m: dict[str, Any]) -> list[str]:
    fam = families.family_info(m.get("family", ""))
    if not fam or m.get("kind") == "checkpoint" or m["role"] == "lora":
        return []
    return [h for h in fam["helpers"] if not images.find_helper(h)]


# The small helper that comes with every recommended chat setup (Model teamwork): runs on the processor, never the
# graphics card, and does chat titles, web search wording and research planning.
HELPER = {"repo": "unsloth/Qwen3.5-2B-GGUF", "quants": ["Q4_K_M", "Q4_K_S", "Q5_K_M"], "name": "Qwen3.5 2B"}


async def start_helper() -> dict[str, Any] | None:
    """Download the small helper too, unless you already have one picked or downloading."""
    if helper.picked_id():
        return None
    if any(j.get("team_helper") and j["state"] in ("queued", "downloading", "paused")
           for j in downloads.manager.jobs.values()):
        return None
    have = next((m for m in db.list_models("llm") if m.get("repo") == HELPER["repo"]), None)
    if have:
        db.set_setting("helper_model", have["id"])
        return {"slot": "helper", "name": HELPER["name"], "state": "installed", "model": have["id"]}
    info = await hf.repo_file_list(HELPER["repo"], 4096)
    for q in HELPER["quants"]:
        grp = next((g for g in info["files"] if g["quant"].upper() == q), None)
        if grp:
            job = downloads.manager.start(HELPER["repo"], grp["key"], grp["files"], grp["size_bytes"], grp["oids"],
                                          grp["quant"])
            job["team_helper"] = True
            return {"slot": "helper", "name": HELPER["name"], "state": "started", "job_id": job["id"]}
    return None


async def install(sid: str, apply_settings: bool = True) -> dict[str, Any]:
    s = find_setup(sid)
    if not s:
        raise RecError("That setup isn't in the list any more. Refresh the page.")
    data = current()
    ctx = int((s.get("chat") or {}).get("ctx", 8192))
    g = gpu.status()
    budget = fit.total_budget_mb(g)
    async def one(p: dict[str, Any]) -> dict[str, Any]:
        m = data["models"][p["model"]]
        name = m.get("name", p["model"])
        if m["source"] == "soon":
            return {"slot": p["slot"], "name": name, "state": "soon"}
        if budget and _fit(m, ctx, budget) == "too_big":
            return {"slot": p["slot"], "name": name, "state": "error",
                    "error": "Too big for your graphics card. Pick a smaller tier."}
        try:
            r = await _start_one(p["model"], data, ctx)
            used = data["models"][r["model"]]
            if r["state"] == "started" and used["role"] != "chat":
                from .main import start_helpers, HelpersIn
                need = _helpers_for(used)
                if need:
                    await start_helpers(HelpersIn(keys=need))
            return {"slot": p["slot"], "name": used.get("name", r["model"]), **r}
        except RecError as e:
            return {"slot": p["slot"], "name": name, "state": "error", "error": str(e)}

    # v1.2.2: every model of the setup is looked up at the same time, so they all appear in Downloads at once
    results = list(await asyncio.gather(*(one(p) for p in s.get("picks", []))))
    ok = any(r["state"] in ("started", "installed") for r in results)
    if ok and any(data["models"].get(p["model"], {}).get("role") == "chat" for p in s.get("picks", [])):
        try:  # a chat setup comes with its small helper, as one package
            got = await start_helper()
            if got:
                results.append(got)
        except Exception:  # noqa: BLE001 - the chat model still works without it
            pass
    if ok:
        applied = dict(db.get_setting("applied_setups", {}) or {})
        applied[s["project"]] = {"id": sid, "picks": _pick_keys(s), "revision": data["revision"],
                                 "at": time.time()}
        db.set_setting("applied_setups", applied)
        if apply_settings:
            chat = s.get("chat") or {}
            if chat.get("ctx"):
                db.set_setting("default_ctx", int(chat["ctx"]))
            gen = {k: chat[k] for k in ("temperature", "top_p", "min_p", "max_tokens") if k in chat}
            if gen:
                db.set_setting("generation", {**(db.get_setting("generation", {}) or {}), **gen})
            if s.get("mode") == "swap":
                db.set_setting("auto_swap", True)
    return {"id": sid, "results": results, "ok": ok}
