"""Hugging Face Hub: search GGUF chat models and list their downloadable files."""

from __future__ import annotations

import asyncio
import re
from typing import Any
from urllib.parse import quote

import httpx

from . import config, db, fit, gguf, gpu

SPLIT_RE = re.compile(r"^(?P<base>.+)-(?P<part>\d{5})-of-(?P<total>\d{5})\.gguf$", re.I)
QUANT_RE = re.compile(
    r"(UD-)?(IQ\d_[A-Z0-9]+|Q\d_K(?:_[A-Z]+)?|Q\d_\d|Q\d_K|TQ\d_\d|BF16|F16|F32|MXFP4(?:_MOE)?)", re.I
)
# Files in GGUF repos that aren't the chat model itself.
HELPER_HINTS = ("mmproj", "imatrix", "projector", "-draft", "_draft", "mtp-", "-mtp")
MIN_MODEL_BYTES = 300 * 1024 * 1024
SORTS = {"trending": "trendingScore", "downloads": "downloads", "likes": "likes", "new": "lastModified"}

# A hook for tests to swap in a fake Hub.
transport: httpx.AsyncBaseTransport | None = None


class HubError(RuntimeError):
    pass


def headers(auth: bool = True) -> dict[str, str]:
    h = {"User-Agent": f"{config.APP_NAME}/{config.VERSION}"}
    token = (db.get_setting("hf_token", "") or "").strip()
    if token and auth:
        h["Authorization"] = f"Bearer {token}"
    return h


def client(auth: bool = True, **kw: Any) -> httpx.AsyncClient:
    """auth=False leaves your token out: Hugging Face then can't tie the request to your account."""
    return httpx.AsyncClient(
        base_url=config.HF_ENDPOINT, headers=headers(auth), follow_redirects=True,
        timeout=kw.pop("timeout", 20), transport=transport, **kw,
    )


async def _get_json(path: str, params: dict[str, Any] | None = None) -> Any:
    """Searches and model pages go out WITHOUT your token, so your searches aren't linked to your account. Only when
    Hugging Face says it needs a login (a private or gated model) is the same request sent again with the token."""
    try:
        async with client(auth=False) as c:
            r = await c.get(path, params=params)
        if r.status_code in (401, 403, 404) and "Authorization" in headers():
            async with client() as c:
                r = await c.get(path, params=params)
    except httpx.HTTPError as e:
        raise HubError(f"Couldn't reach Hugging Face ({e.__class__.__name__}). Check your internet connection.") from e
    if r.status_code == 401:
        raise HubError("Hugging Face says this needs a login. Add your Hugging Face token in Settings.")
    if r.status_code == 403:
        raise HubError("This model is gated: accept its terms on huggingface.co, then add your token in Settings.")
    if r.status_code == 404:
        raise HubError("Not found on Hugging Face.")
    if r.status_code >= 400:
        raise HubError(f"Hugging Face error {r.status_code}: {r.text[:200]}")
    return r.json()


async def search(query: str = "", sort: str = "trending", limit: int = 40) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"filter": "gguf", "limit": limit, "sort": SORTS.get(sort, "trendingScore"),
                              "direction": -1}
    if query.strip():
        params["search"] = query.strip()
    try:
        items = await _get_json("/api/models", params)
    except HubError:
        if params["sort"] == "trendingScore":  # older Hub mirrors don't know this sort
            params["sort"] = "downloads"
            items = await _get_json("/api/models", params)
        else:
            raise
    out = []
    for m in items:
        repo = m.get("id") or m.get("modelId")
        if not repo:
            continue
        tags = m.get("tags") or []
        out.append({
            "repo": repo,
            "author": repo.split("/")[0],
            "name": repo.split("/")[-1],
            "downloads": m.get("downloads", 0),
            "likes": m.get("likes", 0),
            "updated": m.get("lastModified") or m.get("createdAt"),
            "gated": bool(m.get("gated")),
            "tags": [t for t in tags if not t.startswith(("region:", "base_model:", "license:", "dataset:"))][:12],
        })
    return out


def quant_label(filename: str) -> str:
    m = QUANT_RE.search(filename.rsplit("/", 1)[-1])
    return (m.group(0) if m else "GGUF").upper()


