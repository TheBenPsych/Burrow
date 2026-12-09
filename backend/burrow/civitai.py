"""Civitai: the biggest home of SDXL / Pony / Illustrious / Flux checkpoints and LoRAs."""

from __future__ import annotations

from typing import Any

import httpx

from . import config, db, families

transport: httpx.AsyncBaseTransport | None = None  # tests swap in a fake Civitai

SORTS = {"popular": "Most Downloaded", "rated": "Highest Rated", "liked": "Most Liked", "new": "Newest"}
TYPES = {"checkpoint": "Checkpoint", "lora": "LORA"}



class CivitaiError(RuntimeError):
    """str(e) is one plain sentence for the page; details holds Civitai's own words (shown folded away)."""

    def __init__(self, message: str, details: str = "") -> None:
        super().__init__(message)
        self.details = details


# v0.83.9: in Dec 2026 Civitai started answering 400 "browsingLevel: expected number" to Burrow's searches. Which way
# its check wants it (left out, or always given) is learned on the first refusal and kept until Burrow restarts.
level_mode = {"send": True}


def _level_refused(r: httpx.Response) -> bool:
    return r.status_code == 400 and "browsingLevel" in r.text


def _with_level(params: dict[str, Any] | None, send: bool) -> dict[str, Any] | None:
    """A search's settings with the browsing level added or left out. Only searches carry one (nsfw is set)."""
    if params is None or "nsfw" not in params:
        return params
    p = {k: v for k, v in params.items() if k != "browsingLevel"}
    if send:
        p["browsingLevel"] = 31 if adult_ok() else 1  # a bitmask: 1 = PG only, 31 = every level
    return p


def family_for(base_model: str) -> str:
    """Civitai's "base model" name -> Burrow's recipe (listed in recipes.json)."""
    return families.family_for_base_model(base_model)


def headers(auth: bool = True) -> dict[str, str]:
    h = {"User-Agent": f"{config.APP_NAME}/{config.VERSION}"}
    key = (db.get_setting("civitai_token", "") or "").strip()
    if key and auth:
        h["Authorization"] = f"Bearer {key}"
    return h


def homes() -> set[str]:
    """Civitai's own addresses (the main site and Civitai Red): the only places your API key is ever sent."""
    return {httpx.URL(config.CIVITAI_ENDPOINT).host, httpx.URL(config.CIVITAI_RED_ENDPOINT).host}


def client(auth: bool = True, base: str = "", **kw: Any) -> httpx.AsyncClient:
    home = homes()

    async def keep_key_at_home(req: httpx.Request) -> None:
        # Your API key is only ever sent to Civitai itself, never to the file storage it redirects to.
        if req.url.host not in home:
            req.headers.pop("Authorization", None)

    return httpx.AsyncClient(base_url=base or config.CIVITAI_ENDPOINT, headers=headers(auth), follow_redirects=True,
                             timeout=kw.pop("timeout", 20), transport=transport,
                             event_hooks={"request": [keep_key_at_home]}, **kw)


def adult_ok() -> bool:
    return bool(db.get_setting("civitai_nsfw", True))


def sites() -> list[str]:
    """Where to ask, in order. With adult results allowed: Civitai Red first (since April 2026 civitai.com's API leaves
    adult models out), then civitai.com if Red doesn't answer."""
    return [config.CIVITAI_RED_ENDPOINT, config.CIVITAI_ENDPOINT] if adult_ok() else [config.CIVITAI_ENDPOINT]


last_site = {"url": ""}  # which site answered last (the Models page says when it's Civitai Red)


def site_label(url: str) -> str:
    return "Civitai Red" if url and url == config.CIVITAI_RED_ENDPOINT else "Civitai"


def page_url(model_id: Any, adult: bool = False) -> str:
    """A model's web page: on Civitai Red for adult models (civitai.com hides them)."""
    base = config.CIVITAI_RED_ENDPOINT if adult and adult_ok() else config.CIVITAI_ENDPOINT
    return f"{base}/models/{model_id}"


async def _ask(base: str, path: str, params: dict[str, Any] | None, anonymous: bool) -> httpx.Response:
    async with client(auth=not anonymous, base=base) as c:
        r = await c.get(path, params=params)
    if anonymous and r.status_code in (401, 403, 404) and "Authorization" in headers():
        async with client(base=base) as c:
            r = await c.get(path, params=params)
    elif not anonymous and r.status_code in (401, 403) and "Authorization" in headers() \
            and base == config.CIVITAI_RED_ENDPOINT:
        # Civitai Red has refused some API keys that work on civitai.com: ask it again without the key
        async with client(auth=False, base=base) as c:
            r = await c.get(path, params=params)
    return r


