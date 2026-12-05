"""v0.77.0 Usage page: what Burrow did today and this week, counted from what's already saved (nothing new is
tracked, nothing leaves the PC)."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter

from . import db

router = APIRouter()


def _since(conn: Any, sql: str, t: float) -> int:
    try:
        return int(conn.execute(sql, (t,)).fetchone()[0] or 0)
    except Exception:  # noqa: BLE001 - a missing table on a very old database counts as none
        return 0


def counts(start: float) -> dict[str, int]:
    with db.tx() as conn:
        return {
            "sent": _since(conn, "SELECT COUNT(*) FROM messages WHERE role = 'user' AND created_at >= ?", start),
            "replies": _since(conn, "SELECT COUNT(*) FROM messages WHERE role = 'assistant' AND created_at >= ?", start),
            "words": _since(conn, "SELECT COALESCE(SUM(LENGTH(content) - LENGTH(REPLACE(content, ' ', '')) + 1), 0)"
                                  " FROM messages WHERE role = 'assistant' AND created_at >= ?", start),
            "chats": _since(conn, "SELECT COUNT(*) FROM conversations WHERE created_at >= ?", start),
            "pictures": _since(conn, "SELECT COUNT(*) FROM images WHERE created_at >= ?", start),
        }


@router.get("/api/usage")
def usage(offset_min: int = 0) -> dict[str, Any]:
    """offset_min: the computer's minutes ahead of UTC, so "today" starts at the user's midnight."""
    now = time.time()
    local = now + offset_min * 60
    midnight = now - (local % 86400)
    return {"today": counts(midnight), "week": counts(midnight - 6 * 86400)}
