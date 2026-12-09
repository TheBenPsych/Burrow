"""Read the small metadata header of a .gguf file (no need to load the model)."""

from __future__ import annotations

import io
import math
import struct
from pathlib import Path
from typing import Any, BinaryIO

_SCALAR = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
_STRING, _ARRAY = 8, 9


SAMPLING_PREFIX = "general.sampling."


class GGUFError(ValueError):
    pass


def _read(f: BinaryIO, fmt: str) -> Any:
    size = struct.calcsize(fmt)
    data = f.read(size)
    if len(data) != size:
        raise GGUFError("Unexpected end of file")
    return struct.unpack(fmt, data)[0]


def _read_str(f: BinaryIO) -> str:
    n = _read(f, "<Q")
    if n > 1 << 24:
        raise GGUFError("String too long")
    return f.read(n).decode("utf-8", errors="replace")


def _read_value(f: BinaryIO, t: int, keep_arrays: bool) -> Any:
    if t in _SCALAR:
        return _read(f, _SCALAR[t])
    if t == _STRING:
        return _read_str(f)
    if t == _ARRAY:
        et = _read(f, "<I")
        n = _read(f, "<Q")
        if not keep_arrays or n > 4096:
            # Skip big arrays such as the tokenizer vocabulary.
            if et in _SCALAR:
                f.seek(struct.calcsize(_SCALAR[et]) * n, 1)
            elif et == _STRING:
                for _ in range(n):
                    f.seek(_read(f, "<Q"), 1)
            else:
                for _ in range(n):
                    _read_value(f, et, False)
            return None
        return [_read_value(f, et, False) for _ in range(n)]
    raise GGUFError(f"Unknown value type {t}")


def read_metadata(path: str | Path) -> dict[str, Any]:
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            raise GGUFError("Not a GGUF file")
        version = _read(f, "<I")
        if version == 1:
            _read(f, "<I")
            kv_count = _read(f, "<I")
        else:
            _read(f, "<Q")
            kv_count = _read(f, "<Q")
        meta: dict[str, Any] = {"gguf.version": version}
        for _ in range(kv_count):
            key = _read_str(f)
            t = _read(f, "<I")
            if t == _ARRAY:  # remember how long every array is (the vocabulary size, for one), even skipped ones
                at = f.tell()
                _read(f, "<I")
                meta["__len__." + key] = _read(f, "<Q")
                f.seek(at)
            meta[key] = _read_value(f, t, keep_arrays=True)
        return meta