def group_gguf_files(tree: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Turn a repo file list into downloadable choices; split files (-00001-of-00003) become one choice."""
    groups: dict[str, dict[str, Any]] = {}
    for item in tree:
        if item.get("type") != "file":
            continue
        path = item.get("path", "")
        low = path.lower()
        if not low.endswith(".gguf") or any(h in low for h in HELPER_HINTS):
            continue
        if low.startswith("engram/") or "/engram/" in low:
            continue  # spare n-gram tables in other sizes (Qwen4), not models
        size = (item.get("lfs") or {}).get("size") or item.get("size") or 0
        oid = (item.get("lfs") or {}).get("oid") or item.get("oid") or ""
        m = SPLIT_RE.match(path)
        key = m.group("base") if m else path[:-5]
        g = groups.setdefault(key, {"key": key, "files": [], "size_bytes": 0, "oids": {}, "_sizes": {}})
        g["_sizes"][path] = size
        g["files"].append(path)
        g["size_bytes"] += size
        g["oids"][path] = oid
    out = []
    for g in groups.values():
        g["files"].sort()
        g["quant"] = quant_label(g["key"])
        g["parts"] = len(g["files"])
        sizes = g.pop("_sizes")
        g["part_sizes"] = sizes
        # v0.48.0: the part that stays on the disk (Qwen4's n-gram table) never goes on the graphics card
        g["lazy_bytes"] = fit.lazy_guess(g["key"], g["quant"], [sizes[f] for f in g["files"]])
        if g["quant"] == "GGUF" and g["size_bytes"] < MIN_MODEL_BYTES:
            continue  # a tiny helper file (projector, draft model, etc.), not a chat model
        out.append(g)
    out.sort(key=lambda g: g["size_bytes"])
    return out


def vision_choice(tree: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The repo's picture reader (mmproj file) to offer with the model, if it has one: the full-precision one
    (F16 / BF16) when there's a choice, it reads pictures best and is small either way."""
    found = []
    for item in tree:
        path = item.get("path", "")
        if item.get("type") != "file" or not path.lower().endswith(".gguf") or "mmproj" not in path.lower():
            continue
        size = (item.get("lfs") or {}).get("size") or item.get("size") or 0
        found.append({"path": path, "size_bytes": size, "oid": (item.get("lfs") or {}).get("oid") or ""})
    if not found:
        return None
    found.sort(key=lambda f: (not re.search(r"(?<![a-z])b?f16", f["path"], re.I), f["size_bytes"]))
    return found[0]


def grp_is_tiny(g: dict[str, Any]) -> bool:
    """Quants below ~3 bits get noticeably dumber; don't recommend them just to save room."""
    return bool(re.match(r"(UD-)?(IQ[12]|Q2|IQ3_XXS|TQ)", g["quant"], re.I))


async def repo_tree(repo: str) -> list[dict[str, Any]]:
    return await _get_json(f"/api/models/{quote(repo, safe='/')}/tree/main", {"recursive": "true"})


# v0.81.2: what Burrow learned from the first few MB of a file on Hugging Face, by file id (it never changes).
_HEADER_CACHE: dict[str, dict[str, Any]] = {}
HEADER_TRIES = (12 * 1024 * 1024, 48 * 1024 * 1024)  # most headers are 3-10 MB (the word list); a few are bigger
MAX_HEADER_PROBES = 6
MOE_NAME_RE = re.compile(r"(?<![a-z0-9])a\d+(?:\.\d+)?b(?![a-z0-9])", re.I)  # "-A3B": a mixture-of-experts model


async def _remote_header(repo: str, path: str, size: int, oid: str) -> dict[str, Any] | None:
    """Metadata summary + the bytes that stay on the disk, read from the start of a file on Hugging Face."""
    key = oid or f"{repo}/{path}:{size}"
    if key in _HEADER_CACHE:
        return _HEADER_CACHE[key]
    url = f"/{quote(repo, safe='/')}/resolve/main/{quote(path, safe='/')}"
    for want in HEADER_TRIES:
        want = min(want, size) if size else want
        try:
            async with client(auth=False, timeout=30) as c:
                r = await c.get(url, headers={"Range": f"bytes=0-{want - 1}", "Accept-Encoding": "identity"})
            if r.status_code in (401, 403) and "Authorization" in headers():
                async with client(timeout=30) as c:
                    r = await c.get(url, headers={"Range": f"bytes=0-{want - 1}", "Accept-Encoding": "identity"})
            if r.status_code not in (200, 206):
                return None
            meta, sizes = gguf.header_from_bytes(r.content[:want], size)
        except gguf.GGUFError as e:
            if "Unexpected end" in str(e) and want < size:
                continue
            return None
        except (httpx.HTTPError, ValueError, OverflowError, MemoryError):
            return None
        info = gguf.summarize(meta)
        info["lazy_bytes"] = sum(n for name, n in sizes.items() if name.startswith(gguf.LAZY_TENSORS))
        _HEADER_CACHE[key] = info
        return info
    return None


async def _group_header(repo: str, grp: dict[str, Any]) -> dict[str, Any] | None:
    """Read every part's header (a split model's parts each list their own tensors) and add them up."""
    sizes = grp.get("part_sizes") or {}
    got = await asyncio.gather(*(_remote_header(repo, f, sizes.get(f, 0), grp["oids"].get(f, "")) for f in grp["files"]))
    if not got or got[0] is None or any(g is None for g in got):
        return None
    info = dict(got[0])
    info["lazy_bytes"] = sum(int(g.get("lazy_bytes") or 0) for g in got)  # type: ignore[union-attr]
    return info


def _worth_probing(repo: str, grp: dict[str, Any], budget_mb: int) -> bool:
    """Read the real header only where the guess can be badly wrong: Qwen4's disk table, and expert models that look
    too big (their experts can sit in normal RAM). Ordinary models are guessed well from their size."""
    name = f"{repo.rsplit('/', 1)[-1]} {grp['key'].rsplit('/', 1)[-1]}"
    if not (fit.LAZY_MODEL_RE.search(name) or MOE_NAME_RE.search(name)):
        return False
    size_mb = grp["size_bytes"] / fit.MB
    return budget_mb <= 0 or budget_mb * 0.5 <= size_mb <= budget_mb * 3


def _rate(grp: dict[str, Any], ctx: int, budget: int, info: dict[str, Any] | None) -> None:
    """Fill in need_mb / fit / fit_text, the same way the My chat models list does after a download."""
    lazy = int(info["lazy_bytes"]) if info is not None else grp.get("lazy_bytes", 0)
    weights = max(grp["size_bytes"] - lazy, 0)
    kv = (info or {}).get("kv_bytes_per_token") or None
    need = fit.estimate_mb(weights, ctx, kv)
    level = fit.classify(need, budget)
    text = fit.describe(level)
    if level == "too_big" and fit.auto_fit(weights, ctx, kv, budget):
        level, text = "tight", "Fits: Burrow will shrink its memory a little when it loads"
    elif level == "too_big" and info is not None:
        from . import llm, warm  # here, not at the top: llm imports this module's neighbours
        spill = llm.moe_spill(info, weights, ctx, kv, budget, warm.ram().get("available_mb", 0))
        if spill:
            level, text = "tight", "Fits: some of its experts will sit in normal RAM (a little slower)"
            need = spill["need_mb"]
    grp["need_mb"] = need
    grp["fit"] = level
    grp["fit_text"] = text
    if info is not None:
        grp["lazy_bytes"] = lazy
        grp["measured"] = True  # sizes read from the file itself, not guessed


async def repo_files(repo: str, ctx: int = 8192) -> dict[str, Any]:
    info = await _get_json(f"/api/models/{quote(repo, safe='/')}")
    tree = await repo_tree(repo)
    groups = group_gguf_files(tree)
    g = gpu.status()
    budget = fit.total_budget_mb(g)
    probe = [grp for grp in groups if _worth_probing(repo, grp, budget)][:MAX_HEADER_PROBES]
    headers_got = await asyncio.gather(*(_group_header(repo, grp) for grp in probe)) if probe else []
    found = {id(grp): h for grp, h in zip(probe, headers_got)}
    best = best_shared = None
    for grp in groups:  # sorted small -> large
        _rate(grp, ctx, budget, found.get(id(grp)))
        need = grp["need_mb"]
        grp["room_for_images"] = budget > 0 and grp["fit"] == "fits" and need <= budget - fit.IMAGE_RESERVE_MB
        real_quant = grp["quant"] != "GGUF"
        if grp["fit"] == "fits" and real_quant:
            best = grp
        if grp["room_for_images"] and real_quant:
            best_shared = grp
    if best is None:  # nothing fits outright: the biggest one that still runs (experts in RAM, smaller memory)
        best = next((grp for grp in reversed(groups) if grp["fit"] == "tight" and grp["quant"] != "GGUF"
                     and not grp_is_tiny(grp)), None)
    # Prefer a size that leaves room for images (Burrow's story mode), unless it's a very low quality squeeze.
    pick = best_shared if best_shared is not None and not grp_is_tiny(best_shared) else best
    if pick is not None:
        pick["recommended"] = True
    for grp in groups:
        grp.pop("part_sizes", None)
    tags = info.get("tags") or []
    return {
        "repo": repo,
        "vision": vision_choice(tree),
        "gated": bool(info.get("gated")),
        "license": next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), ""),
        "tags": [t for t in tags if ":" not in t][:16],
        "downloads": info.get("downloads", 0),
        "likes": info.get("likes", 0),
        "budget_mb": budget,
        "ctx": ctx,
        "files": groups,
    }


