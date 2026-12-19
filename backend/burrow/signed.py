"""Signed updates: Burrow only trusts an installer whose signature was made with Burrow's release key.

The release build signs "burrow-update-v1 / version / SHA-256 of Burrow-Setup.exe" with a private key that only the
release build can read (a GitHub secret). The public half is below. A file hash alone comes from the same place as
the file, so it can't catch a release that was swapped on GitHub; a signature can."""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path

RELEASE_KEY = "MLLcAfZFSyU1ywYHGVo86aItmFRgRfGdiYMbPGjCHuc="  # public half (Ed25519, base64); safe to publish
SIG_ASSET = "Burrow-Setup.exe.sig"
# False while the first signed releases go out: a release with a signature must pass it, one without is still
# accepted. Set to True once a signed release has been seen working on a real PC, so a stripped signature is refused.
REQUIRED = False


def message(version: str, sha256: str) -> bytes:
    return f"burrow-update-v1\n{version.strip()}\n{sha256.strip().lower()}\n".encode()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def good(version: str, sha256: str, signature: str, key: str | None = None) -> bool:
    """The base64 signature is the release key's signature of this version and file hash."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(key or RELEASE_KEY)).verify(
            base64.b64decode((signature or "").strip(), validate=True), message(version, sha256))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def check(path: Path, version: str, signature: str | None) -> str:
    """"" when the installer may be run, else the reason to show. No signature is only fine while REQUIRED is off."""
    if not signature:
        return ("This update has no signature from Burrow's release key, so Burrow didn't install it."
                if REQUIRED else "")
    if not good(version, file_sha256(path), signature):
        return ("This update's signature doesn't match Burrow's release key, so Burrow didn't install it. "
                "Nothing was changed. Try again later, or tell Claude.")
    return ""