def tensor_sizes(path: str | Path) -> dict[str, int]:
    """Bytes of each tensor in a .gguf file, from its header (the weights themselves are not read)."""
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            raise GGUFError("Not a GGUF file")
        version = _read(f, "<I")
        if version < 2:
            raise GGUFError("Old GGUF version")
        n_tensors = _read(f, "<Q")
        kv_count = _read(f, "<Q")
        align = 32
        for _ in range(kv_count):
            key = _read_str(f)
            val = _read_value(f, _read(f, "<I"), keep_arrays=False)
            if key == "general.alignment" and isinstance(val, int) and val > 0:
                align = val
        if n_tensors > 1 << 20:
            raise GGUFError("Too many tensors")
        infos = []
        for _ in range(n_tensors):
            name = _read_str(f)
            n_dims = _read(f, "<I")
            f.seek(8 * n_dims, 1)
            _read(f, "<I")  # type
            infos.append((_read(f, "<Q"), name))
        data_start = -(-f.tell() // align) * align
        f.seek(0, 2)
        end = f.tell()
    infos.sort()
    out: dict[str, int] = {}
    for i, (off, name) in enumerate(infos):
        nxt = infos[i + 1][0] if i + 1 < len(infos) else end - data_start
        out[name] = max(nxt - off, 0)
    return out


def tensor_shapes(path: str | Path) -> tuple[dict[str, Any], dict[str, list[int]]]:
    """v0.88: (metadata, {tensor name: shape}) of a .gguf file, from its header. Image models in GGUF keep their
    tensor names, so Burrow can tell what kind of picture model one is the same way it does for .safetensors.
    Shapes are given outermost first, like .safetensors (GGUF stores them the other way round)."""
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            raise GGUFError("Not a GGUF file")
        version = _read(f, "<I")
        if version < 2:
            raise GGUFError("Old GGUF version")
        n_tensors = _read(f, "<Q")
        kv_count = _read(f, "<Q")
        meta: dict[str, Any] = {}
        for _ in range(kv_count):
            key = _read_str(f)
            meta[key] = _read_value(f, _read(f, "<I"), keep_arrays=False)
        if n_tensors > 1 << 20:
            raise GGUFError("Too many tensors")
        shapes: dict[str, list[int]] = {}
        for _ in range(n_tensors):
            name = _read_str(f)
            n_dims = _read(f, "<I")
            if n_dims > 8:
                raise GGUFError("Broken tensor list")
            dims = [_read(f, "<Q") for _ in range(n_dims)]
            _read(f, "<I")  # type
            _read(f, "<Q")  # offset
            shapes[name] = dims[::-1]
    return meta, shapes


def header_from_bytes(data: bytes, file_size: int) -> tuple[dict[str, Any], dict[str, int]]:
    """v0.81.2: the metadata and tensor sizes of a file on Hugging Face, from only its first few MB (an HTTP range
    request), so Burrow can see what really goes on the graphics card before you download it. Raises GGUFError
    ("Unexpected end of file") when the header is longer than data: ask for more and try again."""
    f = io.BytesIO(data)
    if f.read(4) != b"GGUF":
        raise GGUFError("Not a GGUF file")
    version = _read(f, "<I")
    if version < 2:
        raise GGUFError("Old GGUF version")
    n_tensors = _read(f, "<Q")
    kv_count = _read(f, "<Q")
    meta: dict[str, Any] = {"gguf.version": version}
    for _ in range(kv_count):
        key = _read_str(f)
        t = _read(f, "<I")
        if t == _ARRAY:
            at = f.tell()
            _read(f, "<I")
            meta["__len__." + key] = _read(f, "<Q")
            f.seek(at)
        meta[key] = _read_value(f, t, keep_arrays=True)
        if f.tell() > len(data):  # seek() past the end doesn't fail by itself
            raise GGUFError("Unexpected end of file")
    if n_tensors > 1 << 20:
        raise GGUFError("Too many tensors")
    align = meta.get("general.alignment") if isinstance(meta.get("general.alignment"), int) else 32
    infos = []
    for _ in range(n_tensors):
        name = _read_str(f)
        n_dims = _read(f, "<I")
        f.seek(8 * n_dims, 1)
        _read(f, "<I")
        infos.append((_read(f, "<Q"), name))
    if f.tell() > len(data):
        raise GGUFError("Unexpected end of file")
    data_start = -(-f.tell() // max(align, 1)) * max(align, 1)
    infos.sort()
    sizes: dict[str, int] = {}
    for i, (off, name) in enumerate(infos):
        nxt = infos[i + 1][0] if i + 1 < len(infos) else file_size - data_start
        sizes[name] = max(nxt - off, 0)
    return meta, sizes


# Tensors llama.cpp can leave on the disk and read a few rows at a time (Qwen4's 14-22 GB "n-gram embedding" table).
# They never go on the graphics card, so the fit check must not count them.
LAZY_TENSORS = ("per_layer_token_embd",)


def lazy_bytes(paths: list[Path]) -> int:
    total = 0
    for p in paths:
        try:
            total += sum(n for name, n in tensor_sizes(p).items() if name.startswith(LAZY_TENSORS))
        except (OSError, GGUFError, struct.error):
            continue
    return total


def _num(v: Any) -> float | None:
    if isinstance(v, list):
        vals = [x for x in v if isinstance(x, (int, float))]
        return max(vals) if vals else None
    return v if isinstance(v, (int, float)) else None


def _attn_layer_heads(meta: dict[str, Any], arch: str, layers: float, n_kv: float) -> float:
    """Sum of KV heads over the layers that really keep a KV cache.

    Hybrid models (Qwen3.5+/Qwen3-Next, Granite/Nemotron hybrids, Jamba, LFM2...) only use full attention on some
    layers; the rest are linear/state-space layers with a tiny fixed-size state and no growing KV cache. Counting every
    layer made a 27B hybrid look 3-4x hungrier than it is, so Burrow refused to load models that fit fine.
    """
    per_layer = meta.get(f"{arch}.attention.head_count_kv")
    if isinstance(per_layer, list) and per_layer:  # per-layer list: 0 for layers without attention
        return float(sum(x for x in per_layer if isinstance(x, (int, float)) and x > 0))
    # v0.83.6: sliding-window models (Gemma 2/3/4...): most layers keep only the last ~1000 words, so for a long chat only
    # the full-attention layers grow. llama.cpp keeps the short window by default.
    if _num(meta.get(f"{arch}.attention.sliding_window")):
        pattern = meta.get(f"{arch}.attention.sliding_window_pattern")
        if isinstance(pattern, list) and pattern and all(isinstance(x, bool) for x in pattern):
            full = sum(1 for x in pattern if not x)
            return float(max(full, 1)) * n_kv
        every = {"gemma2": 2, "gemma3": 6, "gemma3n": 5}.get(arch, 6 if arch.startswith("gemma") else 0)
        if every:
            return math.ceil(layers / every) * n_kv
    interval = _num(meta.get(f"{arch}.full_attention_interval"))
    if not interval and any(k.startswith(f"{arch}.ssm.") for k in meta):
        interval = 4  # hybrid with no interval written: llama.cpp's default for these models is every 4th layer
    if interval and interval > 1:
        return math.ceil(layers / interval) * n_kv
    return layers * n_kv


def summarize(meta: dict[str, Any]) -> dict[str, Any]:
    """Pull out what Burrow needs: architecture, size of the KV cache per token, max context."""
    arch = meta.get("general.architecture", "")
    g = lambda k: meta.get(f"{arch}.{k}")  # noqa: E731
    layers = _num(g("block_count")) or 0
    n_head = _num(g("attention.head_count")) or 0
    n_kv = _num(g("attention.head_count_kv")) or n_head
    emb = _num(g("embedding_length")) or 0
    k_len = _num(g("attention.key_length")) or (emb / n_head if n_head else 0)
    v_len = _num(g("attention.value_length")) or k_len
    kv_bytes_per_token = int(_attn_layer_heads(meta, arch, layers, n_kv) * (k_len + v_len) * 2) if layers and n_kv else 0
    return {
        "architecture": arch,
        "name": meta.get("general.name", ""),
        "context_length": int(_num(g("context_length")) or 0),
        "layers": int(layers),
        "kv_bytes_per_token": kv_bytes_per_token,
        # v0.74.1: hybrid models (only some layers keep a growing memory) can't reuse half of what they read: any
        # change earlier in the chat makes the engine read all of it again (see reuse.py).
        "hybrid": bool(layers and n_kv and _attn_layer_heads(meta, arch, layers, n_kv) < layers * n_kv),
        "has_chat_template": "tokenizer.chat_template" in meta,
        "basename": meta.get("general.basename", "") or "",
        "finetune": meta.get("general.finetune", "") or "",
        # Sampling settings the model's makers wrote into the file (general.sampling.*), if any.
        "sampling": {k[len(SAMPLING_PREFIX):]: v for k, v in meta.items()
                     if k.startswith(SAMPLING_PREFIX) and isinstance(v, (int, float)) and not isinstance(v, bool)},
        # Built-in "predict the next few words" layers (MTP / NextN): llama.cpp can use them to write faster.
        "mtp_layers": int(_num(g("nextn_predict_layers")) or 0),
        # Mixture-of-experts models (only a few "experts" work per word): their experts can sit in normal RAM.
        "experts": int(_num(g("expert_count")) or 0),
        "tokenizer": meta.get("tokenizer.ggml.model", "") or "",
        "tokenizer_pre": meta.get("tokenizer.ggml.pre", "") or "",
        "vocab_size": int(meta.get("__len__.tokenizer.ggml.tokens") or 0),
    }
