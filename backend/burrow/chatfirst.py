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
    "colorize": ("Manga Colorizer", "colouring black-and-white manga or comic pages and whole chapters, same colours on every page"),
    "3d": ("3D", "3D props, materials, rigged characters, 3D printing, skyboxes, sprites from 3D"),
    "code": ("Code", "coding projects with files, running and checking code"),
    "minecraft": ("Minecraft", "Minecraft resource packs, builds, mobs, biomes, quests, servers and modpacks (not mods: "
                               "mods are written right in the chat)"),
    "games": ("Game maker", "small games, mods for other games, level designer, card and board games"),
    "gameart": ("Game art", "pixel art, tilesets, icon packs"),
    "designer": ("Pixel Designer", "Minecraft textures, 3D block models and buildings designed by talking, with look-and-fix"),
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
    "modeltest": ("Test models", "ready-made coding, reasoning and writing tests on several models with speed and memory stats"),
    "projects": ("Projects", "folders of chats with their own instructions"),
    "artifacts": ("Artifacts", "pages, diagrams and documents made in chats"),
    "library": ("Library", "everything made in one place: pictures, clips, songs and sounds, 3D models"),
    "settings": ("Settings", "every setting"),
}

ROLES = {"chat": "chat", "story": "chat", "writing": "chat", "coding": "chat", "image": "image", "picture": "image",
         "lora": "lora", "video": "video"}

WANTS = re.compile(
    r"\b(clip|video|animate|make (it|her|him|them|this) move|moving|models?|loras?|download|faster|slower|better "
    r"(model|writer)|open|take me|where (is|are|do)|which (one|should)|options?|choose|pick|logo|mod|minecraft|3d|"
    r"subtitles?|manga|colou?ri[sz]e|colou?r (in|my|these|this)|photo|sticker|discord|game|tileset|flashcards?|tutor|spending|budget|email|letter|trip|"
    r"icons?|texture|sound effects?|settings?|bigger|smaller|dark mode|light mode|read (it )?aloud|teach me|"
    r"web ?page|website|landing page|web ?app|portfolio|homepage|"
    r"(\d+|two|three|four|five|six|seven|eight|nine|ten|twelve)[ -](chapters?|parts?|episodes?|characters))\b", re.I)


# v0.80.1 story and character chats skip the tools (it would slow every story reply), except for these clear asks.
STORY_WANTS = re.compile(
    r"\b(make (it|her|him|them|this|that|the picture) (move|come alive)|animate (it|this|that|her|him|them)|"
    r"(turn|make) (it|this|that) into a (clip|video)|(get|find|download) (me )?a (better|faster|new) (\w+ )?model|"
    r"train (her|his|their|\w+'s) look|"
    r"(\d+|two|three|four|five|six|seven|eight|nine|ten|twelve)[ -](chapters?|parts?|episodes?))\b", re.I)
STORY_TOOLS = ["make_clip", "find_models", "train_look", "ask_choice", "start_goal"]


def story_wants(text: str) -> bool:
    from . import smarts  # v0.82.0 a blank like NAME gets the ask_choice card even in a story
    return bool(text) and len(text) < 4000 and (bool(STORY_WANTS.search(text)) or bool(smarts.blanks(text)))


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


def _card(cid: str, question: str, options: list[dict[str, Any]], recommended: int = 0, kind: str = "ask",
          context: str = "", why: str = "") -> dict[str, Any]:
    # v0.89.0 (batch 16, 1): a card can explain itself: one line on what's going on and why the pick is recommended
    return flows.create("choice", cid, question=question[:200], options=options[:4],
                        recommended=max(0, min(int(recommended or 0), len(options[:4]) - 1)), picked=-1, card=kind,
                        result="", context=context[:200], why=why[:200])


# ---------------- the tools ----------------

