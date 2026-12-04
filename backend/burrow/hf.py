"""Hugging Face Hub: search GGUF chat models and list their downloadable files."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx

from . import config, db, fit, gpu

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


async def repo_files(repo: str, ctx: int = 8192) -> dict[str, Any]:
    info = await _get_json(f"/api/models/{quote(repo, safe='/')}")
    tree = await repo_tree(repo)
    groups = group_gguf_files(tree)
    g = gpu.status()
    budget = fit.total_budget_mb(g)
    best = best_shared = None
    for grp in groups:  # sorted small -> large
        need = fit.estimate_mb(grp["size_bytes"] - grp.get("lazy_bytes", 0), ctx)
        grp["need_mb"] = need
        grp["fit"] = fit.classify(need, budget)
        grp["fit_text"] = fit.describe(grp["fit"])
        grp["room_for_images"] = budget > 0 and need <= budget - fit.IMAGE_RESERVE_MB
        real_quant = grp["quant"] != "GGUF"
        if grp["fit"] == "fits" and real_quant:
            best = grp
        if grp["room_for_images"] and real_quant:
            best_shared = grp
    # Prefer a size that leaves room for images (Burrow's story mode), unless it's a very low quality squeeze.
    pick = best_shared if best_shared is not None and not grp_is_tiny(best_shared) else best
    if pick is not None:
        pick["recommended"] = True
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
