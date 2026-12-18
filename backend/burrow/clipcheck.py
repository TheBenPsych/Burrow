"""v0.97.0 (batch 17, idea 3) clips check themselves, like pictures do.

After a clip is made, a few of its frames are looked at on the processor (nothing extra on the graphics card):
- does it really move? (frames that barely change mean a still clip),
- is what you asked for in it? (the picture tagger, the same check pictures get),
- do the characters still look like themselves? (the face match from v0.93.0, on frames instead of a picture; also
  TODO 18.1).
A Fast single clip that fails is made once more with a new seed and the better of the two is kept. Any other clip just
says what's off under it, so you can decide.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import numpy as np

from . import db

MOVE_MIN = 1.2  # average change between sampled frames (0-255 grey levels) below which a clip counts as still
FACE_PASS = 70
LOOKS = 6


def on() -> bool:
    return db.get_setting("clip_check", True) is not False


def motion(frames: list[Any]) -> float:
    """Average change between neighbouring frames (small grey copies), 0-255."""
    small = [np.asarray(im.convert("L").resize((64, 64)), dtype=np.float32) for im in frames]
    if len(small) < 2:
        return 0.0
    return float(np.mean([np.abs(a - b).mean() for a, b in zip(small, small[1:])]))


def check(path: Path, prompt: str, character_ids: list[str] | None = None) -> dict[str, Any]:
    """What a finished clip looks like. Never raises: on any problem it says nothing is wrong."""
    try:
        from . import media, watch
        info = media.probe(path)
        secs = float(info.get("seconds") or 0)
        times = [secs * (k + 0.5) / LOOKS for k in range(LOOKS)] if secs else [0.0]
        frames = [im for _, im in watch.grab(path, times, 512)]
        if not frames:
            return {"ok": True, "notes": []}
        out: dict[str, Any] = {"move": round(motion(frames), 2)}
        notes = []
        if out["move"] < MOVE_MIN:
            notes.append("It barely moves.")
        with tempfile.TemporaryDirectory(prefix="burrow-clipcheck-") as tmp:
            pngs = []
            for i in (len(frames) // 2, len(frames) - 1, 0):
                p = Path(tmp) / f"f{i}.png"
                frames[i].convert("RGB").save(p)
                pngs.append(p)
            from . import askcheck, tagger
            wanted = askcheck.checkable(prompt or "") if tagger.have_model() else []
            if len(wanted) >= 2:
                got = [askcheck.score(p, wanted) for p in pngs[:2]]
                best = max(got, key=lambda x: x[0])
                out.update(score=round(best[0], 2), missing=best[1][:5])
                if best[0] < askcheck.PASS:
                    notes.append("Missing: " + ", ".join(best[1][:3]) + ".")
            faces = []
            for cid in (character_ids or [])[:2]:
                c = db.get_character(cid)
                if not c:
                    continue
                from . import facematch
                got_f = [s for s in (facematch.score(p, c) for p in pngs) if s is not None]
                if got_f:
                    faces.append({"name": c["name"], "score": int(min(got_f))})
            if faces:
                out["faces"] = faces
                for f in faces:
                    if f["score"] < FACE_PASS:
                        notes.append(f"{f['name']} drifts from their look ({f['score']}% match).")
        out.update(notes=notes, ok=not notes)
        return out
    except Exception as e:  # noqa: BLE001 - never lose a clip over the check
        return {"ok": True, "notes": [], "error": str(e)[:200]}


def rank(c: dict[str, Any]) -> float:
    """Higher is better: passing first, then movement, what was asked for and faces."""
    face = min([f["score"] for f in c.get("faces") or []] or [100]) / 100
    return (2 if c.get("ok") else 0) + min(float(c.get("move") or 0), 10) / 10 + float(c.get("score") or 1) + face
