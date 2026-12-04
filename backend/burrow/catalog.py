"""v0.54.0 The models folder's own list of what is in it (.burrow-models.json).

Each Windows account has its own Burrow database (chats, settings, and the list of models it knows). When several
accounts share one models folder, a model downloaded in one account would only show up in the other as a bare file
("local", no family, no trained words, no update check). So every model Burrow learns about is also noted in the
models folder itself, and on start each account adopts the notes for files it doesn't know yet, with everything the
downloading account knew. It also helps after reinstalling Burrow with the same models folder."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from . import config

FILE = ".burrow-models.json"
FIELDS = ("id", "kind", "repo", "name", "files", "size_bytes", "file_oids", "meta")
_lock = threading.Lock()


def path() -> Path:
    return config.MODELS_DIR / FILE


def read() -> dict[str, dict[str, Any]]:
    try:
        got = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in got.items() if isinstance(v, dict)} if isinstance(got, dict) else {}


def _write(notes: dict[str, dict[str, Any]]) -> None:
    tmp = path().with_name(f"{FILE}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(notes, indent=1), encoding="utf-8")
    for _ in range(5):  # another account may be reading it this very moment
        try:
            os.replace(tmp, path())
            return
        except PermissionError:
            time.sleep(0.1)
    tmp.unlink(missing_ok=True)


def remember(m: dict[str, Any]) -> None:
    """Never raises: the database is what counts, this note is a convenience."""
    try:
        with _lock:
            notes = read()
            notes[m["id"]] = {k: m.get(k) for k in FIELDS if k in m}
            _write(notes)
    except Exception:  # noqa: BLE001
        pass


def forget(mid: str) -> None:
    try:
        with _lock:
            notes = read()
            if notes.pop(mid, None) is not None:
                _write(notes)
    except Exception:  # noqa: BLE001
        pass


def adopt() -> int:
    """Models in the shared folder that this account's database doesn't know yet: add them, with their details."""
    from . import db
    added = 0
    for mid, m in read().items():
        try:
            if db.get_model(mid) or m.get("kind") not in ("llm", *config.KIND_DIRS):
                continue
            files = m.get("files") or []
            if not files or not (config.kind_dir(m["kind"]) / files[0]).exists():
                continue
            db.upsert_model({"id": mid, "kind": m["kind"], "repo": m.get("repo") or "local",
                             "name": m.get("name") or Path(files[0]).stem, "files": files,
                             "size_bytes": int(m.get("size_bytes") or 0), "file_oids": m.get("file_oids") or {},
                             "meta": m.get("meta") or {}}, share=False)
            added += 1
        except Exception:  # noqa: BLE001 - one odd note never stops the rest
            continue
    return added


def note_all() -> None:
    """Write down every model this account knows (so the other accounts get them too)."""
    from . import db
    try:
        with _lock:
            notes = read()
            for m in db.list_models():
                notes.setdefault(m["id"], {k: m.get(k) for k in FIELDS if k in m})
            _write(notes)
    except Exception:  # noqa: BLE001
        pass
