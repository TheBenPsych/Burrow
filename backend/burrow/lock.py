"""PIN lock.

With a PIN set, every /api/ call needs a session cookie that you get by typing the PIN. The PIN itself is never
stored: only a salted PBKDF2 hash. Sessions are kept (hashed) in the settings table so a restart doesn't sign you
out. Wrong guesses slow down: after 5 misses each new try waits longer.

"Blur pictures" is a separate, purely visual setting (the page blurs pictures until you click them).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import db

router = APIRouter()

COOKIE = "burrow_session"
ITERATIONS = 200_000
REMEMBER_DAYS = 30
SHORT_HOURS = 12
FREE_TRIES = 5
OPEN_PATHS = {"/api/health", "/api/lock/status", "/api/lock/unlock"}

_fails = {"count": 0, "until": 0.0}


def _hash(pin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), ITERATIONS).hex()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def pin_set() -> bool:
    return bool(db.get_setting("pin_hash", ""))


def check_pin(pin: str) -> bool:
    h, salt = db.get_setting("pin_hash", ""), db.get_setting("pin_salt", "")
    return bool(h and salt) and hmac.compare_digest(_hash(pin, salt), h)


def _sessions() -> dict[str, float]:
    now = time.time()
    return {k: v for k, v in (db.get_setting("pin_sessions", {}) or {}).items() if v > now}


def new_session(remember: bool) -> tuple[str, int]:
    token = secrets.token_urlsafe(32)
    life = REMEMBER_DAYS * 86400 if remember else SHORT_HOURS * 3600
    s = _sessions()
    s[_token_hash(token)] = time.time() + life
    db.set_setting("pin_sessions", dict(sorted(s.items(), key=lambda kv: -kv[1])[:20]))  # 20 devices at most
    return token, life


def valid(token: str | None) -> bool:
    return bool(token) and _token_hash(token or "") in _sessions()


def signed_in(request: Request) -> bool:
    return not pin_set() or valid(request.cookies.get(COOKIE))


def foreign(request: Request) -> bool:
    """True when another website (or a sandboxed page, such as something a model wrote) is trying to change things.

    Browsers send an Origin header with every request that changes something. Burrow's own page has the same
    address as the request; anything else is some other page open on this PC poking at localhost."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return False
    origin = request.headers.get("origin")
    if origin is None:
        return False  # not a browser (or an old one): nothing to compare
    return urlsplit(origin).netloc.lower() != (request.headers.get("host") or "").lower()


async def middleware(request: Request, call_next: Any) -> Any:
    path = request.url.path
    if path.startswith("/api/") and foreign(request):
        return JSONResponse({"detail": "This request came from another website, so Burrow ignored it.",
                             "code": "foreign"}, status_code=403)
    if path.startswith("/api/") and path not in OPEN_PATHS and pin_set() and not valid(request.cookies.get(COOKIE)):
        return JSONResponse({"detail": "Burrow is locked. Type your PIN to open it.", "code": "locked"}, status_code=401)
    return await call_next(request)


def _set_cookie(resp: Response, token: str, life: int) -> None:
    resp.set_cookie(COOKIE, token, max_age=life, httponly=True, samesite="strict", path="/")


@router.get("/api/lock/status")
def status(request: Request) -> dict[str, Any]:
    return {"pin_set": pin_set(), "unlocked": signed_in(request), "blur": bool(db.get_setting("blur_images", False)),
            "wait_s": max(0, int(_fails["until"] - time.time()))}


class UnlockIn(BaseModel):
    pin: str = Field(..., max_length=64)
    remember: bool = True


@router.post("/api/lock/unlock")
def unlock(body: UnlockIn, response: Response) -> dict[str, Any]:
    if not pin_set():
        return {"ok": True}
    wait = _fails["until"] - time.time()
    if wait > 0:
        raise HTTPException(429, f"Too many wrong tries. Wait {int(wait) + 1} seconds and try again.")
    if not check_pin(body.pin):
        _fails["count"] += 1
        if _fails["count"] >= FREE_TRIES:
            _fails["until"] = time.time() + min(2 ** (_fails["count"] - FREE_TRIES) * 15, 900)
        raise HTTPException(403, "That PIN isn't right.")
    _fails.update(count=0, until=0.0)
    token, life = new_session(body.remember)
    _set_cookie(response, token, life)
    return {"ok": True}


@router.post("/api/lock/lock")
def lock_now(request: Request, response: Response) -> dict[str, bool]:
    """Sign this device out (the PIN is needed again)."""
    token = request.cookies.get(COOKIE)
    if token:
        s = _sessions()
        s.pop(_token_hash(token), None)
        db.set_setting("pin_sessions", s)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


class PinIn(BaseModel):
    pin: str = Field("", max_length=64)          # the new PIN ("" removes it)
    current: str = Field("", max_length=64)      # needed to change or remove an existing PIN


@router.put("/api/lock/pin")
def set_pin(body: PinIn, request: Request, response: Response) -> dict[str, Any]:
    if pin_set() and not check_pin(body.current):
        raise HTTPException(403, "Type your current PIN first.")
    pin = body.pin.strip()
    if not pin:
        from . import phone
        if phone.wanted():
            raise HTTPException(400, "Turn off phone access first: without a PIN anyone on your Wi-Fi could open Burrow.")
        for k in ("pin_hash", "pin_salt", "pin_sessions"):
            db.set_setting(k, "" if k != "pin_sessions" else {})
        response.delete_cookie(COOKIE, path="/")
        return {"pin_set": False}
    if len(pin) < 4 or not pin.isdigit():
        raise HTTPException(400, "Use at least 4 numbers for the PIN.")
    salt = secrets.token_hex(16)
    db.set_setting("pin_salt", salt)
    db.set_setting("pin_hash", _hash(pin, salt))
    db.set_setting("pin_sessions", {})  # every other device has to type the new PIN
    token, life = new_session(True)
    _set_cookie(response, token, life)
    return {"pin_set": True}


class BlurIn(BaseModel):
    blur: bool


@router.put("/api/lock/blur")
def set_blur(body: BlurIn) -> dict[str, bool]:
    db.set_setting("blur_images", body.blur)
    return {"blur": body.blur}


def reset_pin() -> None:
    """Forgot the PIN: remove it and turn phone access off. The desktop app does this from its Start menu entry
    "Reset Burrow PIN" (Burrow.exe --reset-pin); the Docker version with python -m burrow.lock --reset."""
    db.connect()
    for key, empty in (("pin_hash", ""), ("pin_salt", ""), ("pin_sessions", {}), ("phone_access", False)):
        db.set_setting(key, empty)
    db.close()


if __name__ == "__main__":  # Forgot the PIN (Docker version): docker exec burrow python -m burrow.lock --reset
    import sys
    if "--reset" in sys.argv:
        reset_pin()
        print("Done: the PIN is removed and phone access is off. Restart Burrow (Stop Burrow, then Start Burrow).")
    else:
        print("Usage: python -m burrow.lock --reset")
