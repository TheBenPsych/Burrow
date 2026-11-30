"""Take hidden text out of PNG pictures before they leave Burrow.

Image engines like to write the whole prompt (and their settings) into a PNG's text chunks. That text travels along
when you save or share a picture, so it is removed from new pictures (ComfyUI runs with --disable-metadata) and from
older ones whenever you download them. Only the text chunks go; the picture itself is untouched (no re-encoding).
"""

from __future__ import annotations

import struct
import zlib

SIG = b"\x89PNG\r\n\x1a\n"
TEXT = {b"tEXt", b"zTXt", b"iTXt", b"eXIf"}


def has_text(data: bytes) -> bool:
    return data.startswith(SIG) and any(t in data for t in TEXT)


def strip(data: bytes) -> bytes:
    """The same PNG without text/EXIF chunks. Anything that isn't a well-formed PNG comes back unchanged."""
    if not data.startswith(SIG):
        return data
    out, i = [SIG], len(SIG)
    while i + 12 <= len(data):
        (length,) = struct.unpack(">I", data[i:i + 4])
        kind = data[i + 4:i + 8]
        end = i + 12 + length
        if end > len(data):
            return data  # damaged: leave it alone
        if kind not in TEXT:
            out.append(data[i:end])
        i = end
        if kind == b"IEND":
            break
    return b"".join(out)


def text_chunk(key: str, value: str) -> bytes:
    """A tEXt chunk (used by tests)."""
    body = key.encode("latin-1") + b"\0" + value.encode("latin-1", "replace")
    return struct.pack(">I", len(body)) + b"tEXt" + body + struct.pack(">I", zlib.crc32(b"tEXt" + body) & 0xFFFFFFFF)
