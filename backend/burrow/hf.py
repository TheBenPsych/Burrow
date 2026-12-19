"""Hugging Face Hub: search GGUF chat models and list their downloadable files."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any
from urllib.parse import quote

import httpx

from . import archs, config, db, fit, gguf, gpu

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


SEARCH_FIELDS = ["downloads", "likes", "lastModified", "createdAt", "gated", "tags", "gguf", "trendingScore", "siblings"]
NO_GGUF_TEXT = ("This repo has no GGUF model file to download, only files for other programs (for example vLLM), "
                "so there's nothing Burrow's chat engine can run.")


async def search(query: str = "", sort: str = "trending", limit: int = 40) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"filter": "gguf", "limit": limit, "sort": SORTS.get(sort, "trendingScore"),
                              "direction": -1}
    if query.strip():
        params["search"] = query.strip()
    # v0.83.6: also ask for each repo's GGUF summary, which names the kind of model, so kinds Burrow's chat engine
    # can't run are marked in the list (asking for any field means naming every field the list uses)
    params["expand[]"] = SEARCH_FIELDS
    try:
        items = await _get_json("/api/models", params)
    except HubError:
        params.pop("expand[]")  # an older Hub mirror that doesn't know "expand": the list without the kinds
        if params["sort"] == "trendingScore":  # older Hub mirrors don't know this sort
            params["sort"] = "downloads"
        items = await _get_json("/api/models", params)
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
        archs.mark(out[-1], str((m.get("gguf") or {}).get("architecture") or ""))
        sib = m.get("siblings")
        if isinstance(sib, list) and sib and not any(
                str(f.get("rfilename", "")).lower().endswith(".gguf") and "mmproj" not in str(f.get("rfilename", "")).lower()
                for f in sib if isinstance(f, dict)):
            # v0.83.6: tagged "gguf" on the Hub but holds no GGUF model (Ben found "Looped-Qwen3.8-Flash-Next")
            out[-1]["unsupported"] = True
            out[-1]["unsupported_text"] = NO_GGUF_TEXT
    out.sort(key=lambda r: bool(r.get("unsupported")))  # ones that can't run go to the bottom, marked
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
MAX_HEADER_PROBES = 16  # v0.83.5: every size worth a look (was 6, which left the bigger ones guessed)
MOE_NAME_RE = re.compile(r"(?<![a-z0-9])a\d+(?:\.\d+)?b(?![a-z0-9])", re.I)  # "-A3B": a mixture-of-experts model


HEADER_STEP = 2 * 1024 * 1024  # 2026-12-19: try to read the header after every 2 MB that arrives, and stop once it reads
HEADER_PROBES_AT_ONCE = 2  # 2026-12-19: 16 sizes read at once (up to 48 MB each) made pages and downloads lag
HEADER_SAVED_KEY = "hf_headers"  # 2026-12-19: what was read stays known after a restart (a file id never changes)
HEADER_SAVED_MAX = 300
_probe_sem: asyncio.Semaphore | None = None


def _saved_header(key: str) -> dict[str, Any] | None:
    got = (db.get_setting(HEADER_SAVED_KEY, {}) or {}).get(key)
    return dict(got) if isinstance(got, dict) else None


def _save_header(key: str, info: dict[str, Any]) -> None:
    try:
        json.dumps(info)
    except (TypeError, ValueError):
        return
    got = dict(db.get_setting(HEADER_SAVED_KEY, {}) or {})
    got[key] = info
    while len(got) > HEADER_SAVED_MAX:
        got.pop(next(iter(got)))
    db.set_setting(HEADER_SAVED_KEY, got)


async def _stream_header(url: str, size: int, auth: bool) -> tuple[int, dict[str, Any] | None]:
    """Read the start of a file only until its header is complete (most are 3-10 MB), never more than the last of
    HEADER_TRIES. Returns (HTTP status, (metadata, tensor sizes) or None)."""
    limit = min(HEADER_TRIES[-1], size) if size else HEADER_TRIES[-1]
    buf = bytearray()
    next_try = HEADER_STEP
    async with client(auth=auth, timeout=30) as c:
        async with c.stream("GET", url, headers={"Range": f"bytes=0-{limit - 1}", "Accept-Encoding": "identity"}) as r:
            if r.status_code not in (200, 206):
                return r.status_code, None
            async for chunk in r.aiter_bytes(256 * 1024):
                buf += chunk
                done = len(buf) >= limit
                if len(buf) >= next_try or done:
                    next_try = len(buf) + HEADER_STEP
                    try:
                        # reading a big header takes CPU: do it off the event loop (v1.2.2)
                        got = await asyncio.to_thread(gguf.header_from_bytes, bytes(buf[:limit]), size)
                        return r.status_code, got
                    except gguf.GGUFError as e:
                        if "Unexpected end" not in str(e) or done:
                            return r.status_code, None
                if done:
                    break
    try:
        return 206, await asyncio.to_thread(gguf.header_from_bytes, bytes(buf[:limit]), size)
    except gguf.GGUFError:
        return 206, None


async def _remote_header(repo: str, path: str, size: int, oid: str) -> dict[str, Any] | None:
    """Metadata summary + the bytes that stay on the disk, read from the start of a file on Hugging Face."""
    global _probe_sem
    key = oid or f"{repo}/{path}:{size}"
    if key in _HEADER_CACHE:
        return _HEADER_CACHE[key]
    if oid and (saved := _saved_header(oid)) is not None:
        _HEADER_CACHE[key] = saved
        return saved
    url = f"/{quote(repo, safe='/')}/resolve/main/{quote(path, safe='/')}"
    if _probe_sem is None:
        _probe_sem = asyncio.Semaphore(HEADER_PROBES_AT_ONCE)
    async with _probe_sem:
        if key in _HEADER_CACHE:  # another page asked for the same file while this one waited
            return _HEADER_CACHE[key]
        try:
            status, got = await _stream_header(url, size, auth=False)
            if status in (401, 403) and "Authorization" in headers():
                status, got = await _stream_header(url, size, auth=True)
        except (httpx.HTTPError, ValueError, OverflowError, MemoryError):
            return None
    if got is None:
        return None
    meta, sizes = got
    info = await asyncio.to_thread(gguf.summarize, meta)
    info["lazy_bytes"] = sum(n for name, n in sizes.items() if name.startswith(gguf.LAZY_TENSORS))
    _HEADER_CACHE[key] = info
    if oid:
        _save_header(oid, info)
    return info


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


# 2026-12-19: plan with this PC's own RAM, the same way Recommended setups do: everything but what Windows, the browser and
# Burrow need. What happens to be free while you browse also counts the chat model Burrow has loaded right now, which
# it lets go of before the new one loads, so sizes showed as too big on a 32 GB PC.
RAM_KEEP_MB = 8 * 1024


def _warm_ram() -> dict[str, int]:
    from . import warm  # here, not at the top: warm imports this module's neighbours
    return warm.ram()


def ram_for_experts(ram: dict[str, int]) -> int:
    """The RAM figure moe_spill gets (it keeps its own floor of MOE_RAM_FLOOR_MB on top). The Models page's memory
    slider can lower it (2026-12-19)."""
    from . import llm, memlimit
    total, free = int(ram.get("total_mb") or 0), int(ram.get("available_mb") or 0)
    got = free if not total else max(free, total - RAM_KEEP_MB + llm.MOE_RAM_FLOOR_MB)
    allowed = memlimit.ram_allowed_mb(ram)
    return got if allowed is None else min(got, allowed + llm.MOE_RAM_FLOOR_MB)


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
        spill = llm.moe_spill(info, weights, ctx, kv, budget, ram_for_experts(warm.ram()))
        if spill:
            level, text = "tight", "Fits: some of its experts will sit in normal RAM (a little slower)"
            need = spill["need_mb"]
            grp["ram_mb"] = spill["ram_mb"]
            grp["ram_layers"] = spill["n_cpu_moe"]
            grp["layers"] = int(info.get("layers") or 0)
        elif (want := llm.moe_spill(info, weights, ctx, kv, budget, 1 << 30)) is not None:
            # 2026-12-19: an expert model that would run with more normal RAM: say how much it needs, so the list can
            # show "needs 20 GB in RAM, you have 32 GB" instead of a plain red mark
            grp["ram_need_mb"] = want["ram_mb"]
            text = "Too big for your graphics card plus your normal RAM"
    grp["need_mb"] = need
    grp["fit"] = level
    grp["fit_text"] = text
    if info is not None:
        grp["lazy_bytes"] = lazy
        grp["measured"] = True  # sizes read from the file itself, not guessed


# v0.83.5: quality order of the usual sizes, lowest first ("UD-" and "_XL" builds count a little higher). The star goes
# to the best quality that runs, not the biggest file: a Qwen4 build can keep more of itself on the drive and so be
# smaller on the card than a lower-quality size.
QUALITY = ["TQ1_0", "IQ1_S", "IQ1_M", "TQ2_0", "IQ2_XXS", "IQ2_XS", "IQ2_S", "IQ2_M", "Q2_K", "Q2_K_S", "Q2_K_L",
           "IQ3_XXS", "IQ3_XS", "Q3_K_S", "IQ3_S", "IQ3_M", "Q3_K_M", "Q3_K_L", "Q3_K_XL", "IQ4_XS", "IQ4_NL",
           "Q4_0", "Q4_K_S", "Q4_1", "MXFP4", "MXFP4_MOE", "Q4_K_M", "Q4_K_L", "Q4_K_XL", "Q5_0", "Q5_K_S", "Q5_1",
           "Q5_K_M", "Q5_K_L", "Q5_K_XL", "Q6_K", "Q6_K_L", "Q6_K_XL", "Q8_0", "Q8_K_XL", "BF16", "F16", "F32"]


def quality_rank(quant: str) -> float:
    q = quant.upper()
    ud = q.startswith("UD-")
    q = q.removeprefix("UD-")
    if q in QUALITY:
        return QUALITY.index(q) + (0.5 if ud else 0)
    m = re.match(r"I?Q(\d)", q)
    return QUALITY.index(f"Q{m.group(1)}_K_M") - 0.1 if m and f"Q{m.group(1)}_K_M" in QUALITY else -1


def runs_well(grp: dict[str, Any]) -> bool:
    """Fits on the card, or keeps at most half its layers' experts in normal RAM (more than that gets slow)."""
    if grp["fit"] == "too_big" or grp["quant"] == "GGUF" or grp.get("unsupported"):
        return False
    layers = int(grp.get("layers") or 0)
    return not grp.get("ram_layers") or (layers > 0 and grp["ram_layers"] <= layers // 2)


def pick_sizes(groups: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """(the star: best quality that runs fully on the graphics card,
        the best quality that runs well with some experts in normal RAM, if that's better than the star)."""
    def best(cands: list[dict[str, Any]]) -> dict[str, Any] | None:
        cands = [g for g in cands if not grp_is_tiny(g)] or cands
        return max(cands, key=lambda g: (quality_rank(g["quant"]), g["size_bytes"]), default=None)
    on_card = best([g for g in groups if runs_well(g) and not g.get("ram_layers")])
    with_ram = best([g for g in groups if runs_well(g) and g.get("ram_layers")])
    if on_card is None:
        return with_ram, None
    if with_ram is not None and quality_rank(with_ram["quant"]) > quality_rank(on_card["quant"]):
        return on_card, with_ram
    return on_card, None


def label_duplicates(groups: list[dict[str, Any]]) -> None:
    """Two builds of the same size in one repo (a "v2", a folder): name each so they don't look like one listed twice."""
    by: dict[str, list[dict[str, Any]]] = {}
    for g in groups:
        by.setdefault(g["quant"].upper(), []).append(g)
    for same in by.values():
        if len(same) < 2:
            continue
        names = [g["key"].rsplit("/", 1)[-1] for g in same]
        pre = 0
        while all(len(n) > pre for n in names) and len({n[pre] for n in names}) == 1:
            pre += 1
        shorts = [re.sub(re.escape(g["quant"]), "", n[pre:], flags=re.I).strip("-_. ") for g, n in zip(same, names)]
        if len(set(shorts)) == len(shorts) and all(shorts):
            for g, sh in zip(same, shorts):
                g["variant"] = sh
            continue
        for g, sh in zip(same, shorts):  # same name: tell them apart by how they're stored
            folder = g["key"].rsplit("/", 1)[0] if "/" in g["key"] else ""
            g["variant"] = sh or (f"{folder} folder" if folder else ("split download" if g["parts"] > 1 else "single file"))


async def repo_file_list(repo: str, ctx: int = 8192) -> dict[str, Any]:
    """v1.2.2: just the sizes on offer and the picture reader, with no fit check: enough to start a download of a
    known size. repo_files() below also reads headers on Hugging Face to rate every size, which is slow."""
    tree = await repo_tree(repo)
    return {"repo": repo, "files": group_gguf_files(tree), "vision": vision_choice(tree)}


async def repo_files(repo: str, ctx: int = 8192) -> dict[str, Any]:
    info = await _get_json(f"/api/models/{quote(repo, safe='/')}")
    tree = await repo_tree(repo)
    groups = group_gguf_files(tree)
    g = gpu.status()
    from . import memlimit
    budget = memlimit.card_budget(fit.total_budget_mb(g))  # 2026-12-19: the Models page's memory slider
    probe = [grp for grp in groups if _worth_probing(repo, grp, budget)][:MAX_HEADER_PROBES]
    headers_got = await asyncio.gather(*(_group_header(repo, grp) for grp in probe)) if probe else []
    found = {id(grp): h for grp, h in zip(probe, headers_got)}
    repo_arch = str((info.get("gguf") or {}).get("architecture") or "")
    for grp in groups:  # sorted small -> large
        _rate(grp, ctx, budget, found.get(id(grp)))
        # v0.83.6: the file's own header names its kind when it was read; otherwise the repo's summary does
        archs.mark(grp, str((found.get(id(grp)) or {}).get("architecture") or "") or repo_arch)
        grp["room_for_images"] = budget > 0 and grp["fit"] == "fits" and grp["need_mb"] <= budget - fit.IMAGE_RESERVE_MB
    pick, ram_pick = pick_sizes(groups)
    label_duplicates(groups)
    if pick is not None:
        pick["recommended"] = True
    if ram_pick is not None:
        ram_pick["ram_recommended"] = True
    for grp in groups:
        grp.pop("part_sizes", None)
    tags = info.get("tags") or []
    return {
        "repo": repo,
        "gpu_name": str(g.get("name") or ""),  # 2026-12-19: the list says which card its sums are for
        "gpu_total_mb": int(g.get("total_mb") or 0) if g.get("available") else 0,
        "ram_total_mb": int(_warm_ram().get("total_mb") or 0),
        "vision": vision_choice(tree),
        "gated": bool(info.get("gated")),
        "license": next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), ""),
        "tags": [t for t in tags if ":" not in t][:16],
        "downloads": info.get("downloads", 0),
        "likes": info.get("likes", 0),
        "budget_mb": budget,
        "ctx": ctx,
        "files": groups,
        "arch": repo_arch,
        "unsupported": bool(groups) and all(g.get("unsupported") for g in groups),
        "unsupported_text": archs.why_not(repo_arch) if archs.runs(repo_arch) is False else "",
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


# v0.88: kinds of picture model Burrow has no recipe for (yet), told apart by their Hub tags or name
UNSUPPORTED_IMAGE_KINDS = (
    ("qwen-image", "Qwen-Image"), ("qwen_image", "Qwen-Image"), ("hidream", "HiDream"),
    ("stable-diffusion-3", "Stable Diffusion 3"), ("sd3", "Stable Diffusion 3"), ("hunyuan", "Hunyuan"),
    ("kolors", "Kolors"), ("pixart", "PixArt"), ("sana", "Sana"), ("cogview", "CogView"), ("lumina", "Lumina"),
    ("auraflow", "AuraFlow"), ("kandinsky", "Kandinsky"), ("deepfloyd", "DeepFloyd"), ("wuerstchen", "Würstchen"),
    ("stable-cascade", "Stable Cascade"), ("bria", "BRIA"),
)
TEXT_ENCODER_GGUF = re.compile(r"(^|/)(text_encoders?|clip|t5|umt5|qwen[^/]*vl|llava|mmproj)|(^|[/_-])(t5xxl|umt5|clip_[lg]|"
                               r"qwen[-_]?3[-_]?4b|qwen[-_]?2\.5[-_]?vl)", re.I)
DIFFUSERS_TEXT = ("This repo is in the \"diffusers\" folder layout: the model is split into many pieces made for "
                  "other programs (Python's diffusers library). Burrow's picture engine needs the model as one "
                  ".safetensors or .gguf file.")
OTHER_FILES_TEXT = ("This repo has no picture model file Burrow can use (only files for other programs, or older "
                    "formats that can run hidden code).")


def ready_copy(family: str, words: str) -> dict[str, str] | None:
    """A Burrow-ready copy (one file) of a popular model that also comes in the diffusers layout."""
    w = words.lower()
    if family == "zimage" or "z-image" in w or "z_image" in w or "zimage" in w:
        if "turbo" in w:
            return {"repo": "Comfy-Org/z_image_turbo", "label": "Z-Image Turbo"}
        if "edit" not in w:
            return {"repo": "Comfy-Org/z_image", "label": "Z-Image"}
    if family == "flux" or "flux" in w:
        if "schnell" in w:
            return {"repo": "Comfy-Org/flux1-schnell", "label": "Flux.1 schnell"}
        if "dev" in w and not any(x in w for x in ("kontext", "krea", "fill", "redux", "canny", "depth")):
            return {"repo": "Comfy-Org/flux1-dev", "label": "Flux.1 dev"}
    return None


def _single_file(path: str) -> bool:
    """A .safetensors file that is a whole model (not one piece of a diffusers folder or a split file)."""
    return (path.endswith(".safetensors") and not path.startswith(DIFFUSERS_DIRS)
            and "diffusion_pytorch_model" not in path and "/model-0000" not in f"/{path}")


def _image_gguf(path: str) -> bool:
    """A GGUF picture model (the diffusion part), not a GGUF text encoder that some repos put next to it."""
    return path.lower().endswith(".gguf") and not path.startswith(DIFFUSERS_DIRS) and not TEXT_ENCODER_GGUF.search(path)


def image_runs(paths: list[str], tags: list[str], name: str, family: str) -> dict[str, Any]:
    """Can Burrow's picture engine run anything in this repo? {"runs": bool, "format": "safetensors"|"gguf"|"",
    "unsupported_text": str, "ready_copy": {...}|None}"""
    words = " ".join(tags + [name])
    other = next((label for key, label in UNSUPPORTED_IMAGE_KINDS
                  if key in [t.lower() for t in tags] or key in name.lower()), "") if not family else ""
    if other:
        return {"runs": False, "format": "", "ready_copy": None,
                "unsupported_text": f"It's a {other} model, a kind Burrow's picture engine has no recipe for yet."}
    if any(_single_file(p) for p in paths):
        return {"runs": True, "format": "safetensors", "unsupported_text": "", "ready_copy": None}
    if any(_image_gguf(p) for p in paths):
        return {"runs": True, "format": "gguf", "unsupported_text": "", "ready_copy": None}
    diffusers = any(p.startswith(DIFFUSERS_DIRS) or p == "model_index.json" for p in paths)
    copy = ready_copy(family, words) if diffusers else None
    text = DIFFUSERS_TEXT if diffusers else OTHER_FILES_TEXT
    if copy:
        text += f" A ready-made one-file copy of {copy['label']} is one click away."
    return {"runs": False, "format": "", "unsupported_text": text, "ready_copy": copy}


async def search_images(query: str = "", kind: str = "checkpoint", sort: str = "trending",
                        limit: int = 40) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"pipeline_tag": "text-to-image", "limit": limit,
                              "sort": SORTS.get(sort, "trendingScore"), "direction": -1}
    if kind == "lora":
        params["filter"] = "lora"
    if query.strip():
        params["search"] = query.strip()
    # v0.88: each repo's file list too, so ones Burrow can't run are marked (and sorted to the bottom) right away
    params["expand[]"] = ["downloads", "likes", "lastModified", "createdAt", "gated", "tags", "trendingScore", "siblings"]
    try:
        items = await _get_json("/api/models", params)
    except HubError:
        params.pop("expand[]")  # an older Hub mirror that doesn't know "expand": the list without the checks
        if params["sort"] == "trendingScore":
            params["sort"] = "downloads"
        items = await _get_json("/api/models", params)
    out = []
    for m in items:
        repo = m.get("id") or m.get("modelId")
        if not repo:
            continue
        tags = m.get("tags") or []
        family = guess_family(tags, repo)
        row: dict[str, Any] = {
            "repo": repo, "author": repo.split("/")[0], "name": repo.split("/")[-1],
            "downloads": m.get("downloads", 0), "likes": m.get("likes", 0),
            "updated": m.get("lastModified") or m.get("createdAt"), "gated": bool(m.get("gated")),
            "family": family, "format": "", "unsupported": False, "unsupported_text": "", "ready_copy": None,
            "tags": [t for t in tags if not t.startswith(("region:", "license:", "dataset:", "base_model:"))][:10],
        }
        sib = m.get("siblings")
        if isinstance(sib, list) and sib:
            paths = [str(f.get("rfilename", "")) for f in sib if isinstance(f, dict)]
            r = image_runs(paths, tags, repo.split("/")[-1], family)
            row.update(format=r["format"], unsupported=not r["runs"], unsupported_text=r["unsupported_text"],
                       ready_copy=r["ready_copy"])
        out.append(row)
    out.sort(key=lambda r: bool(r["unsupported"]))  # ones that can't run go to the bottom, marked
    return out


