"""Character share packs (v0.45.0): one file with everything that makes a character themselves.

Export makes a .burrowchar file (a ZIP): who they are (name, personality, greeting), their look tags and locked
look, their outfits and expressions, their portrait, their trained look and the LoRAs of their locked look (the real
.safetensors files), and their voice (the voice settings, and the short voice clip a copied voice is made from).

Import adds them as a new character on this or another PC: LoRA files go into the LoRA folder (a file that is
already there is reused), the voice clip into the voice samples, the portrait into Images. The base picture model
itself is too big to pack; it is named in the pack, and when the same model is installed here the locked look uses
it again. Nothing in the pack is ever run: it is only names, settings, pictures, sound and LoRA weights."""
from __future__ import annotations

import io
import json
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from . import config, db

router = APIRouter()

FORMAT = 1
MAX_PACK = 4 * 1024**3  # 4 GB: a few LoRAs at most
SAFE_NAME = re.compile(r"^[\w.\- ()\[\]]{1,160}$")


def _model_file(mid: str) -> tuple[dict[str, Any], Path] | None:
    m = db.get_model(mid) if mid else None
    if not m or not m.get("files"):
        return None
    p = config.kind_dir(m["kind"]) / m["files"][0]
    return (m, p) if p.exists() else None


def contents(c: dict[str, Any]) -> dict[str, Any]:
    """What a pack of this character holds (for the Export dialog): sizes in MB."""
    loras = []
    trained = (c.get("trained") or {}).get("lora_id")
    for lid, role in [(trained, "trained"), *[(lo.get("id"), "look") for lo in (c.get("look_recipe") or {}).get("loras") or []]]:
        got = _model_file(lid or "")
        if got and all(x["id"] != got[0]["id"] for x in loras):
            loras.append({"id": got[0]["id"], "name": got[0]["name"], "role": role,
                          "mb": round(got[1].stat().st_size / 1024**2)})
    sample = ((c.get("voice") or {}).get("feeling") or {}).get("sample")
    return {"loras": loras, "voice": bool(c.get("voice")), "voice_clip": bool(sample),
            "outfits": len((c.get("wardrobe") or {}).get("outfits") or []), "portrait": bool(c.get("portrait")),
            "total_mb": sum(x["mb"] for x in loras) + 1}


def build(cid: str, with_loras: bool = True) -> tuple[str, bytes]:
    """(file name, the .burrowchar ZIP bytes)."""
    from . import voice_plus
    c = db.get_character(cid)
    if not c:
        raise HTTPException(404, "Character not found")
    buf = io.BytesIO()
    files: dict[str, Any] = {"loras": []}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if c.get("portrait"):
            im = db.get_image(c["portrait"])
            if im and (config.GALLERY_DIR / im["file"]).exists():
                z.write(config.GALLERY_DIR / im["file"], "portrait.png")
                files["portrait"] = "portrait.png"
        if with_loras:
            for lo in contents(c)["loras"]:
                m, p = _model_file(lo["id"])  # type: ignore[misc]
                arc = f"loras/{Path(m['files'][0]).name}"
                z.write(p, arc, compress_type=zipfile.ZIP_STORED)  # weights don't shrink: don't spend time trying
                files["loras"].append({"file": arc, "role": lo["role"], "id": m["id"], "name": m["name"],
                                       "meta": m.get("meta") or {}})
        sample = ((c.get("voice") or {}).get("feeling") or {}).get("sample")
        if sample and re.fullmatch(r"[0-9a-f]{16}\.wav", str(sample)) and (voice_plus.SAMPLES_DIR / sample).exists():
            z.write(voice_plus.SAMPLES_DIR / sample, f"voice/{sample}")
            files["voice_clip"] = f"voice/{sample}"
        base = (c.get("look_recipe") or {}).get("model_id")
        bm = db.get_model(base) if base else None
        data = {"format": FORMAT, "app": "Burrow", "version": config.VERSION, "made_at": time.time(),
                "character": {k: c.get(k) for k in ("name", "avatar", "description", "system_prompt", "greeting",
                                                     "look", "look_recipe", "wardrobe", "voice", "trained")},
                "base_model": {"name": bm["name"], "file": Path(bm["files"][0]).name} if bm and bm.get("files") else None,
                "files": files}
        z.writestr("character.json", json.dumps(data, indent=2))
    nice = re.sub(r"[^\w\- ]+", "", c["name"]).strip() or "character"
    return f"{nice}.burrowchar", buf.getvalue()


def _find_lora(file_name: str) -> dict[str, Any] | None:
    for m in db.list_models("lora"):
        if m.get("kind") == "lora" and m.get("files") and Path(m["files"][0]).name == file_name:
            return m
    return None


