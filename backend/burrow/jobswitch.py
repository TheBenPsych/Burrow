"""Switching to a better model for the job (optional, Settings → "Switch models for building").

When a message asks Burrow to build something (a web page, app, diagram or code) and a better "building" model is
installed, Burrow loads that model for the reply, with a visible "Switching to … for this job" step and banner, and
puts your usual model back when the chat moves on to something else. It never loads anything that doesn't fit:
llm.load runs the same VRAM fit check as everywhere else, and if the builder doesn't fit, the current model stays.

Which model counts as the builder:
  - Settings "builder_model" = an installed model id: that one.
  - "auto" (default): the model of the recommended Coding setup for your graphics card, if it's installed.
"""

from __future__ import annotations

from typing import Any

from . import artifacts, coding, db, gpu, llm, recommend


def enabled() -> bool:
    return bool(db.get_setting("job_switch", True))


def builder() -> dict[str, Any] | None:
    """The installed model to use for building jobs, or None."""
    pick = db.get_setting("builder_model", "auto") or "auto"
    if pick != "auto":
        m = db.get_model(pick)
        return m if m and m["kind"] == "llm" else None
    try:
        data = recommend.current()
        tier = recommend.tier_for(gpu.status(), data)
        tiers = sorted(data["tiers"], key=lambda t: t["min_gb"], reverse=True)
        if tier:  # your tier first, then smaller ones
            tiers = [t for t in tiers if t["min_gb"] <= tier["min_gb"]]
        for t in tiers:
            s = next((x for x in data["setups"] if x["project"] == "coding" and x["tier"] == t["id"]), None)
            if not s:
                continue
            for p in s.get("picks", []):
                m = data["models"].get(p["model"])
                have = recommend.installed(m) if m else None
                if have and have.get("kind") == "llm":
                    return have
    except Exception:  # noqa: BLE001 - recommendations are a nice-to-have, never break chat over them
        return None
    return None


class JobSwitch:
    def __init__(self) -> None:
        # While switched: {"back": {"model_id", "ctx", "gpu_layers"}, "to": model_id, "cid": chat id}
        self.active: dict[str, Any] | None = None

    def status(self) -> dict[str, Any] | None:
        if not self.active:
            return None
        to = db.get_model(self.active["to"]) or {}
        back = db.get_model(self.active["back"].get("model_id") or "") or {}
        return {"to_name": to.get("name", ""), "back_name": back.get("name", ""), "cid": self.active["cid"]}

    def plan(self, conv: dict[str, Any], text: str, history: list[dict[str, Any]], ai_name: str) -> dict[str, Any] | None:
        """What to do before this reply: {"do": "to", model} / {"do": "back", ...} / None."""
        current = llm.manager.status().get("model_id") or (db.get_setting("last_model") or {}).get("model_id")
        last_reply = next((m["content"] for m in reversed(history) if m["role"] == "assistant"), "")
        if self.active:
            if current != self.active["to"]:  # another model was picked by hand: forget the switch
                self.active = None
                return None
            still = self.active["cid"] == conv["id"] and (
                not text or artifacts.wants_builder(text) or artifacts.has_artifact(last_reply)
                or coding.wants_in(conv, text, last_reply))
            return None if still else {"do": "back", **self.active["back"]}
        if not enabled() or not text:
            return None
        code = coding.wants_in(conv, text, last_reply)  # v0.40.0: any coding question, any chat
        if not code:
            if not artifacts.setting_on(conv) or not artifacts.wants_builder(text):
                return None
            if ai_name == "Storyteller" and not artifacts._STRONG.search(text):
                return None  # "show the next page of the story" is not a building job
        b = builder()
        if not b or b["id"] == current:
            return None
        return {"do": "to", "model": b}

    def remember(self, back: dict[str, Any], to: str, cid: str) -> None:
        self.active = {"back": back, "to": to, "cid": cid}

    def forget(self) -> None:
        self.active = None


switch = JobSwitch()
