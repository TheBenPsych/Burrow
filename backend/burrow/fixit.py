"""v0.42.0 Plain-words errors with a Fix it button.

Every red error box on the page asks Burrow "what does this mean?" (suggest). For errors Burrow recognises, it shows
one plain sentence and a button that fixes the problem (free the graphics card, restart an engine, clear temporary
files, open the right setting...). Unknown errors keep the usual "Copy for Claude" button.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import autolog, db, llm

router = APIRouter()

# (pattern, key, plain sentence, action, button label). The first match wins; order = most specific first.
RULES: list[tuple[str, str, str, str, str]] = [
    (r"disk is full|no space left|not enough (?:disk|free) space|ENOSPC", "disk",
     "Your disk is full. Burrow can clear its temporary files to make room.", "tidy", "Clear temporary files"),
    (r"chat engine stopped|engine_crashed|stopped in the middle of the reply", "chat_crash",
     "The chat engine stopped, usually because it ran out of graphics memory. Burrow can start it again with "
     "safer settings.", "restart_chat", "Restart it safely"),
    (r"needs about [\d.]+ GB of VRAM|stopped to protect your PC|out of (?:video |graphics )?memory|CUDA error|"
     r"not enough VRAM|ran out of (?:graphics )?memory", "vram",
     "The graphics card is full. Burrow can free it (it unloads models and closes the picture engine) so you can try "
     "again.", "free_memory", "Free the graphics card"),
    (r"(?:image|picture) engine (?:stopped|crashed|isn't running)|ComfyUI (?:stopped|exited)", "pictures_crash",
     "The picture engine stopped. Burrow can restart it; your next picture starts it fresh.", "restart_pictures",
     "Restart the picture engine"),
    (r"No chat model is loaded|Load a chat model first|didn't finish loading", "no_model",
     "No chat model is loaded yet. Burrow can load the one you used last.", "load_chat", "Load my chat model"),
    (r"connection kept dropping|Lost the connection|ConnectError|ConnectTimeout|ReadTimeout|internet", "network",
     "The internet connection dropped. Check it's working; Burrow can carry on any paused downloads.",
     "resume_downloads", "Carry on downloads"),
    (r"going online is off|online_checks", "offline",
     "Going online is switched off in Settings, so Burrow can't reach the web for this.", "go:#/settings/privacy",
     "Open Privacy settings"),
    (r"still being made|still busy|switching models right now|still writing", "busy",
     "Burrow is busy with something else right now. Wait for it to finish, then try again.", "", ""),
    (r"look is training|graphics card is taken", "training",
     "A character's look is training and has the whole graphics card. It finishes by itself.", "", ""),
]
_RULES = [(re.compile(p, re.I), k, plain, action, label) for p, k, plain, action, label in RULES]


def suggest(text: str) -> dict[str, Any] | None:
    for rx, key, plain, action, label in _RULES:
        if rx.search(text or ""):
            return {"key": key, "plain": plain, "action": action, "label": label}
    return None


class SuggestIn(BaseModel):
    text: str = Field("", max_length=8000)


class RunIn(BaseModel):
    action: str = Field(..., max_length=60)


@router.post("/api/fixit/suggest")
def post_suggest(body: SuggestIn) -> dict[str, Any]:
    return suggest(body.text) or {}


async def run(action: str) -> str:
    from . import comfy, downloads, health, startup, upkeep  # late import
    if action == "tidy":
        freed = await health.auto_tidy(force=True)
        return f"Cleared {freed / 2 ** 30:.1f} GB of temporary files." if freed else "There were no temporary files to clear."
    if action == "free_memory":
        out = await upkeep.free_memory()
        return out["message"] + " Try again now."
    if action == "restart_chat":
        last = db.get_setting("last_model", {}) or {}
        mid = last.get("model_id") or llm.manager.model_id
        if not mid:
            raise HTTPException(409, "There's no chat model to restart. Pick one from the model menu.")
        from . import selfheal
        st = await selfheal.recover_chat(mid, int(last.get("ctx") or llm.manager.ctx or 8192), "Fix it button")
        return f"{st.get('model_name') or 'The chat model'} is running again with {(st.get('ctx') or 0) // 1024}K memory."
    if action == "restart_pictures":
        await comfy.manager.stop()
        autolog.record("heal", "Restarted the picture engine (Fix it button).")
        return "The picture engine was closed; it starts fresh with your next picture."
    if action == "load_chat":
        if not startup.can_auto_load():
            raise HTTPException(409, "Burrow can't load a model by itself right now. Pick one from the model menu.")
        await startup.auto_load(delay=0)
        st = llm.manager.status()
        if st["state"] != "ready":
            raise HTTPException(409, startup.state.get("note") or "The chat model didn't load. Pick one from the model menu.")
        return f"{st['model_name']} is loaded."
    if action == "resume_downloads":
        n = downloads.manager.resume_all()
        for j in downloads.manager.list():
            if j["state"] == "error":
                downloads.manager.retry(j["id"])
                n += 1
        return f"Carrying on {n} download{'s' if n != 1 else ''}." if n else "There were no downloads to carry on."
    raise HTTPException(400, "Unknown fix.")


@router.post("/api/fixit/run")
async def post_run(body: RunIn) -> dict[str, Any]:
    return {"message": await run(body.action)}