async def _ask_choice(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    if not ctx.get("cid"):
        return "A choice card needs a chat."
    raw = args.get("options") or []
    opts = []
    for o in raw if isinstance(raw, list) else []:
        label = str((o.get("label") if isinstance(o, dict) else o) or "").strip()[:60]
        if label:
            od = o if isinstance(o, dict) else {}
            opts.append({"label": label, "detail": str(od.get("detail") or "")[:200],
                         "gain": str(od.get("gain") or "").strip()[:120], "cost": str(od.get("cost") or "").strip()[:120],
                         "do": {"type": "send", "value": label}})
    if len(opts) < 2:
        return "A choice needs at least two options."
    groups = []  # v0.83.0 up to 2 more questions on the same card, with one Start button (vague big asks)
    for g in (args.get("more") or [])[:2] if isinstance(args.get("more"), list) else []:
        if not isinstance(g, dict):
            continue
        labels = [str((o.get("label") if isinstance(o, dict) else o) or "").strip()[:60] for o in g.get("options") or []]
        labels = [x for x in labels if x][:4]
        if str(g.get("question") or "").strip() and len(labels) >= 2:
            groups.append({"question": str(g["question"]).strip()[:120], "options": labels})
    if groups:
        f = _card(ctx["cid"], _s(args, "question", 200) or "Which one?", opts, int(args.get("recommended") or 0),
                  kind="form")
        f["data"]["groups"] = groups
        flows.save(f)
        return ("Showed the questions as one card with a Start button; the user's answers come back as their next "
                "message. Say one short line and don't list the questions.")
    from . import usuals  # v0.94.0: the answer you always give to this kind of card is used without asking
    labels = [o["label"] for o in opts]
    question = _s(args, "question", 200) or "Which one?"
    usual = usuals.usual_for(labels)
    if usual:
        _card(ctx["cid"], f"Using your usual: {usual}", [
            {"label": "Change", "detail": "Ask me this one again and forget the usual answer.",
             "do": {"type": "change_usual", "value": usuals.kind_key(labels), "question": question}}], kind="usual")
        return (f"Not shown: the user picked \"{usual}\" every time for this question, so go ahead with \"{usual}\" "
                "now, without asking. A line under your reply already says so (with a Change button); don't repeat it.")
    _card(ctx["cid"], question, opts, int(args.get("recommended") or 0),
          context=_s(args, "context", 200), why=_s(args, "why", 200))
    return ("Showed the choices as a card under this reply; the user's tap comes back as their next message. Ask the "
            "question in one line and don't list the options again.")


async def _open_tool(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    page = _s(args, "page", 20).lower()
    if page not in PAGES:
        return "No such page. Pages: " + ", ".join(PAGES)
    if not ctx.get("cid"):
        return "Opening a page needs a chat."
    name = PAGES[page][0]
    why = _s(args, "why", 200)
    if page == "minecraft" and re.search(r"\bmods?\b", why, re.I) and not re.search(r"modpack|resource|pack\b|server", why, re.I):
        # v0.89.1 Ben's test: "plan a mod" opened the Minecraft page (packs and servers), where mods aren't made
        return ("Not opened: Minecraft mods are made right here in the chat, not on a page. Write the plan or the code "
                "in your reply; the Build and check buttons under it build and test the mod.")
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
                        for o in opts) + ". Say in a line or two why the first one is the pick." + NO_EXTRA)


def tools_ready() -> dict[str, bool]:
    """v1.2.2 (Ben: "make sure suggestions only show if we have the model"): which of the All tools pages have the
    model they need, so their Ask examples only show when they would work. Pages that need no extra model are left
    out (always shown)."""
    from . import music, pictures, video
    out: dict[str, bool] = {}
    try:
        img = bool(pictures.image_models())
    except Exception:  # noqa: BLE001
        img = False
    for k in ("image", "studio", "design", "gameart"):
        out[k] = img
    try:
        out["video"] = any(e["ready"] for e in video.engines_out())
    except Exception:  # noqa: BLE001
        out["video"] = False
    out["sounds"] = any(k.status()["ready"] for k in music.KITS.values())
    try:
        from . import colorize
        out["colorize"] = any(k.status()["ready"] for k in (colorize.KIT_BIG, colorize.KIT_SMALL))
    except Exception:  # noqa: BLE001
        out["colorize"] = False
    return out


async def music_offer(ctx: dict[str, Any]) -> str:
    """v1.2.2 (Ben's test: "Make a calm piano loop" with no music model wrote a blank web page instead): a Get it card
    for the music models, best first."""
    from . import music
    if not ctx.get("cid"):
        return "Music needs a music model first: sidebar → All tools → Music and sounds → Get it."
    from . import needs
    if time.time() - needs._OFFERED.get(f"{ctx['cid']}:music", 0) < 120:  # one card per ask, whoever asks for it
        return "The Get it card for music models is already under this reply. Say so in one line." + NO_EXTRA
    needs._OFFERED[f"{ctx['cid']}:music"] = time.time()
    opts = []
    for key in ("music", "music_long"):
        st = music.KITS[key].status()
        opts.append({"label": st["label"], "detail": f"{st['about'][:140]} {st['missing_mb'] / 1024:.0f} GB to download.",
                     "badge": "Ready" if st["ready"] else "", "do": {"type": "get_music", "value": key}})
    _card(ctx["cid"], "Music needs a music model first. Get one and ask again.", opts, 0, kind="models")
    return ("No music model is installed yet. Showed a card with a Get it button for the music models. Say so in one "
            "line. Don't write a web page, code or a player instead." + NO_EXTRA)


async def _video_offer(ctx: dict[str, Any], question: str) -> str:
    from . import video
    if not ctx.get("cid"):
        return "Needs a chat."
    from . import needs
    if time.time() - needs._OFFERED.get(f"{ctx['cid']}:clip", 0) < 120:  # v1.2.2 the card is already there
        return "Clips need a video model first; the card with a Get it button is already under this reply. Say so in one line."
    needs._OFFERED[f"{ctx['cid']}:clip"] = time.time()
    engines = [e for e in video.engines_out() if "image" in e["modes"] and e["key"] != "wan22_motion"]
    engines.sort(key=lambda e: (not e["recommended"], e["fit"] == "too_big"))
    opts = [{"label": e["label"], "detail": f"{e['about'][:140]} {e['missing_mb'] / 1024:.0f} GB to download.",
             "badge": "Downloading" if e["downloading"] else ("Ready" if e["ready"] else ""),
             "do": {"type": "get_video", "value": e["key"]}} for e in engines[:3]]
    if not opts:
        return "No video models are known."
    _card(ctx["cid"], question, opts, 0, kind="models")
    return "Clips need a video model first. Showed the video models on a card with a Download button. Say so in one line."