# ---------------- image models (Stage 2) ----------------

DIFFUSERS_DIRS = ("unet/", "text_encoder/", "text_encoder_2/", "text_encoder_3/", "vae/", "transformer/",
                  "tokenizer/", "tokenizer_2/", "scheduler/", "image_encoder/", "safety_checker/", "feature_extractor/")


def guess_family(tags: list[str], name: str = "") -> str:
    t = " ".join(tags + [name]).lower()
    if "z-image" in t or "z_image" in t or "zimage" in t:
        return "zimage"
    if "chroma" in t:
        return "chroma"
    if "flux" in t:
        return "flux"
    if "xl" in t or "illustrious" in t or "pony" in t or "noob" in t:
        return "sdxl"
    if "stable-diffusion" in t or "sd-1-5" in t or "sd1.5" in t or "sd15" in t:
        return "sd15"
    return ""


def guess_kind(path: str, tags: list[str]) -> str:
    low = path.lower()
    if "lora" in low or ("lora" in tags and "/" not in low):
        return "lora"
    if "/vae/" in f"/{low}" or low.split("/")[-1] in ("ae.safetensors",) or "vae" in low.split("/")[-1]:
        return "vae"
    if "text_encoder" in low or low.split("/")[-1].startswith(("clip_", "t5", "qwen", "umt5")):
        return "text_encoder"
    if "diffusion_model" in low or "unet" in low.split("/")[-1]:
        return "diffusion_model"
    return "checkpoint"