def image_quant(path: str) -> str:
    m = QUANT_RE.search(path.rsplit("/", 1)[-1])
    return m.group(0).upper() if m else ""


async def image_repo_files(repo: str) -> dict[str, Any]:
    info = await _get_json(f"/api/models/{quote(repo, safe='/')}")
    tree = await repo_tree(repo)
    tags = info.get("tags") or []
    family = guess_family(tags, repo)
    files = []
    for item in tree:
        path = item.get("path", "")
        if item.get("type") != "file":
            continue
        is_gguf = _image_gguf(path)
        if not is_gguf and not _single_file(path):
            continue
        size = (item.get("lfs") or {}).get("size") or item.get("size") or 0
        if is_gguf and size < MIN_MODEL_BYTES:
            continue
        files.append({
            "path": path, "size_bytes": size, "oid": (item.get("lfs") or {}).get("oid") or item.get("oid") or "",
            "kind": "diffusion_model" if is_gguf else guess_kind(path, tags),
            "family": guess_family(tags, path) or family,
            "format": "gguf" if is_gguf else "safetensors", "quant": image_quant(path) if is_gguf else "",
        })
    # one-file .safetensors first, then GGUF from best quality down; helpers last
    files.sort(key=lambda f: (f["kind"] not in ("checkpoint", "diffusion_model"), f["format"] == "gguf",
                              -quality_rank(f["quant"]) if f["quant"] else 0, f["path"]))
    r = image_runs([i.get("path", "") for i in tree if i.get("type") == "file"], tags, repo.split("/")[-1], family)
    return {
        "repo": repo, "gated": bool(info.get("gated")), "family": family,
        "license": next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), ""),
        "diffusers_only": not files and any(i.get("path", "").startswith(DIFFUSERS_DIRS) for i in tree),
        "unsupported": not files, "unsupported_text": "" if files else r["unsupported_text"],
        "ready_copy": None if files else r["ready_copy"], "files": files,
    }