HEX = re.compile(r"^#?[0-9a-fA-F]{6}$")


def swatch(colors: list[str], font: str = "") -> str:
    """A small picture of a look: its colours as stripes and a line of text in its font (an SVG data URL)."""
    import base64
    import html
    cols = [("#" + c.lstrip("#")) for c in colors if HEX.match(c or "")][:5] or ["#888888"]
    w = 240 // len(cols)
    rects = "".join(f'<rect x="{i * w}" y="0" width="{w + 1}" height="90" fill="{c}"/>' for i, c in enumerate(cols))
    fam = html.escape((font or "sans-serif").replace('"', "")[:40])
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="240" height="120" viewBox="0 0 240 120">{rects}'
           f'<rect y="90" width="240" height="30" fill="#ffffff"/><text x="10" y="111" font-size="15" '
           f'font-family="{fam}, sans-serif" fill="#222">Aa Bb Cc 123</text></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


async def _three_looks(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    """v0.96.0 (batch 17, 6) three looks before a page: the user picks one before anything is built."""
    cid = ctx.get("cid") or ""
    if not cid:
        return "Looks need a chat."
    if db.get_setting("three_looks", True) is False:
        return "Looks first is switched off: make the page straight away."
    opts = []
    for lk in (args.get("looks") or [])[:3] if isinstance(args.get("looks"), list) else []:
        if not isinstance(lk, dict) or not str(lk.get("name") or "").strip():
            continue
        colors = [str(c) for c in (lk.get("colors") or []) if HEX.match(str(c))][:5]
        name, font, feel = (str(lk.get(k) or "").strip()[:60] for k in ("name", "font", "feel"))
        opts.append({"label": name, "detail": " · ".join(x for x in (font, feel) if x), "image": swatch(colors, font),
                     "do": {"type": "send", "value": f'Use the look "{name}" for the page: colours {", ".join(colors)}'
                            + (f", font {font}" if font else "") + (f", {feel}" if feel else "") + ". Make it now."}})
    if len(opts) < 2:
        return "Give two or three looks, each with a name, 3 to 5 colours as #hex, a font and a feel."
    _card(cid, f"Pick a look for {_s(args, 'what', 80) or 'the page'}", opts, kind="looks")
    return ("Showed the looks on a card under your reply. In one sentence, ask the user to pick one. Don't write the "
            "page yet: it's made when they pick.")


def shot_list(args: dict[str, Any], motion: str) -> list[str]:
    """The shots of a clip (one per 5 seconds, at most 3): the model's list, or the motion repeated for a longer
    clip asked for without one."""
    raw = args.get("shots")
    if isinstance(raw, str):
        raw = [x for x in re.split(r"\n|;", raw)]
    shots = [re.sub(r"^\s*(\d+[.)]|[-*•])\s*", "", str(x)).strip()[:300] for x in (raw or []) if str(x).strip()][:3]
    try:
        secs = int(float(args.get("seconds") or 0))
    except (TypeError, ValueError):
        secs = 0
    want = 3 if secs >= 13 else 2 if secs >= 8 else 0
    if want and len(shots) < want:
        shots += [shots[-1] if shots else (motion or "gentle natural movement")] * (want - len(shots))
    return shots


async def _make_clip(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    from . import pictures, story_clips
    cid = ctx.get("cid") or ""
    if not cid:
        return "A clip from here needs a chat."
    if not story_clips.pick_engine():
        return await _video_offer(ctx, "Clips need a video model. Download one?")
    motion = _s(args, "motion", 600)
    done = [p for p in pictures.list_for(cid) if p["state"] == "done" and p["image_ids"]]
    shots = shot_list(args, motion)
    if len(shots) > 1:  # v0.96.0 (batch 17, 4) a longer clip: a shot list to OK or change before anything starts
        secs = 5 * len(shots)
        if done and not args.get("new_picture"):
            _card(cid, f"Make this {secs} second clip ({len(shots)} shots) from the latest picture?", [
                {"label": "Start", "detail": " / ".join(shots),
                 "do": {"type": "shots", "value": json.dumps({"pic": done[-1]["id"], "shots": shots})}},
                {"label": "Change the shots", "do": {"type": "send", "value": "I'd like to change the shot list: "}}],
                kind="shots")
            return ("Wrote a shot list; a card under your reply has Start and Change. In your reply, show the shots as a "
                    "numbered list with their seconds (0-5 s, 5-10 s, ...), one line each, and nothing else.")
        conv = db.get_conversation(cid) or {}
        s = dict(conv.get("settings") or {})
        s["animate_next"] = {"motion": shots[0], "then": shots[1:]}
        db.update_conversation(cid, {"settings": s})
        return ("Shot list saved: the picture for this moment starts moving through these shots as soon as it's drawn. "
                "Write its picture tag now, and show the shots as a numbered list with their seconds.")
    if done and not args.get("new_picture"):
        try:
            story_clips.start_clip(done[-1], motion)
        except HTTPException as e:
            return f"Couldn't start the clip: {e.detail}"
        _card(cid, "Making a 5 second clip from the latest picture. It plays in that picture's spot when it's done.",
              [], kind="note")
        return ("Started a 5 second clip from the latest picture in this chat. It plays in place of that picture when "
                "it's done (about a minute or two). Don't draw a new picture, and never say you can't make clips.")
    conv = db.get_conversation(cid) or {}
    s = dict(conv.get("settings") or {})
    s["animate_next"] = {"motion": motion}
    db.update_conversation(cid, {"settings": s})
    _card(cid, "This picture starts moving by itself as soon as it's drawn (a 5 second clip, in the same spot).", [],
          kind="note")
    return ("Clips work here. There's no picture to animate yet, so write the picture tag for this moment in your "
            "reply now: the moment it's drawn it starts moving by itself. Tell the user that in one line. Never say "
            "you can't make clips or videos.")


# v0.81.2 Ben's test: after a card, the reply also built its own web page of the same thing (3 extra minutes)
NO_EXTRA = (" Reply in one or two sentences only. Don't make an artifact, web page, code or picture of it yourself: the "
            "card and the page are the result.")


# ---------------- v0.81.0 jobs on other pages, started from the chat ----------------

def _list(v: Any, n: int = 12) -> list[str]:
    if isinstance(v, str):
        v = re.split(r"[,;\n]", v)
    return [str(x).strip()[:80] for x in (v or []) if str(x).strip()][:n]


async def _job_logo(a: dict[str, Any]) -> Any:
    from . import design
    return await design.logo(design.LogoIn(idea=a["what"][:400], style=a.get("style") or "flat",
                                           colors=str(a.get("colors") or "")[:80]))


async def _job_props(a: dict[str, Any]) -> Any:
    from . import three
    items = _list(a.get("items")) or [a["what"][:80]]
    return await three.api_props(three.PropsIn(theme=a["what"][:80], items=items, style=str(a.get("style") or "")[:120]))


async def _job_texture(a: dict[str, Any]) -> Any:
    from . import designer, gameart
    import asyncio
    kind = "block" if re.search(r"\b(block|ore|stone|planks?|bricks?|log|grass|dirt|sand|gravel|wool|tiles?|leaves)\b",
                                a["what"], re.I) else "item"
    # v1.1.3 Ben: a texture from the chat came back as a flat, blurry square. The Pixel Designer draws it pixel by
    # pixel (a block with its side, top and bottom), checks its work and shows it in the chat. The old picture
    # texture maker is only used when no chat model can run for the designer.
    plan = await asyncio.to_thread(designer.check, "texture")
    if plan["verdict"] != "none":
        return designer.chat_job("texture", a["what"][:600], kind)
    return await gameart.start_texture(gameart.TextureIn(what=a["what"][:300], kind=kind))


async def _job_mc_build(a: dict[str, Any]) -> Any:
    from . import designer
    return designer.chat_job("build", a["what"])


async def _job_mc_model(a: dict[str, Any]) -> Any:
    from . import designer
    return designer.chat_job("model", a["what"])


async def _job_icons(a: dict[str, Any]) -> Any:
    from . import gamemaker
    style = a.get("style") if a.get("style") in ("pixel", "painted", "flat") else "painted"
    return await gamemaker.api_icons(gamemaker.IconsIn(theme=a["what"][:200], names=_list(a.get("items"), 48), style=style))


async def _job_tileset(a: dict[str, Any]) -> Any:
    from . import gamemaker
    terr = _list(a.get("items"), 8) or ["grass", "dirt path", "water", "stone"]
    return gamemaker.api_tileset(gamemaker.TilesetIn(theme=a["what"][:200], terrains=terr))


async def _job_sounds(a: dict[str, Any]) -> Any:
    from . import gamemaker
    return await gamemaker.api_sounds(gamemaker.SoundsIn(theme=a["what"][:200], names=_list(a.get("items"), 30)))


async def _job_music(a: dict[str, Any]) -> Any:
    from . import gamemaker
    return await gamemaker.api_music(gamemaker.LoopIn(idea=a["what"][:600]))


async def _job_teach(a: dict[str, Any]) -> Any:
    from . import learning
    return learning.start_teach(learning.TeachIn(topic=a["what"][:300], level=str(a.get("style") or "")[:300]))


# job → (page it shows up on, what it makes, how to start it)
JOBS: dict[str, tuple[str, str, Any]] = {
    "logo": ("design", "logo ideas", _job_logo),
    "3d_props": ("3d", "3D models", _job_props),
    "texture": ("gameart", "a pixel-art texture", _job_texture),
    "mc_build": ("designer", "a Minecraft building", _job_mc_build),
    "mc_model": ("designer", "a 3D Minecraft block model", _job_mc_model),
    "icons": ("games", "an icon pack", _job_icons),
    "tileset": ("games", "a tileset", _job_tileset),
    "game_sounds": ("games", "game sound effects", _job_sounds),
    "game_music": ("games", "looping game music", _job_music),
    "lesson": ("learn", "a lesson chat", _job_teach),
}


async def _page_job(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    job = _s(args, "job", 20).lower()
    what = _s(args, "what", 600)
    if job not in JOBS:
        return "No such job. Jobs: " + ", ".join(JOBS) + ". For anything else use open_tool."
    if len(what) < 2:
        return "Say what to make."
    page, label, fn = JOBS[job]
    try:
        res = await fn({**args, "what": what, "_cid": ctx.get("cid", "")})
    except HTTPException as e:
        return f"Couldn't start {label}: {e.detail}"
    except Exception as e:  # noqa: BLE001 - e.g. a missing model; the chat says so
        return f"Couldn't start {label}: {str(e)[:200]}"
    if job == "lesson" and isinstance(res, dict) and res.get("id") and ctx.get("cid"):
        _card(ctx["cid"], f"Your lesson on {what[:60]} is ready in its own chat.",
              [{"label": "Start the lesson", "detail": "", "do": {"type": "chat", "value": res["id"]}}], kind="open")
        return "Made a lesson chat; a Start the lesson button is under this reply."
    name = PAGES[page][0]
    ref = made_ref(job, res)
    if ref and ref["type"] == "design":
        page = "designer"
        name = PAGES[page][0]
    if ctx.get("cid"):
        if ref:  # v1.1.3 Ben: show what was made right here in the chat, like Claude does; the page is optional
            f = _card(ctx["cid"], f"Making {label}: {what[:80]}",
                      [{"label": f"Open in {name}", "detail": "", "do": {"type": "open", "value": page}}], kind="made")
            f["data"]["made"] = {**ref, "page": page, "label": label, "what": what[:120]}
            flows.save(f)
        else:
            _card(ctx["cid"], f"Making {label}: {what[:80]}. It shows up on the {name} page as it's made.",
                  [{"label": f"Open {name}", "detail": "", "do": {"type": "open", "value": page}}], kind="open")
    if ref:
        return (f"Started {label}. It appears right under this reply as it's made (one job on the graphics card at a "
                "time), with an optional button to open it on its page. Tell the user in one line; don't describe the "
                "result, you can't see it yet." + NO_EXTRA)
    return (f"Started {label} on the {name} page (it runs there, one job on the graphics card at a time). An Open "
            f"{name} button is under this reply. Tell the user in one line; don't describe the result, you can't see it."
            + NO_EXTRA)


# ---------------- v1.1.3 results shown in the chat ----------------

def made_ref(job: str, res: Any) -> dict[str, str] | None:
    """What a page job made, as something the chat can show under the reply: {"type", "id"}. None when the chat has
    no way to show it yet (it keeps the Open button)."""
    if not isinstance(res, dict) or not res.get("id"):
        return None
    rid = str(res["id"])
    if job in ("mc_build", "mc_model") or (job == "texture" and res.get("kind") in ("texture", "sheet")):
        return {"type": "design", "id": rid}
    if job == "texture":
        return {"type": "art", "id": rid}
    if job in ("icons", "tileset", "game_sounds", "game_music"):
        return {"type": "batch", "id": rid}
    if job == "3d_props":
        return {"type": "kit", "id": rid}
    from . import images
    if rid in images.manager.jobs:  # logo ideas, photo fixes: a picture job
        return {"type": "pictures", "id": rid}
    return None


def made_view(f: dict[str, Any]) -> dict[str, Any] | None:
    """The live state of what a "made" card shows: pictures, sounds or 3D models, each with a link to the file."""
    m = (f.get("data") or {}).get("made")
    if not m:
        return None
    out: dict[str, Any] = {"type": m["type"], "id": m["id"], "page": m.get("page", ""), "label": m.get("label", ""),
                           "what": m.get("what", ""), "items": [], "finished": True, "status": "", "error": "", "zip": ""}
    if m["type"] in ("design", "art"):
        return out  # the app shows these with their own cards (they poll by themselves)
    if m.get("saved"):  # finished earlier: kept on the card, so it still shows after a restart
        return {**out, **m["saved"]}
    try:
        if m["type"] == "pictures":
            from . import images
            j = images.manager.jobs.get(m["id"]) or {}
            out["items"] = [{"name": "", "image": im["id"], "state": "done"} for im in j.get("images") or []]
            out["finished"] = not j or j.get("state") in ("done", "error", "cancelled")
            out["status"] = j.get("status", "") if not out["finished"] else ""
            out["error"] = j.get("error", "") if j.get("state") == "error" else ("" if j else "This job is gone.")
        elif m["type"] == "batch":
            from . import gamemaker
            b = gamemaker.get_batch(m["id"])
            for p in b["parts"]:
                if p.get("name") == "__board__" and not p.get("result"):
                    continue
                it: dict[str, Any] = {"name": p.get("name", ""), "state": p.get("state", "")}
                if p.get("result"):
                    it["image" if p["type"] == "image" else "audio"] = p["result"]
                out["items"].append(it)
            out["finished"] = bool(b.get("finished"))
            out["status"] = f"{b.get('done', 0)} of {len(b['parts'])} made" if not out["finished"] else ""
            out["zip"] = f"/api/games/batches/{m['id']}/zip"
        elif m["type"] == "kit":
            from . import three
            k = three._kits.get(m["id"])
            if not k:
                return {**out, "error": "This set is gone (Burrow was restarted). Its pictures are in the Library."}
            out["items"] = [{"name": i.get("name", ""), "image": i.get("image_id", ""), "state": i.get("state", ""),
                             "error": i.get("error", "")} for i in k["items"]]
            out["finished"] = k.get("state") == "done"
            out["status"] = next((f"{i['name']}: {i['state']}" for i in k["items"]
                                  if i.get("state") in ("drawing", "shaping")), "")
            out["zip"] = f"/api/3d/props/{m['id']}/zip"
    except HTTPException as e:
        return {**out, "error": str(e.detail)}
    if out["finished"]:
        m["saved"] = {k: out[k] for k in ("items", "finished", "error", "zip")}
        flows.save(f)
    return out


# ---------------- v0.81.0 settings by asking ----------------
# "app" settings live in the app window (this browser): the card changes them when it shows, with an Undo.
APP_SETTINGS: dict[str, tuple[str, list[str]]] = {
    "text_size": ("Text size", ["small", "normal", "large", "larger"]),
    "light_dark": ("Light or dark", ["light", "dark", "auto"]),
    "colors": ("Colour", ["teal", "violet", "ocean", "rose", "moss", "silver"]),
    "look": ("Look", ["glass", "solid"]),
    "chat_width": ("Chat width", ["normal", "wide"]),
    "less_motion": ("Less motion", ["on", "off"]),
    "zoom": ("Zoom", ["80%", "90%", "100%", "110%", "125%", "150%"]),
    "book_font": ("Book-style font for replies", ["on", "off"]),
    "done_sound": ("Sound when a reply is done", ["on", "off"]),
}
# "burrow" settings are stored by Burrow itself
BURROW_SETTINGS: dict[str, tuple[str, str, list[str]]] = {
    "read_aloud": ("Read replies aloud", "voice_auto_read", ["on", "off"]),
    "ask_first": ("How much the AI asks before doing things", "ask_level", ["always", "big", "never"]),
    "plan_first": ("Show a plan before big jobs", "plan_first", ["on", "off"]),
}


def _bool(v: str) -> bool:
    return v in ("on", "true", "yes")


async def _change_setting(args: dict[str, Any], ctx: dict[str, Any]) -> str:
    key, value = _s(args, "setting", 30).lower(), _s(args, "value", 20).lower()
    if not ctx.get("cid"):
        return "Changing a setting needs a chat."
    if key in APP_SETTINGS:
        label, ok = APP_SETTINGS[key]
        if value not in ok:
            return f"{label} can be: {', '.join(ok)}."
        f = _card(ctx["cid"], f"{label}: {value}", [{"label": "Undo", "detail": "", "do": {"type": "app_setting",
                                                                                       "value": value}}], kind="setting")
        f["data"]["setting"] = key
        flows.save(f)
        return f"Changed {label} to {value} (it changes on screen right away, with an Undo button). Say so in one line."
    if key in BURROW_SETTINGS:
        label, dbkey, ok = BURROW_SETTINGS[key]
        if value not in ok:
            return f"{label} can be: {', '.join(ok)}."
        old = db.get_setting(dbkey, None)
        db.set_setting(dbkey, _bool(value) if ok == ["on", "off"] else value)
        f = _card(ctx["cid"], f"{label}: {value}", [{"label": "Undo", "detail": "", "do": {"type": "undo_setting",
                                                                                       "value": dbkey}}], kind="setting")
        f["data"].update(setting=key, old=old, applied=True)
        flows.save(f)
        return f"Changed {label} to {value}. An Undo button is under this reply. Say so in one line."
    return ("That setting can't be changed from the chat yet. Settings that can: "
            + ", ".join(list(APP_SETTINGS) + list(BURROW_SETTINGS))
            + ". For anything else use open_tool with page settings.")


def applied(f: dict[str, Any], old: Any) -> dict[str, Any]:
    """The app changed an app-window setting for this card: keep what it was, for Undo."""
    if f["data"].get("card") == "setting" and not f["data"].get("applied"):
        f["data"].update(applied=True, old=old)
        flows.save(f)
    return flows.view(f)


# ---------------- v0.81.0 the tool picker ----------------
# Small local models get slower and pick worse with 25 tools at once. A quick word check picks the areas a message
# is about and offers only those tools (plus the always-useful ones). No area found = every tool, as before.

AREAS: list[tuple[re.Pattern[str], list[str]]] = [
    (re.compile(r"\b(clip|video|animate|move|moving|picture|draw|song|music|loop|sound|logo|3d|model of|texture|"
                r"icons?|tileset|sprite|sticker|lesson|teach me|learn)\b", re.I),
     ["make_clip", "make_song", "page_job"]),
    (re.compile(r"\b(models?|loras?|download|faster|slower|fits?|vram|graphics card|gpu)\b", re.I), ["find_models"]),
    (re.compile(r"\b(character|persona|look|train|lora)\b", re.I), ["make_character", "train_look"]),
    # v0.90.8: "plan" left out (Ben's tenth check: "make me a weekly meal plan" started a big goal instead of answering)
    (re.compile(r"\b(project|goal|chapters?|parts?|episodes?|draft|document|manuscript)\b", re.I),
     ["new_project", "start_goal", "write_document"]),
    (re.compile(r"\b(settings?|text|font|bigger|smaller|dark|light|theme|colou?rs?|read (it )?aloud|sound|motion|"
                r"wide|zoom|ask (me )?(first|before))\b", re.I), ["change_setting"]),
    (re.compile(r"\b(calendar|remind|to-?do|shopping list|agenda|appointment|spent|spending|budget)\b", re.I),
     ["add_to_calendar", "add_to_list", "my_agenda", "add_spending"]),
    (re.compile(r"\b(tools?|dice|roll|converter|calculator|generator)\b", re.I), ["make_tool", "run_my_tool"]),
    (re.compile(r"\b(past|earlier|last time|we talked|other chats?)\b", re.I), ["search_my_chats"]),
]
ALWAYS = ["ask_choice", "open_tool", "remember", "search_web"]


def pick_tools(text: str) -> list[str] | None:
    """The tools to offer for this message, or None for all of them."""
    names: list[str] = []
    for rx, tools in AREAS:
        if rx.search(text or ""):
            names += [t for t in tools if t not in names]
    if not names:
        return None
    if _LOOK.search(text or "") and not _MAKE_ASK.search(text or ""):
        # v0.84.1 "show me the texture for a grass block" is a look, not a job (Ben's chat started making one)
        names = [n for n in names if n not in ("make_clip", "make_song", "page_job")]
    return [n for n in ALWAYS + names if n in agent.ACTIONS]


_LOOK = re.compile(r"^\s*(please\s+)?(can you\s+|could you\s+)?(show me|let me see|what does|what do|what('?s| is) the)\b",
                   re.I)
_MAKE_ASK = re.compile(r"\b(draw|paint|make|generate|create|design|render|animate|build)\b", re.I)


# ---------------- the card's buttons ----------------

async def act_choice(f: dict[str, Any], index: int) -> dict[str, Any]:
    d = f["data"]
    opts = d.get("options") or []
    if d.get("card") == "form":  # v0.83.0 the app sent the answers as the user's message: the card just closes
        d["picked"] = index
        d["result"] = "Sent."
        f["state"] = "done"
        flows.save(f)
        return flows.view(f)
    if not (0 <= index < len(opts)):
        raise HTTPException(400, "Pick one of the options.")
    do = opts[index].get("do") or {}
    kind, value = do.get("type"), str(do.get("value") or "")
    result: dict[str, Any] = {}
    if kind == "send":
        result = {"send": value}
        if d.get("card", "ask") == "ask":  # v0.94.0 learn the usual answer to this kind of card
            from . import usuals
            usuals.note(d.get("question", ""), [o.get("label", "") for o in opts], opts[index].get("label", ""))
    elif kind == "change_usual":
        from . import usuals
        usuals.forget(value)
        q = str(do.get("question") or "").strip()
        result = {"send": f"Ask me again{': ' + q if q else ''} (I'd like to pick this time)", "note": "Asking again."}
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
    elif kind == "chat":
        return {**flows.view(f), "chat": value}
    elif kind == "app_setting":  # the Undo of an app-window setting: the app puts the old value back
        d["picked"] = index
        d["result"] = "Undone."
        f["state"] = "done"
        flows.save(f)
        return {**flows.view(f), "undo_app": {"setting": d.get("setting", ""), "old": d.get("old")}}
    elif kind == "undo_setting":
        if value in {v[1] for v in BURROW_SETTINGS.values()}:
            if d.get("old") is None:
                with db.tx() as conn:
                    conn.execute("DELETE FROM settings WHERE key = ?", (value,))
            else:
                db.set_setting(value, d["old"])
        result = {"note": "Undone."}
    elif kind == "run":  # v0.83.0 Go on a heads-up card
        from . import helpful
        out = await helpful.run_from_card(do, f.get("conversation_id") or d.get("cid") or "")
        result = {"note": "Started." if not out.startswith(("Couldn't", "No such")) else out[:200]}
    elif kind == "skip":
        result = {"note": "Not now."}
    elif kind == "form":  # the app sends the answers as the user's message; the card just closes
        d["picked"] = index
        d["result"] = "Sent."
        f["state"] = "done"
        flows.save(f)
        return flows.view(f)
    elif kind in ("subs_cancel", "subs_keep"):  # v0.97.0 forgotten subscriptions
        from . import subs
        result = {"note": subs.act(kind, value)}
    elif kind == "shots":  # v0.96.0 Start on a shot-list card
        from . import pictures, story_clips
        try:
            got = json.loads(value)
        except ValueError:
            got = {}
        shots = [str(x) for x in got.get("shots") or [] if str(x).strip()]
        pic = next((p for p in pictures.list_for(f.get("conversation_id") or d.get("cid") or "")
                    if p["id"] == got.get("pic") and p["image_ids"]), None)
        if not pic or not shots:
            raise HTTPException(409, "That picture isn't in the chat any more.")
        story_clips.start_clip(pic, shots[0], then=shots[1:])
        result = {"note": f"Started the {5 * len(shots)} second clip. It plays in the picture's spot when it's done."}
    elif kind == "get_music":
        from . import music
        if value not in music.KITS:
            raise HTTPException(400, "Unknown music model.")
        music.KITS[value].install()
        result = {"note": "Downloading the music model. Ask again for the music once it's done."}
    elif kind == "lookbank_train":  # v1.1.2 (batch 27, 5) Train on a look bank card in chat
        from . import lookbank
        c = db.get_character(value)
        if not c:
            raise HTTPException(409, "That character was deleted.")
        result = {"note": lookbank.start_retrain(c)}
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
    return {"setting": {"key": d.get("setting", ""), "applied": bool(d.get("applied")),
                        "value": next(((o.get("do") or {}).get("value") for o in d.get("options") or []
                                       if (o.get("do") or {}).get("type") == "app_setting"), None)}
            if d.get("card") == "setting" else None,
            "choice": {"question": d.get("question", ""), "kind": d.get("card", "ask"), "groups": d.get("groups") or [],
                       "context": d.get("context", ""), "why": d.get("why", ""),
                       "recommended": d.get("recommended", 0), "picked": d.get("picked", -1),
                       "result": d.get("result", ""),
                       "options": [{"label": o.get("label", ""), "detail": o.get("detail", ""), "badge": o.get("badge", ""),
                                    "image": o.get("image", ""), "gain": o.get("gain", ""), "cost": o.get("cost", ""),
                                    "action": (o.get("do") or {}).get("type", "")} for o in d.get("options") or []]},
            "made": made_view(f) if d.get("card") == "made" else None}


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
                           "detail": {"type": "string", "description": "one short sentence"},
                           "gain": {"type": "string", "description": "its main upside, a few words"},
                           "cost": {"type": "string", "description": "its main downside, a few words"}}}},
                       "context": {"type": "string", "description": "one line on what's going on, so the card makes sense alone"},
                       "why": {"type": "string", "description": "one short sentence: why the recommended option fits best"},
                       "recommended": {"type": "number", "description": "index of the best option, from 0"},
                       "more": {"type": "array", "description": "optional: up to 2 more questions for the same card "
                                "(only for a big, vague ask)", "items": {"type": "object", "properties": {
                                    "question": {"type": "string"},
                                    "options": {"type": "array", "items": {"type": "string"}}}}}}}},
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
    "three_looks": {"fn": _three_looks, "changes": False, "say": "Showing three looks",
                    "desc": "Before making a NEW web page, website or app in this chat, when the user hasn't said how "
                            "it should look and hasn't picked a look yet: show 3 quite different looks to pick from. "
                            "Not for changes to a page that already exists.",
                    "params": {"what": "string (the page, in a few words)",
                               "looks": "array of 3 objects {name, colors (3-5 #hex), font, feel (a few words)}"},
                    "required": ["looks"]},
    "make_clip": {"fn": _make_clip, "changes": True, "say": "Making a clip",
                  "desc": "Make a short video clip: animates the latest picture in this chat (or the next one you "
                          "draw). Use for 'make it move', 'animate this', 'turn it into a clip/video'. For a clip "
                          "longer than 5 seconds give shots: one line per 5 seconds (what happens, and the camera), "
                          "2 or 3 lines; the user OKs the shot list before it starts.",
                  "params": {"motion": "string (how it should move; empty = gentle natural movement)",
                             "seconds": "number (5, 10 or 15)",
                             "shots": "array of strings (one per 5 seconds, for 10 or 15 second clips)",
                             "new_picture": "boolean (true when the user wants a new picture first)"}, "required": []},
})
agent.ACTIONS.update({
    "page_job": {"fn": _page_job, "changes": True, "say": "Starting it on its page",
                 "desc": "Start making something on one of Burrow's pages, straight from the chat. Jobs: logo (logo "
                         "ideas), 3d_props (3D models; items = the things), texture (a Minecraft/pixel item or block "
                         "texture), mc_build (a Minecraft building made of real blocks, as a data pack: house, castle, "
                         "tower...), mc_model (a 3D Minecraft block model: a chair, lamp, statue...), icons (an icon pack; items = names), tileset (game tiles; items = terrains), "
                         "game_sounds (sound effects; items = names), game_music (a looping track), lesson (a lesson "
                         "chat on a topic; style = their level).",
                 "params": {"job": "string", "what": "string (what to make, in the user's words)",
                            "items": "string (comma-separated, optional)", "style": "string (optional)",
                            "colors": "string (optional)"}, "required": ["job", "what"]},
    "change_setting": {"fn": _change_setting, "changes": False, "say": "Changing a setting",
                       "desc": "Change one of Burrow's settings when the user asks (it shows an Undo button). "
                               + "; ".join(f"{k} = {v[0]} ({'/'.join(v[1])})" for k, v in APP_SETTINGS.items()) + "; "
                               + "; ".join(f"{k} = {v[0]} ({'/'.join(v[2])})" for k, v in BURROW_SETTINGS.items()),
                       "params": {"setting": "string", "value": "string"}, "required": ["setting", "value"]},
})
agent.EXTRA_WANTS.append(WANTS)

from . import moretools as _moretools  # noqa: E402 - v0.100.0 the rest of the pages, and "again but darker"
_moretools.install()
