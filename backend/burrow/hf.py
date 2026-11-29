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


def headers() -> dict[str, str]:
    h = {"User-Agent": f"{config.APP_NAME}/{config.VERSION}"}
    token = (db.get_setting("hf_token", "") or "").strip()
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def client(**kw: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=config.HF_ENDPOINT, headers=headers(), follow_redirects=True,
        timeout=kw.pop("timeout", 20), transport=transport, **kw,
    )


async def _get_json(path: str, params: dict[str, Any] | None = None) -> Any:
    try:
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
        size = (item.get("lfs") or {}).get("size") or item.get("size") or 0
        oid = (item.get("lfs") or {}).get("oid") or item.get("oid") or ""
        m = SPLIT_RE.match(path)
        key = m.group("base") if m else path[:-5]
        g = groups.setdefault(key, {"key": key, "files": [], "size_bytes": 0, "oids": {}})
        g["files"].append(path)
        g["size_bytes"] += size
        g["oids"][path] = oid
    out = []
    for g in groups.values():
        g["files"].sort()
        g["quant"] = quant_label(g["key"])
        g["parts"] = len(g["files"])
        if g["quant"] == "GGUF" and g["size_bytes"] < MIN_MODEL_BYTES:
            continue  # a tiny helper file (projector, draft model, etc.), not a chat model
        out.append(g)
    out.sort(key=lambda g: g["size_bytes"])
    return out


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
        need = fit.estimate_mb(grp["size_bytes"], ctx)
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
        "gated": bool(info.get("gated")),
        "license": next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), ""),
        "tags": [t for t in tags if ":" not in t][:16],
        "downloads": info.get("downloads", 0),
        "likes": info.get("likes", 0),
        "budget_mb": budget,
        "ctx": ctx,
        "files": groups,
    }
