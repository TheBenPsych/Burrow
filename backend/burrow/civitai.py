"""Civitai: the biggest home of SDXL / Pony / Illustrious / Flux checkpoints and LoRAs."""

from __future__ import annotations

from typing import Any

import httpx

from . import config, db, families

transport: httpx.AsyncBaseTransport | None = None  # tests swap in a fake Civitai

SORTS = {"popular": "Most Downloaded", "rated": "Highest Rated", "liked": "Most Liked", "new": "Newest"}
TYPES = {"checkpoint": "Checkpoint", "lora": "LORA"}



class CivitaiError(RuntimeError):
    pass


def family_for(base_model: str) -> str:
    """Civitai's "base model" name -> Burrow's recipe (listed in recipes.json)."""
    return families.family_for_base_model(base_model)


def headers(auth: bool = True) -> dict[str, str]:
    h = {"User-Agent": f"{config.APP_NAME}/{config.VERSION}"}
    key = (db.get_setting("civitai_token", "") or "").strip()
    if key and auth:
        h["Authorization"] = f"Bearer {key}"
    return h


def client(auth: bool = True, **kw: Any) -> httpx.AsyncClient:
    home = httpx.URL(config.CIVITAI_ENDPOINT).host

    async def keep_key_at_home(req: httpx.Request) -> None:
        # Your API key is only ever sent to Civitai itself, never to the file storage it redirects to.
        if req.url.host != home:
            req.headers.pop("Authorization", None)

    return httpx.AsyncClient(base_url=config.CIVITAI_ENDPOINT, headers=headers(auth), follow_redirects=True,
                             timeout=kw.pop("timeout", 20), transport=transport,
                             event_hooks={"request": [keep_key_at_home]}, **kw)


async def _get(path: str, params: dict[str, Any] | None = None, anonymous: bool = False) -> Any:
    """anonymous=True asks without your key first (used by update checks, so Civitai can't list the models you have
    under your account); only if Civitai insists is the key added."""
    try:
        async with client(auth=not anonymous) as c:
            r = await c.get(path, params=params)
        if anonymous and r.status_code in (401, 403, 404) and "Authorization" in headers():
            async with client() as c:
                r = await c.get(path, params=params)
    except httpx.HTTPError as e:
        raise CivitaiError(f"Couldn't reach Civitai ({e.__class__.__name__}). Check your internet connection.") from e
    if r.status_code == 401:
        raise CivitaiError("Civitai wants an API key for this. Add yours in Settings.")
    if r.status_code == 404:
        raise CivitaiError("Not found on Civitai.")
    if r.status_code >= 400:
        raise CivitaiError(f"Civitai error {r.status_code}: {r.text[:200]}")
    return r.json()


def _preview(images: list[dict[str, Any]]) -> dict[str, Any] | None:
    for im in images or []:
        if im.get("type", "image") != "image" or not im.get("url"):
            continue
        level = im.get("nsfwLevel")
        nsfw = im.get("nsfw")
        adult = (isinstance(level, int) and level >= 4) or (nsfw not in (None, False, "None", "Soft"))
        return {"url": im["url"], "adult": bool(adult)}
    return None


# Civitai's sampler names (as A1111/Forge write them) → ComfyUI sampler + scheduler.
_SAMPLERS = {"euler a": ("euler_ancestral", "normal"), "euler": ("euler", "normal"), "lcm": ("lcm", "normal"),
             "dpm++ 2m": ("dpmpp_2m", "normal"), "dpm++ 2m karras": ("dpmpp_2m", "karras"),
             "dpm++ 2m sde": ("dpmpp_2m_sde", "normal"), "dpm++ 2m sde karras": ("dpmpp_2m_sde", "karras"),
             "dpm++ sde": ("dpmpp_sde", "normal"), "dpm++ sde karras": ("dpmpp_sde", "karras"),
             "dpm++ 3m sde": ("dpmpp_3m_sde", "normal"), "dpm++ 3m sde karras": ("dpmpp_3m_sde", "karras"),
             "dpm++ 3m sde exponential": ("dpmpp_3m_sde", "exponential"), "heun": ("heun", "normal"),
             "ddim": ("ddim", "ddim_uniform"), "unipc": ("uni_pc", "normal")}


