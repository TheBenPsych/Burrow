"""Signed updates: Burrow only trusts an installer whose signature was made with Burrow's release key.

The release build signs (RSA 3072, SHA-256) "burrow-update-v1 / version / SHA-256 of Burrow-Setup.exe" with a private key that only the
release build can read (a GitHub secret). The public half is below. A file hash alone comes from the same place as
the file, so it can't catch a release that was swapped on GitHub; a signature can."""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path

# Public half of the release key: the RSA modulus (base64) as the key-making command prints it. Safe to publish.
# Made on the owner's PC on 2026-12-19: the private half never left his PC and GitHub's secret store.
RELEASE_KEY = (
    "w/PHM6QRUYmTFlfWMQ0TCvcRa40ggp4t4nDTuKetxR9sAvyi5Kwn4hKSISQ0mJkpkhDw38m+zNj8fdAmZYM2KFUb6Zk+tD1Zt+OX"
    "MUiKNvPRvLOFLc5irEyZwJH5u/iYSHzzY94aVZxNsaB8Cxkl9/hC5wwGOZyKnibdeMlso8HU8dOEiuTfi7kgIBxmn4reToyGrmmQ"
    "aBDzFfzk8uZUCgaxDCh7J6JXpwwMFNQpWizMFCT2LQLjtmxQNxOTdYInIoLyNuqCgKZP/HYengJWmxKPXE3lC2gXEHdid2gYv5Ug"
    "/K/dU0MJ8m0SzI3DQ9Bn+ot7M5oydS7oXoQ/5a4J9gzj2fg2+FOAD4tsqNPMgNNlYGV2I/f7DuYj8nv2XbQPulGSVjhRaHpBj5YL"
    "kObItxdVaUJIxCAggRFWTO3Gt413mtYq/SqMJuyqQeBczWv5fYhAYwQmqCsluoVDKAlnCpSYlhdlP8Q3DpWR+iEeXuljptaTl9XT"
    "FShkYOwSPwUh"
)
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


def public_key(key: str | None = None):  # noqa: ANN201 - cryptography's key object
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers
    return RSAPublicNumbers(65537, int.from_bytes(base64.b64decode(key or RELEASE_KEY, validate=True), "big")).public_key()


def good(version: str, sha256: str, signature: str, key: str | None = None) -> bool:
    """The base64 signature is the release key's signature (RSA, SHA-256) of this version and file hash."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    if not (key or RELEASE_KEY):
        return False
    try:
        public_key(key).verify(base64.b64decode((signature or "").strip(), validate=True), message(version, sha256),
                               padding.PKCS1v15(), hashes.SHA256())
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def check(path: Path, version: str, signature: str | None) -> str:
    """"" when the installer may be run, else the reason to show. No signature is only fine while REQUIRED is off."""
    if not RELEASE_KEY and not REQUIRED:
        return ""  # no release key in this build yet: nothing to check against
    if not signature:
        return ("This update has no signature from Burrow's release key, so Burrow didn't install it."
                if REQUIRED else "")
    if not good(version, file_sha256(path), signature):
        return ("This update's signature doesn't match Burrow's release key, so Burrow didn't install it. "
                "Nothing was changed. Try again later, or tell Claude.")
    return ""