async def search_images(query: str = "", kind: str = "checkpoint", sort: str = "trending",
                        limit: int = 40) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"pipeline_tag": "text-to-image", "limit": limit,
                              "sort": SORTS.get(sort, "trendingScore"), "direction": -1}
    if kind == "lora":
        params["filter"] = "lora"
    if query.strip():
        params["search"] = query.strip()
    try:
        items = await _get_json("/api/models", params)
    except HubError:
        if params["sort"] != "trendingScore":
            raise
        params["sort"] = "downloads"
        items = await _get_json("/api/models", params)
    out = []
    for m in items:
        repo = m.get("id") or m.get("modelId")
        if not repo:
            continue
        tags = m.get("tags") or []
        out.append({
            "repo": repo, "author": repo.split("/")[0], "name": repo.split("/")[-1],
            "downloads": m.get("downloads", 0), "likes": m.get("likes", 0),
            "updated": m.get("lastModified") or m.get("createdAt"), "gated": bool(m.get("gated")),
            "family": guess_family(tags, repo),
            "tags": [t for t in tags if not t.startswith(("region:", "license:", "dataset:", "base_model:"))][:10],
        })
    return out


async def image_repo_files(repo: str) -> dict[str, Any]:
    info = await _get_json(f"/api/models/{quote(repo, safe='/')}")
    tree = await repo_tree(repo)
    tags = info.get("tags") or []
    family = guess_family(tags, repo)
    files = []
    for item in tree:
        path = item.get("path", "")
        if item.get("type") != "file" or not path.endswith(".safetensors"):
            continue
        if path.startswith(DIFFUSERS_DIRS) or "/diffusion_pytorch_model" in path or "/model-0000" in path:
            continue
        size = (item.get("lfs") or {}).get("size") or item.get("size") or 0
        files.append({
            "path": path, "size_bytes": size, "oid": (item.get("lfs") or {}).get("oid") or item.get("oid") or "",
            "kind": guess_kind(path, tags), "family": guess_family(tags, path) or family,
        })
    files.sort(key=lambda f: (f["kind"] != "checkpoint", f["path"]))
    return {
        "repo": repo, "gated": bool(info.get("gated")), "family": family,
        "license": next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), ""),
        "diffusers_only": not files and any(i.get("path", "").startswith(DIFFUSERS_DIRS) for i in tree),
        "files": files,
    }
