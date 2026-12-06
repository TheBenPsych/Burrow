"""v0.80.0 Chat-first Burrow: ask once, the chat does the rest.

The sidebar now shows only what Claude shows (Chats, Projects, Artifacts). Everything else is reached by asking, and
these tools let the chat model do that:

- "ask_choice": a real choice gets a "pick one" card under the reply (2 to 4 options, one marked Recommended). A tap
  sends the pick back as your next message, like answering Claude's option cards.
- "open_tool": when something is best done on one of Burrow's pages (a Minecraft mod, a logo, subtitles…), a card
  under the reply opens that page for you.
- "find_models": "get me a faster story model" looks through the recommended models, checks each one against your
  graphics card, and shows the best three on a card with a Get it button.
- "make_clip": "make it move" turns the latest picture in the chat into a 5 second clip, right where the picture is.
  With no picture yet, the next one the reply draws starts moving by itself. With no video model, the card offers to
  download one.

Every card is a "choice" step card (flows.py), so it survives a restart and shows what was picked. Nothing here
deletes anything, and downloads and clips go through the same fit checks as their pages.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from fastapi import HTTPException

from . import agent, config, db, flows

# Page key (as the app's address uses it) → (name, what it's for). Mirrors frontend/src/pages/AllTools.tsx.
PAGES: dict[str, tuple[str, str]] = {
    "image": ("Pictures", "drawing pictures with every setting, galleries, LoRAs, face touch-up"),
    "studio": ("Photo studio", "editing photos: light, colour, clean up, batch edits, sketch to picture, print-ready"),
    "video": ("Video", "clips from pictures or words, longer clips, HD"),
    "av": ("Video and audio", "subtitles, dubbing, background removal, clean audio, voice changer, GIFs, split a song"),
    "sounds": ("Music and sounds", "songs, loops, sound effects"),
    "design": ("Design", "logos, vector art, fonts, animated intros, stream kits, stickers and emotes"),
    "3d": ("3D", "3D props, materials, rigged characters, 3D printing, skyboxes, sprites from 3D"),
    "code": ("Code", "coding projects with files, running and checking code"),
    "minecraft": ("Minecraft", "Minecraft mods, resource packs, mobs, biomes, servers, modpacks"),
    "games": ("Game maker", "small games, mods for other games, level designer, card and board games"),
    "gameart": ("Game art", "pixel art, tilesets, icon packs"),
    "apps": ("Apps and bots", "Windows apps, Firefox add-ons, Discord bots, publishing a website"),
    "browser": ("Browser", "reading and using web pages"),
    "write": ("Write", "long writing with rewrite, expand, shorten and fix tools"),
    "characters": ("Characters", "characters, their looks and wardrobes"),
    "learn": ("Learn", "language tutor, lessons, flashcards, reading PDFs with you, scan to text"),
    "helpers": ("Helpers", "calendar and to-dos, spending, meals, forms and letters, trips, shopping, emails"),
    "models": ("Models", "downloading, updating and deleting models"),
    "setups": ("Recommended setups", "the best models for this PC in one click"),
    "training": ("LoRA training", "training a character's look by hand"),
    "compare": ("Compare models", "the same question to two models side by side"),
    "projects": ("Projects", "folders of chats with their own instructions"),
    "artifacts": ("Artifacts", "pages, diagrams and documents made in chats"),
    "settings": ("Settings", "every setting"),
}

ROLES = {"chat": "chat", "story": "chat", "writing": "chat", "coding": "chat", "image": "image", "picture": "image",
         "lora": "lora", "video": "video"}

WANTS = re.compile(
    r"\b(clip|video|animate|make (it|her|him|them|this) move|moving|models?|loras?|download|faster|slower|better "
    r"(model|writer)|open|take me|where (is|are|do)|which (one|should)|options?|choose|pick|logo|mod|minecraft|3d|"
    r"subtitles?|photo|sticker|discord|game|tileset|flashcards?|tutor|spending|budget|email|letter|trip|"
    r"(\d+|two|three|four|five|six|seven|eight|nine|ten|twelve)[ -](chapters?|parts?|episodes?|characters))\b", re.I)


# v0.80.1 story and character chats skip the tools (it would slow every story reply), except for these clear asks.
STORY_WANTS = re.compile(
    r"\b(make (it|her|him|them|this|that|the picture) (move|come alive)|animate (it|this|that|her|him|them)|"
    r"(turn|make) (it|this|that) into a (clip|video)|(get|find|download) (me )?a (better|faster|new) (\w+ )?model|"
    r"train (her|his|their|\w+'s) look|"
    r"(\d+|two|three|four|five|six|seven|eight|nine|ten|twelve)[ -](chapters?|parts?|episodes?))\b", re.I)
STORY_TOOLS = ["make_clip", "find_models", "train_look", "ask_choice", "start_goal"]


def story_wants(text: str) -> bool:
    return bool(text) and len(text) < 4000 and bool(STORY_WANTS.search(text))


# ---------------- the tool log (v0.80.1) ----------------
# One line per message in logs/chat-tools.log: whether the chat's tools were offered and what the AI did with them,
# so routing can be checked after real use. It stays on this PC; message text is cut to 160 characters.

LOG_MAX = 2 * 1024 * 1024


def log(conv: dict[str, Any], entry: dict[str, Any]) -> None:
    try:
        path = config.LOG_DIR / "chat-tools.log"
        if path.exists() and path.stat().st_size > LOG_MAX:
            path.replace(path.with_suffix(".log.1"))
        line = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "chat": (conv.get("title") or "")[:60],
                "cid": conv.get("id", "")[:16], **entry}
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass


def log_route(conv: dict[str, Any], text: str, offered: bool, story: bool) -> None:
    log(conv, {"msg": text[:160], "tools_offered": offered, "story": story})


def _s(args: dict[str, Any], k: str, n: int) -> str:
    return str(args.get(k) or "").strip()[:n]


def _card(cid: str, question: str, options: list[dict[str, Any]], recommended: int = 0, kind: str = "ask") -> dict[str, Any]:
    return flows.create("choice", cid, question=question[:200], options=options[:4],
                        recommended=max(0, min(int(recommended or 0), len(options[:4]) - 1)), picked=-1, card=kind,
                        result="")


# ---------------- the tools ----------------

async def _ask_choice(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    if not ctx.get("cid"):
        return "A choice card needs a chat."
    raw = args.get("options") or []
    opts = []
    for o in raw if isinstance(raw, list) else []:
        label = str((o.get("label") if isinstance(o, dict) else o) or "").strip()[:60]
        if label:
            opts.append({"label": label, "detail": str((o.get("detail") if isinstance(o, dict) else "") or "")[:200],
                         "do": {"type": "send", "value": label}})
    if len(opts) < 2:
        return "A choice needs at least two options."
    _card(ctx["cid"], _s(args, "question", 200) or "Which one?", opts, int(args.get("recommended") or 0))
    return ("Showed the choices as a card under this reply; the user's tap comes back as their next message. Ask the "
            "question in one line and don't list the options again.")


async def _open_tool(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    page = _s(args, "page", 20).lower()
    if page not in PAGES:
        return "No such page. Pages: " + ", ".join(PAGES)
    if not ctx.get("cid"):
        return "Opening a page needs a chat."
    name = PAGES[page][0]
    _card(ctx["cid"], _s(args, "why", 200) or f"This is best done on the {name} page.",
          [{"label": f"Open {name}", "detail": PAGES[page][1].capitalize() + ".", "do": {"type": "open", "value": page}}],
          kind="open")
    return f"Put an Open {name} button under this reply. Say in one line what to do there."


def _model_options(role: str, want: str) -> list[dict[str, Any]]:
    from . import fit, gpu, recommend
    data = recommend.current()
    budget = fit.total_budget_mb(gpu.status())
    rank = {"fits": 0, "ok": 0, "tight": 1, "unknown": 2, "too_big": 9, "soon": 9}
    words = [w for w in re.findall(r"[a-z]{4,}", want.lower()) if w not in ("model", "models", "better", "faster")]
    out = []
    for key, m in data["models"].items():
        if m.get("role") != role or m.get("source") == "soon":
            continue
        o = recommend._model_out(key, m, 8192, budget) if budget else {**recommend._model_out(key, m, 8192, 1 << 30),
                                                                        "fit": "unknown"}
        if o["fit"] == "too_big":
            continue
        hit = sum(w in f"{o['name']} {o['why']}".lower() for w in words)
        out.append((o["installed"], -hit, rank.get(o["fit"], 5), -o["size_gb"], o))
    out.sort(key=lambda x: x[:4])
    return [x[-1] for x in out[:3]]


async def _find_models(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    role = ROLES.get(_s(args, "kind", 20).lower(), "chat")
    if role == "video":
        return await _video_offer(ctx, "Pick a video model to download.")
    if not ctx.get("cid"):
        return "Model picks need a chat."
    opts = _model_options(role, _s(args, "want", 200))
    if not opts:
        return ("Found nothing new that fits this graphics card in the recommended list. Offer to open the Models page "
                "(open_tool page models) to search everything.")
    fitword = {"fits": "Fits fully", "ok": "Fits fully", "tight": "Fits (tight)", "unknown": "Fit unknown"}
    cards = [{"label": o["name"], "detail": f"{o['why'][:150]} {o['size_gb']:g} GB.".strip(),
              "badge": "Installed" if o["installed"] else fitword.get(o["fit"], ""),
              "do": {"type": "send", "value": f"Use {o['name']}"} if o["installed"]
              else {"type": "get_model", "value": o["key"]}} for o in opts]
    _card(ctx["cid"], "Pick a model. I checked each one against your graphics card.", cards, 0, kind="models")
    return ("Showed these models on a card under this reply (best first), each with a Get it button that downloads it: "
            + "; ".join(f"{o['name']} ({o['size_gb']:g} GB, {o['fit']}{', installed' if o['installed'] else ''})"
                        for o in opts) + ". Say in a line or two why the first one is the pick.")


async def _video_offer(ctx: dict[str, Any], question: str) -> str:
    from . import video
    if not ctx.get("cid"):
        return "Needs a chat."
    engines = [e for e in video.engines_out() if "image" in e["modes"] and e["key"] != "wan22_motion"]
    engines.sort(key=lambda e: (not e["recommended"], e["fit"] == "too_big"))
    opts = [{"label": e["label"], "detail": f"{e['about'][:140]} {e['missing_mb'] / 1024:.0f} GB to download.",
             "badge": "Downloading" if e["downloading"] else ("Ready" if e["ready"] else ""),
             "do": {"type": "get_video", "value": e["key"]}} for e in engines[:3]]
    if not opts:
        return "No video models are known."
    _card(ctx["cid"], question, opts, 0, kind="models")
    return "Clips need a video model first. Showed the video models on a card with a Download button. Say so in one line."


async def _make_clip(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    from . import pictures, story_clips
    cid = ctx.get("cid") or ""
    if not cid:
        return "A clip from here needs a chat."
    if not story_clips.pick_engine():
        return await _video_offer(ctx, "Clips need a video model. Download one?")
    motion = _s(args, "motion", 600)
    done = [p for p in pictures.list_for(cid) if p["state"] == "done" and p["image_ids"]]
    if done and not args.get("new_picture"):
        try:
            story_clips.start_clip(done[-1], motion)
        except HTTPException as e:
            return f"Couldn't start the clip: {e.detail}"
        return ("Started a 5 second clip from the latest picture in this chat. It plays in place of that picture when "
                "it's done (about a minute or two). Don't draw a new picture.")
    conv = db.get_conversation(cid) or {}
    s = dict(conv.get("settings") or {})
    s["animate_next"] = {"motion": motion}
    db.update_conversation(cid, {"settings": s})
    return ("No picture to animate yet: write the picture tag for it in your reply now. The moment it's drawn it starts "
            "moving by itself, so tell the user that.")


# ---------------- the card's buttons ----------------

async def act_choice(f: dict[str, Any], index: int) -> dict[str, Any]:
    d = f["data"]
    opts = d.get("options") or []
    if not (0 <= index < len(opts)):
        raise HTTPException(400, "Pick one of the options.")
    do = opts[index].get("do") or {}
    kind, value = do.get("type"), str(do.get("value") or "")
    result: dict[str, Any] = {}
    if kind == "send":
        result = {"send": value}
    elif kind == "open":  # an Open button can be pressed again later, so the card stays as it is
        return {**flows.view(f), "open": value if value in PAGES else "tools"}
    elif kind == "get_model":
        from . import recommend
        try:
            r = await recommend.get_model(value)
        except recommend.RecError as e:
            raise HTTPException(409, str(e)) from e
        msg = (f"{r['name']} is already installed." if r.get("state") == "installed"
               else f"Downloading {r['name']}. Burrow uses it once it's done.")
        result = {"note": msg}
    elif kind == "get_video":
        from . import video
        video.install(value)
        result = {"note": "Downloading the video model. Ask again for the clip once it's done."}
    else:
        raise HTTPException(400, "This button does nothing.")
    d["picked"] = index
    d["result"] = result.get("note") or ""
    f["state"] = "done"
    flows.save(f)
    return {**flows.view(f), **result}


def view(f: dict[str, Any]) -> dict[str, Any]:
    d = f["data"]
    return {"choice": {"question": d.get("question", ""), "kind": d.get("card", "ask"),
                       "recommended": d.get("recommended", 0), "picked": d.get("picked", -1),
                       "result": d.get("result", ""),
                       "options": [{"label": o.get("label", ""), "detail": o.get("detail", ""), "badge": o.get("badge", ""),
                                    "action": (o.get("do") or {}).get("type", "")} for o in d.get("options") or []]}}


# ---------------- register with the chat's tools ----------------

agent.ACTIONS.update({
    "ask_choice": {"fn": _ask_choice, "changes": False, "say": "Asking you to pick",
                   "desc": "When the user has a real choice to make (a style, a direction, which of a few ways), show "
                           "2 to 4 options as buttons with the best one recommended, instead of a long question. "
                           "Not for yes/no.",
                   "schema": {"type": "object", "required": ["question", "options"], "properties": {
                       "question": {"type": "string"},
                       "options": {"type": "array", "items": {"type": "object", "required": ["label"], "properties": {
                           "label": {"type": "string", "description": "a few words"},
                           "detail": {"type": "string", "description": "one short sentence"}}}},
                       "recommended": {"type": "number", "description": "index of the best option, from 0"}}}},
    "open_tool": {"fn": _open_tool, "changes": False, "say": "Finding the right tool",
                  "desc": "Put a button under the reply that opens one of Burrow's pages, for work that needs that page "
                          "(it can't be done right in the chat). Pages: "
                          + "; ".join(f"{k} = {v[1]}" for k, v in PAGES.items()),
                  "params": {"page": "string", "why": "string (one line: what to do there)"}, "required": ["page"]},
    "find_models": {"fn": _find_models, "changes": False, "say": "Looking for models that fit",
                    "desc": "When the user wants a new, better, faster or different model (or asks what fits their "
                            "PC), find the best recommended ones that fit their graphics card and show them on a card "
                            "with a download button.",
                    "params": {"kind": "string (chat, story, coding, image, lora or video)",
                               "want": "string (what they want from it, in their words)"}, "required": ["kind"]},
    "make_clip": {"fn": _make_clip, "changes": True, "say": "Making a clip",
                  "desc": "Make a short video clip: animates the latest picture in this chat (or the next one you "
                          "draw). Use for 'make it move', 'animate this', 'turn it into a clip/video'.",
                  "params": {"motion": "string (how it should move; empty = gentle natural movement)",
                             "new_picture": "boolean (true when the user wants a new picture first)"}, "required": []},
})
agent.EXTRA_WANTS.append(WANTS)