def maker_settings(images: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The settings the model's maker used for the example pictures (v0.39.1): the middle steps and guidance, and the
    sampler most of them used. Needs at least two examples that say, so one odd picture can't decide."""
    steps, cfgs, samplers = [], [], []
    for im in images or []:
        m = im.get("meta") if isinstance(im, dict) else None
        if not isinstance(m, dict):
            continue
        try:
            if m.get("steps") is not None:
                steps.append(int(float(m["steps"])))
            if m.get("cfgScale") is not None:
                cfgs.append(float(m["cfgScale"]))
        except (TypeError, ValueError):
            continue
        name = str(m.get("sampler") or "").strip().lower()
        sched = str(m.get("Schedule type") or m.get("scheduler") or "").strip().lower()
        if sched in ("karras", "exponential") and not name.endswith(sched):
            name = f"{name} {sched}"
        if name in _SAMPLERS:
            samplers.append(_SAMPLERS[name])
    if len(steps) < 2 or len(cfgs) < 2:
        return None
    out: dict[str, Any] = {"steps": sorted(steps)[len(steps) // 2], "cfg": sorted(cfgs)[len(cfgs) // 2]}
    if len(samplers) >= 2:
        top = max(set(samplers), key=samplers.count)
        if samplers.count(top) * 2 > len(samplers):  # most of them agree
            out["sampler"], out["scheduler"] = top
    return out


def _version(v: dict[str, Any], model_type: str) -> dict[str, Any]:
    files = []
    for f in v.get("files") or []:
        meta = f.get("metadata") or {}
        if f.get("type") not in ("Model", "Pruned Model"):
            continue
        if (meta.get("format") or "SafeTensor") != "SafeTensor" or not str(f.get("name", "")).endswith(".safetensors"):
            continue
        size_kb = f.get("sizeKB") or f.get("sizeKb") or 0
        files.append({
            "id": f.get("id"), "name": f["name"], "size_bytes": int(float(size_kb) * 1024),
            "primary": bool(f.get("primary")), "fp": meta.get("fp") or "", "size": meta.get("size") or "",
            "download_url": f.get("downloadUrl") or v.get("downloadUrl") or "",
            "sha256": ((f.get("hashes") or {}).get("SHA256") or "").lower(),
        })
    files.sort(key=lambda f: (not f["primary"], f["size_bytes"]))
    base = v.get("baseModel") or ""
    return {
        "id": v.get("id"), "name": v.get("name") or "", "base_model": base, "family": family_for(base),
        "trained_words": [w for w in (v.get("trainedWords") or []) if isinstance(w, str)][:20],
        "published": v.get("publishedAt") or v.get("createdAt"), "files": files,
        "preview": _preview(v.get("images") or []), "type": model_type,
        "maker_settings": maker_settings(v.get("images") or []),
    }


def _model(m: dict[str, Any]) -> dict[str, Any]:
    mtype = m.get("type") or ""
    versions = [_version(v, mtype) for v in m.get("modelVersions") or []]
    versions = [v for v in versions if v["files"]]
    first = versions[0] if versions else None
    stats = m.get("stats") or {}
    return {
        "id": m.get("id"), "name": m.get("name") or "", "type": "lora" if mtype in ("LORA", "LoCon", "DoRA") else "checkpoint",
        "nsfw": bool(m.get("nsfw")), "creator": (m.get("creator") or {}).get("username") or "",
        "downloads": stats.get("downloadCount", 0), "likes": stats.get("thumbsUpCount", 0),
        "base_model": first["base_model"] if first else "", "family": first["family"] if first else "",
        "preview": next((v["preview"] for v in versions if v["preview"]), None),
        "tags": (m.get("tags") or [])[:8], "versions": versions,
    }


async def search(query: str = "", kind: str = "checkpoint", sort: str = "popular", base: str = "",
                 cursor: str = "", limit: int = 24) -> dict[str, Any]:
    params: dict[str, Any] = {
        "limit": limit, "types": TYPES.get(kind, "Checkpoint"), "sort": SORTS.get(sort, "Most Downloaded"),
        "nsfw": "true" if db.get_setting("civitai_nsfw", True) else "false", "primaryFileOnly": "true",
    }
    if kind == "lora":
        params["types"] = ["LORA", "LoCon", "DoRA"]
    if query.strip():
        params["query"] = query.strip()
    if base:
        params["baseModels"] = base
    if cursor:
        params["cursor"] = cursor
    data = await _get("/api/v1/models", params)
    items = [_model(m) for m in data.get("items") or []]
    items = [m for m in items if m["versions"]]
    return {"items": items, "next": (data.get("metadata") or {}).get("nextCursor") or ""}


async def model(model_id: int, anonymous: bool = False) -> dict[str, Any]:
    return _model(await _get(f"/api/v1/models/{int(model_id)}", anonymous=anonymous))
