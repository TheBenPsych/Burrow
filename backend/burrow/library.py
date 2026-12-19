"""v0.100.0 (batch 20, idea 7): one Library page for everything Burrow made.

Pictures, clips, songs and sounds, Video-and-audio results (GIFs, ringtones, subtitles...), and 3D models, newest
first, in one list with a kind filter and a search box. Each thing links to the page it came from and its file.
Nothing is copied: each page still owns its things.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from . import db

router = APIRouter()
KINDS = ("picture", "clip", "sound", "studio", "3d", "page", "file")
EACH = 300


def _pictures(n: int) -> list[dict[str, Any]]:
    return [{"kind": "picture", "id": i["id"], "title": (i.get("prompt") or "A picture")[:120], "at": i["created_at"],
             "thumb": f"/api/images/{i['id']}/thumb", "file": f"/api/images/{i['id']}/file", "open": "#/image",
             "fav": bool(i.get("favorite"))} for i in db.list_images(n)]


def _clips(n: int) -> list[dict[str, Any]]:
    from . import video
    return [{"kind": "clip", "id": v["id"], "title": (v.get("prompt") or "A clip")[:120], "at": v["created_at"],
             "thumb": f"/api/images/{v['image_id']}/thumb" if v.get("image_id") else "",
             "file": f"/api/videos/{v['id']}/file", "open": f"#/video/{v['id']}", "fav": bool(v.get("favorite")),
             "seconds": v.get("seconds", 0)} for v in video.list_videos(n)]


def _sounds(n: int) -> list[dict[str, Any]]:
    from . import music
    return [{"kind": "sound", "id": t["id"], "title": (t.get("title") or t.get("prompt") or "A sound")[:120],
             "at": t["created_at"], "thumb": "", "file": f"/api/music/tracks/{t['id']}/file", "open": "#/sounds",
             "seconds": t.get("seconds", 0), "sub": "sound effect" if t.get("kind") == "sfx" else "song"}
            for t in music.list_tracks(limit=n)]


def _studio(n: int) -> list[dict[str, Any]]:
    from . import avstudio
    out = []
    for it in list(reversed(avstudio._items()))[:n]:
        files = it.get("files") or []
        if not files:
            continue
        out.append({"kind": "studio", "id": it["id"], "title": it.get("label") or "From Video and audio",
                    "at": it.get("at", 0), "thumb": f"/api/av/files/{files[0]}" if files[0].endswith(".gif") else "",
                    "file": f"/api/av/files/{files[0]}", "open": "#/av", "sub": it.get("kind", "")})
    return out


def _models3d(n: int) -> list[dict[str, Any]]:
    from . import figure
    return [{"kind": "3d", "id": f["id"], "title": f.get("title") or "A 3D model", "at": f["created_at"],
             "thumb": f"/api/images/{f['image_id']}/thumb" if f.get("image_id") else "",
             "file": f"/api/figures/{f['id']}/file", "open": "#/3d", "sub": f.get("kind", "")}
            for f in figure.list_all()[:n]]


_PAGE_SUB = {"html": "web page", "svg": "drawing", "mermaid": "diagram", "markdown": "document", "code": "code"}


def _made(n: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """v1.3.1 (Ben's test: the Word document and the game picker page the chat made were nowhere to be found):
    pages and documents from chats (newest version of each) and files the AI wrote (Word, PDF, Excel...)."""
    from . import artifacts
    pages: dict[tuple[str, str], dict[str, Any]] = {}
    files: list[dict[str, Any]] = []
    for m in db.artifact_messages(2000):
        try:
            found = artifacts.parse(m["content"] or "")["artifacts"]
        except Exception:  # noqa: BLE001
            found = []
        for a in found:
            key = (m["conversation_id"], a["id"])
            if not a["complete"] or not a["content"].strip() or key in pages:
                continue
            pages[key] = {"kind": "page", "id": f"{m['conversation_id']}:{a['id']}", "title": a["title"] or "A page",
                          "at": m["created_at"], "thumb": "", "file": "", "open": f"#/chat/{m['conversation_id']}",
                          "art": {"cid": m["conversation_id"], "id": a["id"]},
                          "sub": f"{_PAGE_SUB.get(a['type'], a['type'])} · {m.get('chat_title') or 'a chat'}"}
        for i, f in enumerate(artifacts.made_files(m["content"] or "")):
            if f["complete"] and f["content"].strip():
                ext = f["name"].rsplit(".", 1)[-1].lower() if "." in f["name"] else "txt"
                files.append({"kind": "file", "id": f"{m['id']}:{i}", "title": f["name"], "at": m["created_at"],
                              "thumb": "", "file": f"/api/library/made/{m['id']}/{i}", "open": f"#/chat/{m['conversation_id']}",
                              "sub": f"{ext.upper()} · {m.get('chat_title') or 'a chat'}"})
    return list(pages.values())[:n], files[:n]


def _pages(n: int) -> list[dict[str, Any]]:
    return _made(n)[0]


def _files(n: int) -> list[dict[str, Any]]:
    return _made(n)[1]


SOURCES = {"picture": _pictures, "clip": _clips, "sound": _sounds, "studio": _studio, "3d": _models3d,
           "page": _pages, "file": _files}


def everything(kind: str = "", q: str = "", limit: int = 200, before: float = 0) -> dict[str, Any]:
    got: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    for k, fn in SOURCES.items():
        try:
            rows = fn(EACH)
        except Exception:  # noqa: BLE001 - a page whose table doesn't exist yet has nothing to show
            rows = []
        counts[k] = len(rows)
        if not kind or kind == k:
            got += rows
    words = [w for w in q.lower().split() if w]
    if words:
        got = [r for r in got if all(w in f"{r['title']} {r.get('sub', '')} {r['kind']}".lower() for w in words)]
    if before:
        got = [r for r in got if r["at"] < before]
    got.sort(key=lambda r: -float(r["at"] or 0))
    limit = max(1, min(limit, 500))
    return {"items": got[:limit], "counts": counts, "more": len(got) > limit}


@router.get("/api/library")
def api_library(kind: str = "", q: str = "", limit: int = 200, before: float = 0) -> dict[str, Any]:
    return everything(kind if kind in KINDS else "", q[:200], limit, before)


@router.get("/api/library/made/{message_id}/{index}")
def made_file(message_id: str, index: int) -> Any:
    """v1.3.1 a file the AI wrote in a chat, made into the real file (Word, PDF, Excel...) for download."""
    from fastapi import HTTPException, Response
    from urllib.parse import quote
    from . import artifacts, docmake
    m = db.get_message(message_id)
    files = artifacts.made_files((m or {}).get("content") or "")
    if not m or not 0 <= index < len(files):
        raise HTTPException(404, "That file isn't there any more.")
    data, mime, name = docmake.make(files[index]["name"], files[index]["content"])
    return Response(data, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