async def _get(path: str, params: dict[str, Any] | None = None, anonymous: bool = False) -> Any:
    """anonymous=True asks without your key first (used by update checks, so Civitai can't list the models you have
    under your account); only if Civitai insists is the key added. Tries Civitai Red first when adult results are on."""
    order = sites()
    r: httpx.Response | None = None
    err: Exception | None = None
    for i, base in enumerate(order):
        last = i == len(order) - 1
        try:
            r = await _ask(base, path, _with_level(params, level_mode["send"]), anonymous)
            if _level_refused(r) and "nsfw" in (params or {}):
                # Civitai's check about the browsing level changed: try the other way once, and keep what works
                r2 = await _ask(base, path, _with_level(params, not level_mode["send"]), anonymous)
                if r2.status_code < 400:
                    level_mode["send"] = not level_mode["send"]
                r = r2
        except httpx.HTTPError as e:
            err, r = e, None
            if last:
                break
            continue
        if not last and (r.status_code >= 500 or r.status_code in (400, 401, 403, 429)):
            continue  # Red is down or refused: the main site still has everything that isn't adult
        last_site["url"] = base
        break
    if r is None:
        name = err.__class__.__name__ if err else "no answer"
        raise CivitaiError(f"Couldn't reach Civitai ({name}). Check your internet connection.") from err
    if r.status_code == 401:
        raise CivitaiError("Civitai wants an API key for this. Add yours in Settings.")
    if r.status_code == 404:
        raise CivitaiError("Not found on Civitai.")
    if r.status_code == 429:
        raise CivitaiError("Civitai says Burrow asked too often. Wait a minute and try again.",
                           f"Civitai answered {r.status_code}: {r.text[:1500]}")
    if r.status_code >= 500:
        raise CivitaiError("Civitai is having trouble right now. Try again in a few minutes.",
                           f"Civitai answered {r.status_code}: {r.text[:1500]}")
    if r.status_code >= 400:
        raise CivitaiError("Civitai turned down this search. Civitai may have changed how its search works: press "
                           "Copy for Claude and send it, so Burrow can be fixed.",
                           f"Civitai answered {r.status_code}: {r.text[:1500]}")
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
        "suggested_strength": lora_strength(v.get("images") or []) if model_type in ("LORA", "LoCon", "DoRA") else None,
    }


def lora_strength(images: list[dict[str, Any]]) -> float | None:
    """The LoRA strength its maker used in the example pictures (the middle one), so a new LoRA starts at a strength
    that's known to work. None when fewer than two examples say."""
    weights = []
    for im in images or []:
        m = im.get("meta") if isinstance(im, dict) else None
        if not isinstance(m, dict):
            continue
        for res in m.get("resources") or []:
            if isinstance(res, dict) and str(res.get("type", "")).lower() == "lora":
                try:
                    w = float(res.get("weight"))
                except (TypeError, ValueError):
                    continue
                if 0.1 <= w <= 2:
                    weights.append(w)
                break  # one per picture: the first LoRA listed is usually the one the page is about
    if len(weights) < 2:
        return None
    return round(sorted(weights)[len(weights) // 2], 2)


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


async def search(query: str = "", kind: str = "checkpoint", sort: str = "popular", base: str | list[str] = "",
                 cursor: str = "", limit: int = 24) -> dict[str, Any]:
    params: dict[str, Any] = {
        "limit": limit, "types": TYPES.get(kind, "Checkpoint"), "sort": SORTS.get(sort, "Most Downloaded"),
        "nsfw": "true" if db.get_setting("civitai_nsfw", True) else "false", "primaryFileOnly": "true",
    }
    if kind == "lora":
        params["types"] = ["LORA", "LoCon", "DoRA"]
    if query.strip():
        params["query"] = query.strip()
    if base:  # one base model, or several separated by commas (a model's whole family: "Illustrious,NoobAI")
        # v0.74.3: video passes a list (Wan's names): since v0.53.0 that crashed the video LoRA search
        parts = base if isinstance(base, (list, tuple)) else str(base).split(",")
        bases = [str(b).strip() for b in parts if str(b).strip()]
        params["baseModels"] = bases if len(bases) > 1 else bases[0]
    if cursor:
        params["cursor"] = cursor
    data = await _get("/api/v1/models", params)
    items = [_model(m) for m in data.get("items") or []]
    items = [m for m in items if m["versions"]]
    return {"items": items, "next": (data.get("metadata") or {}).get("nextCursor") or "",
            "site": site_label(last_site["url"])}


async def model(model_id: int, anonymous: bool = False) -> dict[str, Any]:
    return _model(await _get(f"/api/v1/models/{int(model_id)}", anonymous=anonymous))
