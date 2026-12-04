"""What is Burrow in the middle of right now?

Asked before anything that restarts or turns off Burrow (update, shut down, the phone-access switch, restoring a
backup), so a long job such as training a character's look is never killed by a stray click.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from . import downloads, hold, images, llm

router = APIRouter()


def gpu_jobs() -> bool:
    """Is a job using the picture engine (pictures, a changed picture, a video clip, an audiobook read with feeling)?
    Anything that would stop the picture engine or bring the chat model back waits for these (v0.36.1): before, a
    chat message sent during a clip or an edit closed the engine and lost the job."""
    from . import comfy, editor, engine_jobs, video, voice_plus  # late imports: they import this module's neighbours
    return (images.manager.busy() or editor.manager.busy() or video.manager.busy() or comfy.manager.busy
            or voice_plus.book_on_gpu() or engine_jobs.manager.busy())


def reasons(*, with_downloads: bool = True) -> list[str]:
    out: list[str] = []
    if hold.busy():
        out.append(((hold.holder or {}).get("text") or "A job that needs the whole graphics card is running")
                   + ". Stopping now loses that work.")
    if images.manager.busy():
        out.append("Pictures are being made.")
    from . import editor  # late import, like video
    if editor.manager.busy():
        out.append("A picture is being changed.")
    from . import voice_plus
    if any(b["state"] == "working" for b in voice_plus.books.values()):
        out.append("An audiobook is being recorded.")
    from . import engine_jobs
    for j in engine_jobs.manager.jobs.values():
        if j["state"] in ("queued", "preparing", "running"):
            out.append(f"{j['label']} is being made.")
            break
    from . import video  # late import: video imports this module's neighbours
    if video.manager.busy() and not hold.busy():
        out.append("A video clip is being made.")
    from . import coder
    if coder.busy():
        out.append("The coding helper is working on a task.")
    elif llm.manager.active > 0:
        out.append("A reply is being written.")
    if with_downloads and any(j["state"] in ("queued", "downloading") for j in downloads.manager.list()):
        out.append("A model is downloading (it picks up where it stopped next time).")
    return out


def check(force: bool = False, *, what: str, with_downloads: bool = True) -> None:
    """Raise a 409 that says what is still running, unless `force` is set."""
    why = reasons(with_downloads=with_downloads)
    if why and not force:
        raise HTTPException(409, f"Burrow is busy, so it didn't {what}. " + " ".join(why))


@router.get("/api/busy")
def get_busy() -> dict[str, list[str]]:
    return {"reasons": reasons()}
