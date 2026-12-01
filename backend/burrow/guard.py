"""Locks on Burrow's front door that work no matter which page you're on.

1. Only addresses that really are this PC or your home network are answered. A trick called "DNS rebinding" lets a
   website point its own name (evil.example) at 127.0.0.1, so your browser would treat Burrow as part of that
   website and let it read your chats and pictures. Such requests carry the website's name in the Host header, so
   anything that isn't localhost, a plain IP address or a home-network name (no dots, or .local/.lan/.home.arpa…)
   is refused.
2. Every answer carries headers that tell the browser: don't show Burrow inside another website's frame (stops
   "clickjacking"), don't tell other websites which Burrow page you came from, don't guess file types, and don't
   let pages inside Burrow (artifacts a model wrote) load anything from the internet or send your data out.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

HOME_SUFFIXES = (".localhost", ".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain")
_NAME = re.compile(r"^[a-z0-9_-]{1,63}$")  # one label: a computer name such as "bens-pc"

# The page itself and anything inside it (artifacts inherit this) may only talk to Burrow. Pictures may come from
# https too, because the model browser shows preview pictures from Civitai. Inline scripts stay allowed because
# artifacts (made by your own model, sandboxed with no access to Burrow) need them.
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https:",
    "media-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "worker-src 'self' blob:",
    "frame-src 'self' blob: data:",  # an artifact can't navigate its frame to some website and take data along
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
])
HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), geolocation=(), payment=(), usb=(), microphone=(self)",
}


def host_ok(host: str | None) -> bool:
    """True for addresses that can only mean this PC or a device on your home network."""
    if not host:
        return True  # very old clients send no Host at all; nothing for a website to abuse
    host = host.strip().lower()
    if host.startswith("["):  # [::1]:7700
        name = host[1:host.find("]")] if "]" in host else host[1:]
    else:
        name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    name = name.rstrip(".")
    try:
        ipaddress.ip_address(name)
        return True  # a plain address can't be "rebound" to another website
    except ValueError:
        pass
    if name == "localhost" or name.endswith(HOME_SUFFIXES):
        return True
    return bool(_NAME.match(name))  # "bens-pc", "testserver", "host.docker.internal" has dots -> see suffixes


def from_other_site(request: Request) -> bool:
    """Modern browsers say where a request comes from (Sec-Fetch-Site). Burrow's own page is "same-origin"; typing
    the address is "none". Anything else is another website (or another program's page on localhost) reaching in,
    for example a hidden <img> pointing at one of your pictures."""
    return request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none")


async def middleware(request: Request, call_next: Any) -> Any:
    if not host_ok(request.headers.get("host")):
        return JSONResponse({"detail": "Burrow only answers on this PC or your home network.", "code": "bad_host"},
                            status_code=421)
    from . import tls
    tls.note_host(request.headers.get("host"))  # the address your phone used goes into the https certificate
    if request.url.path.startswith("/api/") and from_other_site(request):
        return JSONResponse({"detail": "This request came from another website, so Burrow ignored it.",
                             "code": "foreign"}, status_code=403)
    response = await call_next(request)
    for k, v in HEADERS.items():
        response.headers.setdefault(k, v)
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")  # chats and pictures never sit in shared caches
    return response