def unpack(raw: bytes) -> dict[str, Any]:
    """Add the character in the pack as a new character. Returns it."""
    from . import main as m_
    from . import voice_plus
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        data = json.loads(z.read("character.json"))
    except (zipfile.BadZipFile, KeyError, ValueError) as e:
        raise HTTPException(400, "That isn't a Burrow character pack (.burrowchar).") from e
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("character"), dict):
        raise HTTPException(400, "That character pack is from a newer Burrow. Update Burrow first.")
    names = set(z.namelist())
    ch = data["character"]
    files = data.get("files") or {}
    if not str(ch.get("name") or "").strip():
        raise HTTPException(400, "The pack has no character name.")

    # LoRA files: into the LoRA folder (reuse one that is already there)
    lora_dir = config.kind_dir("lora")
    lora_dir.mkdir(parents=True, exist_ok=True)
    id_map: dict[str, str] = {}
    added = False
    for lo in files.get("loras") or []:
        arc = str(lo.get("file") or "")
        fname = Path(arc).name
        if arc not in names or not fname.endswith(".safetensors") or not SAFE_NAME.match(fname):
            continue
        dest = lora_dir / fname
        info = z.getinfo(arc)
        if not dest.exists() or dest.stat().st_size != info.file_size:
            if dest.exists():
                dest = lora_dir / f"{Path(fname).stem}-{uuid.uuid4().hex[:6]}.safetensors"
            with z.open(arc) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out, 1024 * 1024)
            added = True
        id_map[str(lo.get("id") or "")] = dest.name
    if added or id_map:
        m_.scan_image_models()
    new_ids: dict[str, str] = {}
    for old, fname in id_map.items():
        found = _find_lora(fname)
        if found:
            new_ids[old] = found["id"]

    recipe = dict(ch.get("look_recipe") or {})
    if recipe:
        recipe["loras"] = [{**lo, "id": new_ids[lo["id"]]} for lo in recipe.get("loras") or [] if lo.get("id") in new_ids]
        base = data.get("base_model") or {}
        here = next((mm for mm in db.list_models()
                     if mm.get("files") and Path(mm["files"][0]).name == base.get("file")), None) if base else None
        recipe["model_id"] = here["id"] if here else ""
    trained = dict(ch.get("trained") or {})
    if trained.get("lora_id"):
        if trained["lora_id"] in new_ids:
            trained["lora_id"] = new_ids[trained["lora_id"]]
        else:
            trained = {}
    voice = dict(ch.get("voice") or {})
    feel = dict(voice.get("feeling") or {})
    clip = files.get("voice_clip")
    if feel.get("sample"):
        if clip in names:
            new = f"{uuid.uuid4().hex[:16]}.wav"
            voice_plus.SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
            (voice_plus.SAMPLES_DIR / new).write_bytes(z.read(clip))
            feel["sample"] = new
        else:
            feel.pop("sample", None)
        voice["feeling"] = feel

    names_now = {c["name"].lower() for c in db.list_characters()}
    name = str(ch["name"]).strip()[:80]
    if name.lower() in names_now:
        name = f"{name} (shared)"
    c = db.create_character({"name": name, "avatar": ch.get("avatar") or "🙂",
                             "description": str(ch.get("description") or ""), "system_prompt": str(ch.get("system_prompt") or ""),
                             "greeting": str(ch.get("greeting") or ""), "look": str(ch.get("look") or "")})
    portrait = ""
    if files.get("portrait") in names:
        from PIL import Image
        raw_png = z.read(files["portrait"])
        try:
            with Image.open(io.BytesIO(raw_png)) as im:
                w, h = im.size
                fname = f"shared-{uuid.uuid4().hex[:12]}.png"
                config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
                im.save(config.GALLERY_DIR / fname)
            portrait = db.add_image(fname, w, h, f"Portrait of {name}", {**recipe, "shared_pack": True})["id"]
        except Exception:  # noqa: BLE001 - a broken picture doesn't stop the import
            portrait = ""
    c = db.update_character(c["id"], {"look_recipe": recipe or None, "wardrobe": ch.get("wardrobe") or None,
                                      "voice": voice or None, "trained": trained or None,
                                      **({"portrait": portrait} if portrait else {})})
    return {"character": c, "loras": len(new_ids), "voice_clip": bool(feel.get("sample")),
            "base_model_missing": (data.get("base_model") or {}).get("name") if recipe and not recipe.get("model_id") else ""}


@router.get("/api/characters/{cid}/pack")
def pack_info(cid: str) -> dict[str, Any]:
    c = db.get_character(cid)
    if not c:
        raise HTTPException(404, "Character not found")
    return contents(c)


@router.get("/api/characters/{cid}/pack/file")
async def pack_file(cid: str, loras: bool = True) -> Response:
    import asyncio
    from urllib.parse import quote
    name, data = await asyncio.to_thread(build, cid, loras)
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.post("/api/characters/pack")
async def pack_import(request: Request) -> dict[str, Any]:
    """The .burrowchar file as the raw request body."""
    import asyncio
    raw = await request.body()
    if not raw:
        raise HTTPException(400, "No file.")
    if len(raw) > MAX_PACK:
        raise HTTPException(413, "That pack is too big.")
    return await asyncio.to_thread(unpack, raw)
