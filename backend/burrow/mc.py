"""v0.71.0 Minecraft, deeper.

- Whole resource pack: a theme ("cozy autumn") redraws the blocks and items you pick, in one style and palette,
  as a resource pack you drop into Minecraft.
- Build it in Minecraft: a picture as pixel art, or a 3D model as a statue, made of real blocks, as a data pack:
  stand where it should go and type one command.
- Mob maker: a new mob for Bedrock (its own model, texture, health, speed and behaviour), and for Java a named,
  stronger version of an existing mob.
- Custom biomes and dimensions: a data pack with your own biomes (colours, trees, ores, mobs) and a dimension to
  reach with one command.
- Quest book: quests as advancements (with rewards), and a book that lists them.
- Bedrock add-ons: your items and blocks (pictures from the gallery as textures) as one .mcaddon file.
- Minecraft server in one click: lives in mcserver.py.
- Modpack maker: pick mods from Modrinth; Burrow adds what they need and makes a .mrpack that Prism Launcher, the
  Modrinth App and ATLauncher open.
- Ready-to-publish mod page: description, summary, tags, icon and pictures in one folder. Burrow never uploads it.
- Translate your mod: the language file in up to 20 languages, keys and %s placeholders kept.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import time
import uuid
import zipfile
from typing import Any

import numpy as np
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()

# Java versions Burrow writes packs for: (resource pack format, data pack format). Newer versions read the range.
VERSIONS: dict[str, tuple[int, Any]] = {
    "1.20.1": (15, 15), "1.20.4": (22, 26), "1.21.1": (34, 48), "1.21.4": (46, 61), "1.21.5": (55, 71),
    "1.21.8": (64, 81), "1.21.10": (69, 88), "1.21.11": (75, [94, 1]), "26.1": (84, [94, 1]),
}
NEWEST = "1.21.11"


def _major(f: Any) -> int:
    return f[0] if isinstance(f, list) else int(f)


def mcmeta(version: str, description: str, data: bool) -> bytes:
    """pack.mcmeta that the picked version reads, and that newer versions also accept."""
    rp, dp = VERSIONS.get(version, VERSIONS[NEWEST])
    f = dp if data else rp
    pack: dict[str, Any] = {"description": description[:120], "pack_format": _major(f),
                            "supported_formats": {"min_inclusive": _major(f), "max_inclusive": 999},
                            "min_format": f, "max_format": 999}
    return json.dumps({"pack": pack}, indent=2).encode()


def _ver(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", version)[:3])


def _plural(version: str) -> bool:
    """Data pack folders were plural (functions, advancements) before 1.21."""
    v = _ver(version)
    return v[0] == 1 and v[:2] < (1, 21)


def slug(text: str, fallback: str = "burrow") -> str:
    return re.sub(r"[^a-z0-9_]+", "_", text.lower()).strip("_")[:40] or fallback


def _zip(files: dict[str, bytes], name: str, ext: str = "zip", mime: str = "application/zip") -> Response:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    safe = re.sub(r"[^A-Za-z0-9 _.-]", "", name).strip() or "burrow"
    return Response(b.getvalue(), media_type=mime, headers={"Content-Disposition": f'attachment; filename="{safe}.{ext}"'})


def _png(im: Any) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


async def _ask_json(system: str, user: str, max_tokens: int = 2500) -> Any:
    from .everyday import ask, json_from
    reply = await ask(system, user, None, max_tokens, 0.4)
    got = json_from(reply)
    if got is None:
        raise HTTPException(502, "The chat model's answer wasn't in the right shape. Try again.")
    return got


@router.get("/api/mc/options")
def api_options() -> dict[str, Any]:
    return {"versions": list(VERSIONS), "newest": NEWEST, "rp_blocks": RP_BLOCKS, "rp_items": RP_ITEMS,
            "palette": len(BLOCKS), "mobs": list(JAVA_MOBS), "languages": LANGS, "features": list(FEATURES)}


# ---------------------------------------------------------------------------------------------- resource pack

RP_BLOCKS = ["stone", "cobblestone", "dirt", "grass_block_top", "oak_planks", "oak_log", "oak_leaves", "sand", "gravel",
             "stone_bricks", "bricks", "glass", "oak_door_top", "crafting_table_top", "furnace_front", "bookshelf"]
RP_ITEMS = ["apple", "bread", "diamond", "iron_ingot", "gold_ingot", "emerald", "stick", "diamond_sword",
            "diamond_pickaxe", "bow", "arrow", "potion", "book", "compass", "clock", "ender_pearl"]


class PackIn(BaseModel):
    theme: str = Field(..., min_length=2, max_length=120)
    blocks: list[str] = Field([], max_length=40)
    items: list[str] = Field([], max_length=40)
    version: str = NEWEST
    size: int = Field(16, ge=16, le=64)


def _rpacks() -> dict[str, Any]:
    return dict(db.get_setting("mc_rpacks", {}) or {})


@router.post("/api/mc/resourcepack")
def api_rpack(body: PackIn) -> dict[str, Any]:
    import random

    from . import gameart, pictures
    names = [("block", b) for b in body.blocks if re.fullmatch(r"[a-z0-9_]+", b)] + \
            [("item", i) for i in body.items if re.fullmatch(r"[a-z0-9_]+", i)]
    if not names:
        raise HTTPException(400, "Pick at least one block or item.")
    model = gameart._model(f"{body.theme} pixel art", [])
    seed = random.randint(1, 2**31 - 1)
    jobs = []
    for kind, n in names:
        what = n.replace("_top", "").replace("_front", "").replace("_", " ")
        p: dict[str, Any] = {"model_id": model["id"], "prompt": f"minecraft {what}, {body.theme} style, {gameart.TEXTURE_TAGS[kind]}",
                             "negative": gameart.TEXTURE_NEG, "batch": 1, "seed": seed, "loras": [], "style": None,
                             "character_ids": [], "people": "", "quick": True}
        pictures._size(p, model, "square", False)
        jobs.append({"kind": kind, "name": n, "job": gameart._start_job(p)["id"]})
    pid = uuid.uuid4().hex[:10]
    packs = _rpacks()
    packs[pid] = {"id": pid, "theme": body.theme, "version": body.version, "size": body.size, "parts": jobs, "at": time.time()}
    db.set_setting("mc_rpacks", dict(list(packs.items())[-30:]))
    return packs[pid] | {"done": 0}


def _rpack_state(p: dict[str, Any]) -> dict[str, Any]:
    from . import images
    done = 0
    for part in p["parts"]:
        j = images.manager.jobs.get(part["job"])
        part["state"] = j["state"] if j else ("done" if part.get("image") else "gone")
        if j and j["state"] == "done" and j.get("images"):
            part["image"] = j["images"][0]["id"]
        done += bool(part.get("image"))
    return p | {"done": done}


@router.get("/api/mc/resourcepack/{pid}")
def api_rpack_state(pid: str) -> dict[str, Any]:
    p = _rpacks().get(pid)
    if not p:
        raise HTTPException(404, "No such pack.")
    out = _rpack_state(p)
    packs = _rpacks()
    packs[pid] = {k: v for k, v in out.items() if k != "done"}
    db.set_setting("mc_rpacks", packs)
    return out


@router.get("/api/mc/resourcepack/{pid}/zip")
def api_rpack_zip(pid: str) -> Response:
    from . import gameart
    p = _rpacks().get(pid)
    if not p:
        raise HTTPException(404, "No such pack.")
    p = _rpack_state(p)
    files: dict[str, bytes] = {"pack.mcmeta": mcmeta(p["version"], f"{p['theme']} (made with Burrow)", False)}
    for part in p["parts"]:
        im = db.get_image(part.get("image", "")) if part.get("image") else None
        if not im:
            continue
        tex = gameart.make_texture(config.GALLERY_DIR / im["file"], part["kind"], p["size"], 24)
        files[f"assets/minecraft/textures/{part['kind']}/{part['name']}.png"] = tex
        if "pack.png" not in files:
            files["pack.png"] = tex
    if len(files) < 3:
        raise HTTPException(400, "No textures are finished yet.")
    files["README.txt"] = (b"Minecraft: Options > Resource Packs > Open Pack Folder, drop this ZIP in, then move it to "
                           b"the right-hand list.\r\n")
    return _zip(files, f"{p['theme']} resource pack")


# ---------------------------------------------------------------------------------------------- blocks (colours) and builds

# Solid blocks and their average colour (sRGB), for pictures and statues made of blocks.
BLOCKS: dict[str, tuple[int, int, int]] = {
    "white_concrete": (207, 213, 214), "light_gray_concrete": (125, 125, 115), "gray_concrete": (54, 57, 61),
    "black_concrete": (8, 10, 15), "brown_concrete": (96, 59, 31), "red_concrete": (142, 32, 32),
    "orange_concrete": (224, 97, 0), "yellow_concrete": (240, 175, 21), "lime_concrete": (94, 168, 24),
    "green_concrete": (73, 91, 36), "cyan_concrete": (21, 119, 136), "light_blue_concrete": (35, 137, 198),
    "blue_concrete": (44, 46, 143), "purple_concrete": (100, 31, 156), "magenta_concrete": (169, 48, 159),
    "pink_concrete": (213, 101, 142), "white_wool": (233, 236, 236), "light_gray_wool": (142, 142, 134),
    "gray_wool": (62, 68, 71), "black_wool": (20, 21, 25), "brown_wool": (114, 71, 40), "red_wool": (160, 39, 34),
    "orange_wool": (240, 118, 19), "yellow_wool": (248, 197, 39), "lime_wool": (112, 185, 25),
    "green_wool": (84, 109, 27), "cyan_wool": (21, 137, 145), "light_blue_wool": (58, 175, 217),
    "blue_wool": (53, 57, 157), "purple_wool": (121, 42, 172), "magenta_wool": (189, 68, 179), "pink_wool": (237, 141, 172),
    "white_terracotta": (209, 178, 161), "orange_terracotta": (161, 83, 37), "yellow_terracotta": (186, 133, 35),
    "red_terracotta": (143, 61, 46), "brown_terracotta": (77, 51, 35), "light_gray_terracotta": (135, 106, 97),
    "terracotta": (152, 94, 67), "pink_terracotta": (161, 78, 78), "cyan_terracotta": (86, 91, 91),
    "stone": (125, 125, 125), "cobblestone": (127, 127, 127), "oak_planks": (162, 130, 78),
    "spruce_planks": (114, 84, 48), "birch_planks": (192, 175, 121), "dark_oak_planks": (66, 43, 20),
    "sandstone": (216, 203, 155), "snow_block": (249, 254, 254), "quartz_block": (235, 229, 222),
    "gold_block": (246, 208, 61), "iron_block": (220, 220, 220), "diamond_block": (98, 237, 228),
    "emerald_block": (42, 203, 87), "lapis_block": (30, 67, 140), "redstone_block": (175, 24, 5),
    "moss_block": (89, 109, 45), "mud_bricks": (137, 103, 79), "prismarine": (99, 156, 151),
    "deepslate": (80, 80, 82), "blackstone": (42, 36, 41), "bone_block": (229, 225, 207),
}


def _lab(rgb: np.ndarray) -> np.ndarray:
    import cv2
    arr = np.asarray(rgb, np.uint8).reshape(-1, 1, 3)
    return cv2.cvtColor(arr, cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)


def nearest_blocks(rgb: np.ndarray, allowed: list[str] | None = None) -> list[str]:
    names = [n for n in BLOCKS if not allowed or n in allowed] or list(BLOCKS)
    pal = _lab(np.array([BLOCKS[n] for n in names]))
    lab = _lab(rgb)
    d = ((lab[:, None, :] - pal[None, :, :]) ** 2).sum(-1)
    return [names[i] for i in d.argmin(1)]


def pixel_art(im: Any, width: int, allowed: list[str] | None = None) -> list[list[str | None]]:
    """A picture as rows of block names (None where it's see-through), top row first."""
    from PIL import Image
    pic = im.convert("RGBA")
    h = max(1, round(pic.height * width / pic.width))
    small = np.asarray(pic.resize((width, h), Image.BOX))
    names = nearest_blocks(small[..., :3].reshape(-1, 3), allowed)
    rows: list[list[str | None]] = []
    for y in range(h):
        rows.append([names[y * width + x] if small[y, x, 3] > 128 else None for x in range(width)])
    return rows


def voxelize(verts: np.ndarray, tris: np.ndarray, colors: np.ndarray | None, height: int) -> dict[tuple[int, int, int], str]:
    """A 3D model (Y up) as blocks: points spread over every triangle, each filling its block."""
    lo, hi = verts.min(axis=0), verts.max(axis=0)
    scale = (height - 1) / max(float(hi[1] - lo[1]), 1e-6)
    v = (verts - lo) * scale
    a, b, c = v[tris[:, 0]], v[tris[:, 1]], v[tris[:, 2]]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    n = np.clip((area * 4).astype(int) + 1, 1, 200)
    rng = np.random.default_rng(1)
    idx = np.repeat(np.arange(len(tris)), n)
    r1, r2 = rng.random(len(idx)), rng.random(len(idx))
    flip = r1 + r2 > 1
    r1[flip], r2[flip] = 1 - r1[flip], 1 - r2[flip]
    pts = a[idx] + (b[idx] - a[idx]) * r1[:, None] + (c[idx] - a[idx]) * r2[:, None]
    cells = np.floor(pts + 0.5).astype(int)
    if colors is not None:
        col = (colors[tris[idx]].mean(axis=1) * 255).clip(0, 255)
    else:
        col = np.tile([200, 200, 200], (len(idx), 1))
    keys, inv = np.unique(cells, axis=0, return_inverse=True)
    sums = np.zeros((len(keys), 3))
    np.add.at(sums, inv.reshape(-1), col)
    cnt = np.bincount(inv.reshape(-1), minlength=len(keys))[:, None]
    names = nearest_blocks((sums / cnt).astype(np.uint8))
    return {(int(k[0]), int(k[1]), int(k[2])): names[i] for i, k in enumerate(keys)}


def _fill_cmds(blocks: dict[tuple[int, int, int], str]) -> list[str]:
    """setblock lines, joined into fill commands along X where the same block repeats."""
    out = []
    by_row: dict[tuple[int, int], list[tuple[int, str]]] = {}
    for (x, y, z), n in blocks.items():
        by_row.setdefault((y, z), []).append((x, n))
    for (y, z), cells in sorted(by_row.items()):
        cells.sort()
        start, prev, name = cells[0][0], cells[0][0], cells[0][1]
        for x, n in cells[1:] + [(10**9, "")]:
            if x == prev + 1 and n == name:
                prev = x
                continue
            if start == prev:
                out.append(f"setblock ~{start} ~{y} ~{z} minecraft:{name}")
            else:
                out.append(f"fill ~{start} ~{y} ~{z} ~{prev} ~{y} ~{z} minecraft:{name}")
            start, prev, name = x, x, n
    return out


def build_pack(name: str, blocks: dict[tuple[int, int, int], str], version: str) -> dict[str, bytes]:
    ns = "burrow"
    fn = slug(name, "build")
    folder = "functions" if _plural(version) else "function"
    cmds = _fill_cmds(blocks)
    if len(cmds) > 60000:
        raise HTTPException(400, "That build is too big for one command file. Make it smaller.")
    counts: dict[str, int] = {}
    for n in blocks.values():
        counts[n] = counts.get(n, 0) + 1
    files = {"pack.mcmeta": mcmeta(version, f"Build: {name}", True),
             f"data/{ns}/{folder}/{fn}.mcfunction": ("\n".join(cmds) + "\n").encode(),
             "blocks needed.txt": "\n".join(f"{c:5d}  {n.replace('_', ' ')}" for n, c in sorted(counts.items(), key=lambda x: -x[1])).encode(),
             "README.txt": (f"1. Singleplayer > pick your world > Edit > Open World Folder, open the datapacks folder,\r\n"
                            f"   and drop this ZIP in.\r\n2. In the game type /reload\r\n"
                            f"3. Stand where the build should start and type /function {ns}:{fn}\r\n"
                            f"   It builds towards east (+X), up and south (+Z) from where you stand. Cheats must be on.\r\n").encode()}
    return files


class PixelIn(BaseModel):
    image_id: str
    width: int = Field(64, ge=8, le=256)
    upright: bool = True  # standing wall (True) or flat on the ground
    palette: str = Field("all", pattern=r"^(all|wool|concrete|terracotta)$")
    version: str = NEWEST


@router.post("/api/mc/build/pixel")
def api_build_pixel(body: PixelIn) -> Response:
    from .studio import _img
    _im, pic = _img(body.image_id)
    allowed = None if body.palette == "all" else [n for n in BLOCKS if n.endswith(body.palette) or (body.palette == "terracotta" and "terracotta" in n)]
    rows = pixel_art(pic, body.width, allowed)
    h = len(rows)
    blocks = {}
    for y, row in enumerate(rows):
        for x, n in enumerate(row):
            if n:
                blocks[(x, h - 1 - y, 0) if body.upright else (x, 0, y)] = n
    return _zip(build_pack("pixel art", blocks, body.version), "pixel art build")


class StatueIn(BaseModel):
    figure_id: str
    height: int = Field(32, ge=8, le=160)
    version: str = NEWEST


@router.post("/api/mc/build/statue")
def api_build_statue(body: StatueIn) -> Response:
    from . import figure, three
    f = figure.get(body.figure_id)
    if not f or not (figure.FIG_DIR / f["file"]).exists():
        raise HTTPException(404, "That 3D model is gone.")
    v, t = figure.glb_mesh((figure.FIG_DIR / f["file"]).read_bytes())
    cols = None
    if f.get("image_id"):
        try:
            cols = three.paint(v, figure.cut_out(figure._picture(f["image_id"])[1]))
        except Exception:  # noqa: BLE001
            cols = None
    blocks = voxelize(v, t, cols, body.height)
    return _zip(build_pack(f.get("title") or "statue", blocks, body.version), "statue build")


# ---------------------------------------------------------------------------------------------- biomes and dimensions

FEATURES = {  # what a biome can have -> (generation step, vanilla placed features)
    "ores": (6, ["minecraft:ore_dirt", "minecraft:ore_gravel", "minecraft:ore_coal_upper", "minecraft:ore_coal_lower",
                 "minecraft:ore_iron_upper", "minecraft:ore_iron_middle", "minecraft:ore_iron_small", "minecraft:ore_gold",
                 "minecraft:ore_redstone", "minecraft:ore_diamond", "minecraft:ore_lapis", "minecraft:ore_copper"]),
    "oak trees": (9, ["minecraft:trees_plains"]), "birch trees": (9, ["minecraft:trees_birch"]),
    "dark forest": (9, ["minecraft:dark_forest_vegetation"]), "spruce trees": (9, ["minecraft:trees_taiga"]),
    "jungle": (9, ["minecraft:trees_jungle", "minecraft:bamboo_vegetation"]), "cherry trees": (9, ["minecraft:trees_cherry"]),
    "flowers": (9, ["minecraft:flower_plains", "minecraft:flower_default"]), "grass": (9, ["minecraft:patch_grass_plain"]),
    "mushrooms": (9, ["minecraft:brown_mushroom_normal", "minecraft:red_mushroom_normal"]),
    "cactus": (9, ["minecraft:patch_cactus_desert", "minecraft:patch_dead_bush"]),
    "lava lakes": (1, ["minecraft:lake_lava_underground", "minecraft:lake_lava_surface"]),
    "springs": (8, ["minecraft:spring_water", "minecraft:spring_lava"]),
    "snow": (10, ["minecraft:freeze_top_layer"]),
}
SPAWN_GROUPS = {"cow": "creature", "sheep": "creature", "pig": "creature", "chicken": "creature", "rabbit": "creature",
                "fox": "creature", "wolf": "creature", "horse": "creature", "zombie": "monster", "skeleton": "monster",
                "spider": "monster", "creeper": "monster", "enderman": "monster", "slime": "monster", "witch": "monster",
                "bat": "ambient", "cod": "water_ambient", "squid": "water_creature"}


class BiomeIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    sky: str = Field("#78a7ff", pattern=r"^#[0-9a-fA-F]{6}$")
    fog: str = Field("#c0d8ff", pattern=r"^#[0-9a-fA-F]{6}$")
    water: str = Field("#3f76e4", pattern=r"^#[0-9a-fA-F]{6}$")
    grass: str = Field("", pattern=r"^(|#[0-9a-fA-F]{6})$")
    foliage: str = Field("", pattern=r"^(|#[0-9a-fA-F]{6})$")
    temperature: float = Field(0.8, ge=-1, le=2)
    rain: bool = True
    features: list[str] = Field(["ores", "oak trees", "flowers", "grass"], max_length=16)
    mobs: list[str] = Field(["cow", "sheep", "zombie", "skeleton"], max_length=16)


class WorldIn(BaseModel):
    name: str = Field("My world", min_length=1, max_length=40)
    biomes: list[BiomeIn] = Field(..., min_length=1, max_length=8)
    dimension: bool = True
    sky_light: bool = True
    ambient: float = Field(0.0, ge=0, le=1)
    version: str = NEWEST


def _rgb(h: str) -> int:
    return int(h.lstrip("#"), 16)


def biome_json(b: BiomeIn, version: str) -> dict[str, Any]:
    steps: list[list[str]] = [[] for _ in range(11)]
    for f in b.features:
        if f in FEATURES:
            step, ids = FEATURES[f]
            steps[step] += [i for i in ids if i not in steps[step]]
    effects: dict[str, Any] = {"sky_color": _rgb(b.sky), "fog_color": _rgb(b.fog), "water_color": _rgb(b.water),
                               "water_fog_color": _rgb(b.water)}
    if b.grass:
        effects["grass_color"] = _rgb(b.grass)
    if b.foliage:
        effects["foliage_color"] = _rgb(b.foliage)
    spawners: dict[str, list[dict[str, Any]]] = {g: [] for g in ("monster", "creature", "ambient", "water_creature", "water_ambient", "misc")}
    for m in b.mobs:
        if m in SPAWN_GROUPS:
            g = SPAWN_GROUPS[m]
            spawners[g].append({"type": f"minecraft:{m}", "weight": 100 if g == "monster" else 10, "minCount": 1 if g != "creature" else 2,
                                "maxCount": 4})
    carvers: Any = ["minecraft:cave", "minecraft:cave_extra_underground", "minecraft:canyon"]
    if _ver(version) < (1, 21, 2):
        carvers = {"air": carvers}
    return {"has_precipitation": b.rain, "temperature": b.temperature, "downfall": 0.8 if b.rain else 0.0,
            "effects": effects, "spawners": spawners, "spawn_costs": {}, "carvers": carvers, "features": steps}


def world_pack(body: WorldIn) -> dict[str, bytes]:
    ns = slug(body.name, "world")
    files: dict[str, bytes] = {"pack.mcmeta": mcmeta(body.version, f"{body.name} (made with Burrow)", True)}
    names = []
    for b in body.biomes:
        bn = slug(b.name, "biome")
        names.append(bn)
        files[f"data/{ns}/worldgen/biome/{bn}.json"] = json.dumps(biome_json(b, body.version), indent=2).encode()
    folder = "functions" if _plural(body.version) else "function"
    if body.dimension:
        files[f"data/{ns}/dimension_type/{ns}.json"] = json.dumps({
            "ultrawarm": False, "natural": True, "piglin_safe": False, "respawn_anchor_works": False, "bed_works": True,
            "has_raids": True, "has_skylight": body.sky_light, "has_ceiling": False, "coordinate_scale": 1.0,
            "ambient_light": body.ambient, "logical_height": 384, "effects": "minecraft:overworld",
            "infiniburn": "#minecraft:infiniburn_overworld", "min_y": -64, "height": 384,
            "monster_spawn_light_level": {"type": "minecraft:uniform", "min_inclusive": 0, "max_inclusive": 7},
            "monster_spawn_block_light_limit": 0}, indent=2).encode()
        n = len(names)
        biomes = []
        for k, bn in enumerate(names):  # spread the biomes over temperature so each gets its share
            t = -1 + 2 * (k + 0.5) / n
            biomes.append({"biome": f"{ns}:{bn}", "parameters": {"temperature": round(t, 3), "humidity": 0, "continentalness": 0.3,
                                                                "erosion": 0, "weirdness": 0, "depth": 0, "offset": 0}})
        files[f"data/{ns}/dimension/{ns}.json"] = json.dumps({
            "type": f"{ns}:{ns}",
            "generator": {"type": "minecraft:noise", "settings": "minecraft:overworld",
                          "biome_source": {"type": "minecraft:multi_noise", "biomes": biomes}}}, indent=2).encode()
        files[f"data/{ns}/{folder}/go.mcfunction"] = f"execute in {ns}:{ns} run tp @s ~ 200 ~\n".encode()
        files[f"data/{ns}/{folder}/home.mcfunction"] = b"execute in minecraft:overworld run tp @s ~ 200 ~\n"
    files["README.txt"] = ("Make a NEW world: Create New World > More > Data Packs, drag this ZIP in and move it to the\r\n"
                           "right. (Worlds made before can't get new biomes.)\r\n"
                           + (f"In the world type /function {ns}:go to visit your dimension, and /function {ns}:home to come back.\r\n"
                              "You land high up: slow falling or creative mode helps.\r\n" if body.dimension else "")).encode()
    return files


@router.post("/api/mc/world")
def api_world(body: WorldIn) -> Response:
    if _ver(body.version) >= (1, 21, 11) or _ver(body.version)[0] > 1:
        raise HTTPException(400, "Minecraft 1.21.11 and newer changed how biome colours are written. Pick 1.21.10 or older "
                                 "for custom biomes for now.")
    return _zip(world_pack(body), f"{body.name} worldgen")


class DescribeIn(BaseModel):
    text: str = Field(..., min_length=3, max_length=800)


@router.post("/api/mc/world/describe")
async def api_world_describe(body: DescribeIn) -> dict[str, Any]:
    """The chat model turns a description into biome settings (colours, features and mobs from Burrow's lists)."""
    got = await _ask_json(
        "You design Minecraft biomes. Reply with JSON only: {\"name\": str, \"biomes\": [{\"name\": str, \"sky\": \"#rrggbb\", "
        "\"fog\": \"#rrggbb\", \"water\": \"#rrggbb\", \"grass\": \"#rrggbb\", \"foliage\": \"#rrggbb\", \"temperature\": -1..2, "
        "\"rain\": bool, \"features\": [...], \"mobs\": [...]}]} with 1 to 4 biomes. features only from: "
        + ", ".join(FEATURES) + ". mobs only from: " + ", ".join(SPAWN_GROUPS) + ".", body.text)
    out = []
    for b in (got.get("biomes") if isinstance(got, dict) else None) or []:
        try:
            out.append(BiomeIn(**{k: v for k, v in b.items() if k in BiomeIn.model_fields}).model_dump())
        except Exception:  # noqa: BLE001 - skip a biome the model got wrong
            continue
    if not out:
        raise HTTPException(502, "The chat model's biomes weren't usable. Try describing it differently.")
    return {"name": str(got.get("name") or "My world")[:40], "biomes": out}


# ---------------------------------------------------------------------------------------------- quest book

class Quest(BaseModel):
    title: str = Field(..., min_length=1, max_length=60)
    task: str = Field("get", pattern=r"^(get|kill|visit)$")
    target: str = Field(..., min_length=2, max_length=60)  # an item, a mob or a biome id ("diamond", "zombie", "desert")
    count: int = Field(1, ge=1, le=999)
    reward_item: str = Field("", max_length=60)
    reward_count: int = Field(1, ge=1, le=64)
    xp: int = Field(0, ge=0, le=10000)


class QuestsIn(BaseModel):
    name: str = Field("Quests", min_length=1, max_length=40)
    icon: str = Field("writable_book", max_length=60)
    quests: list[Quest] = Field(..., min_length=1, max_length=60)
    in_order: bool = True
    version: str = NEWEST


def _id(x: str) -> str:
    x = x.strip().lower().replace(" ", "_")
    return x if ":" in x else f"minecraft:{x}"


def quest_pack(body: QuestsIn) -> dict[str, bytes]:
    ns = slug(body.name, "quests")
    new = _ver(body.version) >= (1, 20, 5)
    adv = "advancements" if _plural(body.version) else "advancement"
    fn = "functions" if _plural(body.version) else "function"
    icon = (lambda i: {"id": _id(i)}) if new else (lambda i: {"item": _id(i)})
    files: dict[str, bytes] = {"pack.mcmeta": mcmeta(body.version, f"{body.name} (made with Burrow)", True)}
    files[f"data/{ns}/{adv}/root.json"] = json.dumps({
        "display": {"icon": icon(body.icon), "title": body.name, "description": "Quests made with Burrow",
                    "background": "minecraft:textures/gui/advancements/backgrounds/stone.png", "show_toast": False,
                    "announce_to_chat": False},
        "criteria": {"start": {"trigger": "minecraft:tick"}}}, indent=2).encode()
    parent = f"{ns}:root"
    lines = []
    for k, q in enumerate(body.quests, 1):
        qid = f"q{k:02d}_{slug(q.title, 'quest')[:24]}"
        if q.task == "get":
            item: dict[str, Any] = {"items": _id(q.target) if new else [_id(q.target)], "count": {"min": q.count}}
            crit = {"trigger": "minecraft:inventory_changed", "conditions": {"items": [item]}}
            what = f"Get {q.count} {q.target.replace('_', ' ')}"
            ic = q.target
        elif q.task == "kill":
            crit = {"trigger": "minecraft:player_killed_entity", "conditions": {"entity": {"type": _id(q.target)}}}
            what = f"Defeat a {q.target.replace('_', ' ')}"
            ic = "iron_sword"
        else:
            key = "biomes" if new else "biome"
            crit = {"trigger": "minecraft:location", "conditions": {"player": {"location": {key: _id(q.target)}}}}
            what = f"Find a {q.target.replace('_', ' ')}"
            ic = "compass"
        rewards: dict[str, Any] = {}
        if q.xp:
            rewards["experience"] = q.xp
        if q.reward_item:
            rewards["function"] = f"{ns}:reward/{qid}"
            files[f"data/{ns}/{fn}/reward/{qid}.mcfunction"] = f"give @s {_id(q.reward_item)} {q.reward_count}\n".encode()
        files[f"data/{ns}/{adv}/{qid}.json"] = json.dumps({
            "parent": parent, "display": {"icon": icon(ic), "title": q.title, "description": what, "frame": "task" if k < len(body.quests) else "challenge"},
            "criteria": {"done": crit}, **({"rewards": rewards} if rewards else {})}, indent=2).encode()
        if body.in_order:
            parent = f"{ns}:{qid}"
        lines.append(f"{k}. {q.title}: {what}" + (f" (reward: {q.reward_count} {q.reward_item.replace('_', ' ')})" if q.reward_item else ""))
    # a book listing the quests, 6 a page
    pages = [lines[i:i + 6] for i in range(0, len(lines), 6)]
    title = json.dumps(body.name[:30])
    if _ver(body.version) >= (1, 21, 5):  # pages are text components written straight in SNBT
        page_list = ",".join(json.dumps("\n".join(p)) for p in pages)
        give = f"give @s minecraft:written_book[written_book_content={{title:{title},author:\"Burrow\",pages:[{page_list}]}}]"
    else:  # pages are JSON text inside single-quoted strings
        page_list = ",".join("'" + json.dumps("\n".join(p)).replace("\\", "\\\\").replace("'", "\\'") + "'" for p in pages)
        if new:
            give = f"give @s minecraft:written_book[written_book_content={{title:{title},author:\"Burrow\",pages:[{page_list}]}}]"
        else:
            give = f"give @s minecraft:written_book{{title:{title},author:\"Burrow\",pages:[{page_list}]}}"
    files[f"data/{ns}/{fn}/book.mcfunction"] = (give + "\n").encode()
    files["quests.txt"] = "\n".join(lines).encode()
    files["README.txt"] = (f"Drop this ZIP into your world's datapacks folder and type /reload.\r\nPress L to see the quests "
                           f"(Advancements). Type /function {ns}:book for the quest book.\r\n").encode()
    return files


@router.post("/api/mc/quests")
def api_quests(body: QuestsIn) -> Response:
    return _zip(quest_pack(body), f"{body.name} quests")


@router.post("/api/mc/quests/describe")
async def api_quests_describe(body: DescribeIn) -> dict[str, Any]:
    got = await _ask_json(
        "You write Minecraft quest lines. Reply with JSON only: {\"name\": str, \"quests\": [{\"title\": str, \"task\": "
        "\"get\"|\"kill\"|\"visit\", \"target\": vanilla item id, mob id or biome id without minecraft:, \"count\": int, "
        "\"reward_item\": vanilla item id or \"\", \"reward_count\": int, \"xp\": int}]}. 5 to 12 quests, easy to hard.",
        body.text, 3000)
    qs = []
    for q in (got.get("quests") if isinstance(got, dict) else None) or []:
        try:
            qs.append(Quest(**{k: v for k, v in q.items() if k in Quest.model_fields}).model_dump())
        except Exception:  # noqa: BLE001
            continue
    if not qs:
        raise HTTPException(502, "The chat model's quests weren't usable. Try again.")
    return {"name": str(got.get("name") or "Quests")[:40], "quests": qs}


# ---------------------------------------------------------------------------------------------- Java mob variants

JAVA_MOBS = ["zombie", "skeleton", "spider", "creeper", "husk", "stray", "drowned", "piglin", "wolf", "iron_golem",
             "cow", "pig", "sheep", "chicken", "horse", "fox", "cat", "slime", "witch", "vindicator"]


class JavaMobIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    base: str = Field("zombie", max_length=30)
    health: float = Field(20, ge=1, le=1024)
    speed: float = Field(1.0, ge=0.2, le=4)  # times normal
    damage: float = Field(3, ge=0, le=100)
    size: float = Field(1.0, ge=0.25, le=4)
    holding: str = Field("", max_length=60)
    glowing: bool = False
    version: str = NEWEST


def java_mob(body: JavaMobIn) -> dict[str, bytes]:
    if body.base not in JAVA_MOBS:
        raise HTTPException(400, "Pick a mob from the list.")
    v = _ver(body.version)
    short = v >= (1, 21, 2)  # attribute names lost their "generic." part
    attr = (lambda n: f"minecraft:{n}") if short else (lambda n: f"minecraft:generic.{n}")
    speed = {"zombie": 0.23, "skeleton": 0.25, "spider": 0.3, "creeper": 0.25}.get(body.base, 0.25) * body.speed
    attrs = [(attr("max_health"), body.health), (attr("movement_speed"), round(speed, 3)), (attr("attack_damage"), body.damage)]
    if v >= (1, 20, 5):
        attrs.append((attr("scale"), body.size))
        a = ",".join(f'{{id:"{n}",base:{x}}}' for n, x in attrs)
        att = f"attributes:[{a}]"
    else:
        a = ",".join(f'{{Name:"{n}",Base:{x}}}' for n, x in attrs)
        att = f"Attributes:[{a}]"
    name = json.dumps(body.name)
    cname = f"CustomName:{name}" if v >= (1, 21, 5) else f"CustomName:'{name}'"
    hand = ""
    if body.holding:
        cnt = "count:1" if v >= (1, 20, 5) else "Count:1b"
        hand = f',HandItems:[{{id:"{_id(body.holding)}",{cnt}}},{{}}]' if v < (1, 21, 5) else f',equipment:{{mainhand:{{id:"{_id(body.holding)}",count:1}}}}'
    nbt = f"{{{cname},CustomNameVisible:1b,Health:{body.health}f,{att}{hand}{',Glowing:1b' if body.glowing else ''},PersistenceRequired:1b}}"
    ns = "burrow"
    fn = "functions" if _plural(body.version) else "function"
    mid = slug(body.name, "mob")
    return {"pack.mcmeta": mcmeta(body.version, f"Mob: {body.name}", True),
            f"data/{ns}/{fn}/summon_{mid}.mcfunction": f"summon minecraft:{body.base} ~ ~ ~ {nbt}\n".encode(),
            "README.txt": (f"Drop this ZIP into your world's datapacks folder, type /reload, then /function {ns}:summon_{mid}\r\n"
                           f"to make one where you stand (cheats on).\r\n").encode()}


@router.post("/api/mc/mob/java")
def api_mob_java(body: JavaMobIn) -> Response:
    return _zip(java_mob(body), f"{body.name} mob")


# ---------------------------------------------------------------------------------------------- Bedrock add-ons

def _uuid(seed: str) -> str:
    return str(uuid.UUID(hashlib.md5(seed.encode()).hexdigest()))  # same pack name -> same ids (updates replace it)


def _manifest(name: str, kind: str, seed: str, dep: str = "") -> bytes:
    m: dict[str, Any] = {"format_version": 2,
                         "header": {"name": name, "description": "Made with Burrow", "uuid": _uuid(seed + kind),
                                    "version": [1, 0, 0], "min_engine_version": [1, 21, 0]},
                         "modules": [{"type": "data" if kind == "bp" else "resources", "uuid": _uuid(seed + kind + "m"), "version": [1, 0, 0]}]}
    if dep:
        m["dependencies"] = [{"uuid": _uuid(seed + dep), "version": [1, 0, 0]}]
    return json.dumps(m, indent=2).encode()


def _tex16(image_id: str, kind: str, size: int = 16) -> bytes:
    from . import gameart
    im = db.get_image(image_id)
    if not im:
        raise HTTPException(404, "A picture is gone.")
    return gameart.make_texture(config.GALLERY_DIR / im["file"], kind, size, 24)


class BedrockThing(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    kind: str = Field("item", pattern=r"^(item|block|food)$")
    image_id: str
    stack: int = Field(64, ge=1, le=64)
    light: int = Field(0, ge=0, le=15)
    hardness: float = Field(1.5, ge=0, le=50)
    food: int = Field(4, ge=1, le=20)


class BedrockMob(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    image_id: str = ""  # colours for the texture
    shape: str = Field("four_legs", pattern=r"^(four_legs|two_legs|blob)$")
    health: int = Field(20, ge=1, le=1000)
    speed: float = Field(0.25, ge=0.05, le=1)
    hostile: bool = False
    damage: int = Field(3, ge=0, le=100)
    size: float = Field(1.0, ge=0.3, le=4)


class AddonIn(BaseModel):
    name: str = Field("My add-on", min_length=1, max_length=40)
    things: list[BedrockThing] = Field([], max_length=40)
    mobs: list[BedrockMob] = Field([], max_length=10)


BONES = {  # shape -> [(bone, pivot, cube origin, size)]
    "four_legs": [("body", [0, 13, 0], [-5, 7, -8], [10, 8, 16]), ("head", [0, 14, -8], [-4, 12, -14], [8, 8, 6]),
                  ("leg0", [-3, 7, 6], [-5, 0, 4], [4, 7, 4]), ("leg1", [3, 7, 6], [1, 0, 4], [4, 7, 4]),
                  ("leg2", [-3, 7, -6], [-5, 0, -8], [4, 7, 4]), ("leg3", [3, 7, -6], [1, 0, -8], [4, 7, 4])],
    "two_legs": [("body", [0, 24, 0], [-4, 12, -2], [8, 12, 4]), ("head", [0, 24, 0], [-4, 24, -4], [8, 8, 8]),
                 ("rightArm", [-5, 22, 0], [-8, 12, -2], [4, 12, 4]), ("leftArm", [5, 22, 0], [4, 12, -2], [4, 12, 4]),
                 ("rightLeg", [-2, 12, 0], [-4, 0, -2], [4, 12, 4]), ("leftLeg", [2, 12, 0], [0, 0, -2], [4, 12, 4])],
    "blob": [("body", [0, 0, 0], [-6, 0, -6], [12, 10, 12]), ("head", [0, 10, 0], [-3, 10, -3], [6, 4, 6])],
}


def mob_texture(shape: str, image_id: str) -> tuple[Any, list[list[int]]]:
    """A 64×64 texture with each box's faces painted from the picture's colours (lighter on top, darker below), and
    each box's UV corner."""
    from PIL import Image, ImageDraw
    cols = [(150, 120, 90), (120, 95, 70), (180, 150, 120)]
    if image_id:
        im = db.get_image(image_id)
        if im:
            from .design import palette
            with Image.open(config.GALLERY_DIR / im["file"]) as p:
                cols = palette(p, 3)
    tex = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(tex)
    rng = np.random.default_rng(5)
    uvs, x, y, row_h = [], 0, 0, 0
    for k, (_n, _p, _o, (w, h, dd)) in enumerate(BONES[shape]):
        full_w, full_h = 2 * (w + dd), dd + h
        if x + full_w > 64:
            x, y, row_h = 0, y + row_h, 0
        uvs.append([x, y])
        base = np.array(cols[0 if k == 0 else (1 if k == 1 else 2)], float)
        d.rectangle((x, y, x + full_w - 1, y + full_h - 1), fill=tuple(base.astype(int)))
        d.rectangle((x + dd, y, x + dd + 2 * w - 1, y + dd - 1), fill=tuple(np.clip(base * 1.15, 0, 255).astype(int)))
        for _ in range(full_w * full_h // 6):  # a little texture
            px, py = x + int(rng.integers(0, full_w)), y + int(rng.integers(0, full_h))
            tex.putpixel((px, py), tuple(np.clip(base * rng.uniform(0.85, 1.1), 0, 255).astype(int)) + (255,))
        if _n == "head":  # eyes on the front face
            fx, fy = x + dd, y + dd
            for ex in (fx + w // 4, fx + w - w // 4 - 1):
                d.rectangle((ex, fy + h // 3, ex, fy + h // 3 + 1), fill=(20, 20, 20, 255))
        x += full_w
        row_h = max(row_h, full_h)
    return tex, uvs


def bedrock_addon(body: AddonIn) -> dict[str, bytes]:
    ns = slug(body.name, "addon")[:20]
    seed = f"burrow:{ns}"
    bp, rp = "behavior_pack", "resource_pack"
    files: dict[str, bytes] = {f"{bp}/manifest.json": _manifest(f"{body.name} (behaviour)", "bp", seed, "rp"),
                               f"{rp}/manifest.json": _manifest(f"{body.name} (resources)", "rp", seed)}
    item_tex: dict[str, Any] = {}
    terrain: dict[str, Any] = {}
    lang = []
    blocks_json: dict[str, Any] = {}
    for t in body.things:
        tid = slug(t.name, "thing")
        key = f"{ns}_{tid}"
        ident = f"{ns}:{tid}"
        if t.kind in ("item", "food"):
            comps: dict[str, Any] = {"minecraft:icon": {"textures": {"default": key}}, "minecraft:max_stack_size": t.stack,
                                     "minecraft:display_name": {"value": t.name}}
            if t.kind == "food":
                comps.update({"minecraft:food": {"nutrition": t.food, "saturation_modifier": 0.6, "can_always_eat": False},
                              "minecraft:use_animation": "eat", "minecraft:use_modifiers": {"use_duration": 1.6}})
            files[f"{bp}/items/{tid}.json"] = json.dumps({"format_version": "1.21.0", "minecraft:item": {
                "description": {"identifier": ident, "menu_category": {"category": "items"}}, "components": comps}}, indent=2).encode()
            files[f"{rp}/textures/items/{key}.png"] = _tex16(t.image_id, "item")
            item_tex[key] = {"textures": f"textures/items/{key}"}
            lang.append(f"item.{ident}={t.name}")
        else:
            comps = {"minecraft:material_instances": {"*": {"texture": key, "render_method": "opaque"}},
                     "minecraft:destructible_by_mining": {"seconds_to_destroy": t.hardness},
                     "minecraft:geometry": "minecraft:geometry.full_block"}
            if t.light:
                comps["minecraft:light_emission"] = t.light
            files[f"{bp}/blocks/{tid}.json"] = json.dumps({"format_version": "1.21.0", "minecraft:block": {
                "description": {"identifier": ident, "menu_category": {"category": "construction"}}, "components": comps}}, indent=2).encode()
            files[f"{rp}/textures/blocks/{key}.png"] = _tex16(t.image_id, "block")
            terrain[key] = {"textures": f"textures/blocks/{key}"}
            blocks_json[ident] = {"sound": "stone"}
            lang.append(f"tile.{ident}.name={t.name}")
    for m in body.mobs:
        mid = slug(m.name, "mob")
        ident = f"{ns}:{mid}"
        comps = {"minecraft:type_family": {"family": [mid, "mob", "monster" if m.hostile else "animal"]},
                 "minecraft:health": {"value": m.health, "max": m.health}, "minecraft:movement": {"value": m.speed},
                 "minecraft:navigation.walk": {"can_walk": True, "avoid_water": True}, "minecraft:movement.basic": {},
                 "minecraft:jump.static": {}, "minecraft:physics": {}, "minecraft:pushable": {"is_pushable": True},
                 "minecraft:collision_box": {"width": round(0.9 * m.size, 2), "height": round((1.8 if m.shape == "two_legs" else 1.0) * m.size, 2)},
                 "minecraft:scale": {"value": m.size},
                 "minecraft:behavior.float": {"priority": 0}, "minecraft:behavior.random_stroll": {"priority": 6, "speed_multiplier": 1.0},
                 "minecraft:behavior.look_at_player": {"priority": 7, "look_distance": 6},
                 "minecraft:behavior.random_look_around": {"priority": 8}}
        if m.hostile:
            comps.update({"minecraft:attack": {"damage": m.damage},
                          "minecraft:behavior.melee_attack": {"priority": 3, "speed_multiplier": 1.2},
                          "minecraft:behavior.nearest_attackable_target": {"priority": 2, "entity_types": [
                              {"filters": {"test": "is_family", "subject": "other", "value": "player"}, "max_dist": 16}]},
                          "minecraft:behavior.hurt_by_target": {"priority": 1}})
        else:
            comps["minecraft:behavior.panic"] = {"priority": 1, "speed_multiplier": 1.25}
        files[f"{bp}/entities/{mid}.json"] = json.dumps({"format_version": "1.21.0", "minecraft:entity": {
            "description": {"identifier": ident, "is_spawnable": True, "is_summonable": True}, "components": comps}}, indent=2).encode()
        tex, uvs = mob_texture(m.shape, m.image_id)
        files[f"{rp}/textures/entity/{mid}.png"] = _png(tex)
        bones = []
        for (bn, piv, org, size), uv in zip(BONES[m.shape], uvs, strict=True):
            b: dict[str, Any] = {"name": bn, "pivot": piv, "cubes": [{"origin": org, "size": size, "uv": uv}]}
            if bn != "body":
                b["parent"] = "body"
            bones.append(b)
        files[f"{rp}/models/entity/{mid}.geo.json"] = json.dumps({"format_version": "1.12.0", "minecraft:geometry": [{
            "description": {"identifier": f"geometry.{ns}.{mid}", "texture_width": 64, "texture_height": 64,
                            "visible_bounds_width": 3, "visible_bounds_height": 3, "visible_bounds_offset": [0, 1, 0]},
            "bones": bones}]}, indent=2).encode()
        walk = {"four_legs": "animation.quadruped.walk", "two_legs": "animation.humanoid.move", "blob": ""}[m.shape]
        anims = {"look_at_target": "animation.common.look_at_target"}
        scripts: list[Any] = ["look_at_target"]
        if walk:
            anims["move"] = walk
            scripts.append({"move": "query.modified_move_speed"})
        files[f"{rp}/entity/{mid}.entity.json"] = json.dumps({"format_version": "1.10.0", "minecraft:client_entity": {"description": {
            "identifier": ident, "materials": {"default": "entity_alphatest"}, "textures": {"default": f"textures/entity/{mid}"},
            "geometry": {"default": f"geometry.{ns}.{mid}"}, "render_controllers": ["controller.render.default"],
            "animations": anims, "scripts": {"animate": scripts},
            "spawn_egg": {"base_color": "#%02x%02x%02x" % tex.getpixel((1, 1))[:3], "overlay_color": "#222222"}}}}, indent=2).encode()
        lang.append(f"entity.{ident}.name={m.name}")
        lang.append(f"item.spawn_egg.entity.{ident}.name={m.name} Spawn Egg")
    if item_tex:
        files[f"{rp}/textures/item_texture.json"] = json.dumps({"resource_pack_name": ns, "texture_name": "atlas.items", "texture_data": item_tex}, indent=2).encode()
    if terrain:
        files[f"{rp}/textures/terrain_texture.json"] = json.dumps({"resource_pack_name": ns, "texture_name": "atlas.terrain",
                                                                    "padding": 8, "num_mip_levels": 4, "texture_data": terrain}, indent=2).encode()
        files[f"{rp}/blocks.json"] = json.dumps({"format_version": "1.21.0", **blocks_json}, indent=2).encode()
    files[f"{rp}/texts/en_US.lang"] = ("\n".join(lang) + "\n").encode()
    files[f"{rp}/texts/languages.json"] = b'["en_US"]'
    return files


@router.post("/api/mc/bedrock")
def api_bedrock(body: AddonIn) -> Response:
    if not body.things and not body.mobs:
        raise HTTPException(400, "Add at least one item, block or mob.")
    files = bedrock_addon(body)
    return _zip(files, body.name, "mcaddon", "application/octet-stream")


# ---------------------------------------------------------------------------------------------- modpacks (Modrinth)

MODRINTH = "https://api.modrinth.com/v2"
HEADERS = {"User-Agent": "Burrow/1.0 (local app)"}


def _online() -> None:
    from .coding import online_ok
    if not online_ok():
        raise HTTPException(403, "Online checks are off (Settings → Privacy). Turn them on to search Modrinth.")


@router.get("/api/mc/modrinth/search")
async def api_mr_search(q: str = "", loader: str = "fabric", version: str = "1.21.1", kind: str = "mod") -> list[dict[str, Any]]:
    import httpx
    _online()
    facets = json.dumps([[f"categories:{loader}"] if kind == "mod" else [], [f"versions:{version}"], [f"project_type:{kind}"]])
    facets = facets.replace("[], ", "")
    async with httpx.AsyncClient(timeout=20, headers=HEADERS) as c:
        r = await c.get(f"{MODRINTH}/search", params={"query": q[:100], "facets": facets, "limit": 20, "index": "downloads" if not q else "relevance"})
    if r.status_code != 200:
        raise HTTPException(502, "Modrinth didn't answer. Try again in a minute.")
    return [{"id": h["project_id"], "slug": h["slug"], "title": h["title"], "about": h["description"][:200],
             "icon": h.get("icon_url") or "", "downloads": h.get("downloads", 0)} for h in r.json().get("hits", [])]


async def _version_for(c: Any, pid: str, loader: str, version: str) -> dict[str, Any] | None:
    r = await c.get(f"{MODRINTH}/project/{pid}/version", params={"loaders": json.dumps([loader]), "game_versions": json.dumps([version])})
    if r.status_code != 200 or not r.json():
        return None
    vs = r.json()
    return next((v for v in vs if v.get("version_type") == "release"), vs[0])


async def _loader_version(c: Any, loader: str, version: str) -> str:
    if loader == "fabric":
        r = await c.get("https://meta.fabricmc.net/v2/versions/loader")
        return next((x["version"] for x in r.json() if x.get("stable")), r.json()[0]["version"])
    if loader == "quilt":
        r = await c.get("https://meta.quiltmc.org/v3/versions/loader")
        return r.json()[0]["version"]
    if loader == "neoforge":
        r = await c.get("https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge")
        mc = ".".join(version.split(".")[1:])  # 1.21.1 -> 21.1
        vs = [v for v in r.json().get("versions", []) if v.startswith(mc + ".") and "beta" not in v]
        if not vs:
            raise HTTPException(400, f"NeoForge has no release for Minecraft {version} yet.")
        return vs[-1]
    raise HTTPException(400, "Pick Fabric, Quilt or NeoForge.")


class ModpackIn(BaseModel):
    name: str = Field("My modpack", min_length=1, max_length=60)
    loader: str = Field("fabric", pattern=r"^(fabric|quilt|neoforge)$")
    version: str = Field("1.21.1", max_length=12)
    mods: list[str] = Field(..., min_length=1, max_length=150)  # Modrinth project ids or slugs


async def build_mrpack(body: ModpackIn) -> tuple[dict[str, bytes], list[str]]:
    import httpx
    _online()
    files, notes, seen = [], [], set()
    async with httpx.AsyncClient(timeout=30, headers=HEADERS, follow_redirects=True) as c:
        queue = list(body.mods)
        while queue:
            pid = queue.pop(0)
            if pid in seen:
                continue
            seen.add(pid)
            v = await _version_for(c, pid, body.loader, body.version)
            if not v:
                notes.append(f"{pid}: no version for {body.loader} {body.version}, left out.")
                continue
            seen.add(v["project_id"])
            f = next((x for x in v["files"] if x.get("primary")), v["files"][0])
            files.append({"path": f"mods/{f['filename']}", "hashes": {"sha1": f["hashes"]["sha1"], "sha512": f["hashes"]["sha512"]},
                          "downloads": [f["url"]], "fileSize": f["size"]})
            for dep in v.get("dependencies") or []:
                if dep.get("dependency_type") == "required" and dep.get("project_id") and dep["project_id"] not in seen:
                    queue.append(dep["project_id"])
                    notes.append(f"Added {dep['project_id']} (needed by {v['name']}).")
                if dep.get("dependency_type") == "incompatible" and dep.get("project_id") in seen:
                    notes.append(f"Warning: {v['name']} doesn't work with {dep['project_id']}.")
        lv = await _loader_version(c, body.loader, body.version)
    key = {"fabric": "fabric-loader", "quilt": "quilt-loader", "neoforge": "neoforge"}[body.loader]
    index = {"formatVersion": 1, "game": "minecraft", "versionId": "1.0.0", "name": body.name,
             "summary": "Made with Burrow", "files": files, "dependencies": {"minecraft": body.version, key: lv}}
    return {"modrinth.index.json": json.dumps(index, indent=2).encode()}, notes


@router.post("/api/mc/modpack")
async def api_modpack(body: ModpackIn) -> Response:
    files, notes = await build_mrpack(body)
    r = _zip(files, body.name, "mrpack", "application/x-modrinth-modpack+zip")
    r.headers["X-Notes"] = json.dumps(notes[:40])
    return r


# ---------------------------------------------------------------------------------------------- mod page

class ModPageIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    about: str = Field(..., min_length=10, max_length=4000)  # what the mod does, in your words
    project_id: str = ""  # a Code page project: its README and code are read for details
    image_ids: list[str] = Field([], max_length=12)
    icon_id: str = ""
    loader: str = Field("Fabric", max_length=20)
    version: str = Field("1.21.1", max_length=12)


@router.post("/api/mc/modpage")
async def api_modpage(body: ModPageIn) -> Response:
    from PIL import Image, ImageOps
    extra = ""
    if body.project_id:
        try:
            from . import coder
            root = coder.project_root(body.project_id)
            if root.is_dir():
                for name in ("README.md", "src/main/resources/fabric.mod.json", "src/main/resources/META-INF/neoforge.mods.toml"):
                    p = root / name
                    if p.exists():
                        extra += f"\n--- {name} ---\n" + p.read_text("utf-8", "replace")[:3000]
        except Exception:  # noqa: BLE001
            extra = ""
    got = await _ask_json(
        "You write mod pages for Modrinth and CurseForge. Reply with JSON only: {\"summary\": one line under 120 "
        "characters, \"description\": markdown with sections (features, how to use, compatibility, FAQ), "
        "\"tags\": up to 5 of [adventure, cursed, decoration, economy, equipment, food, game-mechanics, library, magic, "
        "management, minigame, mobs, optimization, social, storage, technology, transportation, utility, worldgen], "
        "\"changelog\": short markdown for version 1.0.0}. Be accurate: only claim what the notes say.",
        f"Mod: {body.name}\nLoader: {body.loader}, Minecraft {body.version}\nWhat it does: {body.about}{extra}", 3500)
    files: dict[str, bytes] = {
        "description.md": str(got.get("description", "")).encode(), "summary.txt": str(got.get("summary", "")).encode(),
        "tags.txt": ", ".join(map(str, got.get("tags", []) or [])).encode(), "changelog.md": str(got.get("changelog", "")).encode()}
    if body.icon_id:
        im = db.get_image(body.icon_id)
        if im:
            with Image.open(config.GALLERY_DIR / im["file"]) as p:
                files["icon.png"] = _png(ImageOps.fit(p.convert("RGBA"), (512, 512)))
    for k, iid in enumerate(body.image_ids, 1):
        im = db.get_image(iid)
        if im:
            with Image.open(config.GALLERY_DIR / im["file"]) as p:
                q = p.convert("RGB")
                q.thumbnail((1920, 1080))
                b = io.BytesIO()
                q.save(b, "JPEG", quality=90)
                files[f"gallery/{k:02d}.jpg"] = b.getvalue()
    files["HOW TO PUBLISH.txt"] = (b"Burrow never uploads anything. To publish yourself:\r\n"
                                   b"Modrinth: modrinth.com > Create a project > paste summary.txt and description.md, "
                                   b"pick the tags, upload icon.png, add the pictures under Gallery, then upload your .jar under Versions "
                                   b"with changelog.md.\r\nCurseForge: authors.curseforge.com > Create Project, the same texts and pictures.\r\n")
    return _zip(files, f"{body.name} mod page")


# ---------------------------------------------------------------------------------------------- translate your mod

LANGS = {"de_de": "German", "es_es": "Spanish", "es_mx": "Spanish (Mexico)", "fr_fr": "French", "it_it": "Italian",
         "pt_br": "Portuguese (Brazil)", "pl_pl": "Polish", "nl_nl": "Dutch", "ru_ru": "Russian", "uk_ua": "Ukrainian",
         "tr_tr": "Turkish", "ja_jp": "Japanese", "ko_kr": "Korean", "zh_cn": "Chinese (Simplified)",
         "zh_tw": "Chinese (Traditional)", "sv_se": "Swedish", "cs_cz": "Czech", "hu_hu": "Hungarian", "vi_vn": "Vietnamese",
         "id_id": "Indonesian"}
PLACEHOLDER = re.compile(r"%(\d+\$)?[sd]|%%|§.")


def check_translation(src: str, out: str) -> bool:
    return sorted(PLACEHOLDER.findall(src)) == sorted(PLACEHOLDER.findall(out))


async def translate_lang(entries: dict[str, str], lang: str) -> tuple[dict[str, str], int]:
    from .everyday import ask
    out, kept = {}, 0
    keys = list(entries)
    for i in range(0, len(keys), 40):
        part = {k: entries[k] for k in keys[i:i + 40]}
        numbered = "\n".join(f"{n + 1}. {v}" for n, v in enumerate(part.values()))
        reply = await ask(f"You translate Minecraft mod text into {LANGS.get(lang, lang)}, the way Minecraft's own "
                          "translation does. Keep %s, %1$s, %d and § codes exactly. Short and natural. Reply with the same "
                          "numbered lines and nothing else.", numbered, None, 4000, 0.2)
        got = {int(m.group(1)): m.group(2).strip() for m in re.finditer(r"^\s*(\d+)[.)]\s*(.+)$", reply, re.M)}
        for n, (k, v) in enumerate(part.items()):
            t = got.get(n + 1, "")
            if t and check_translation(v, t):
                out[k] = t
            else:
                out[k] = v  # kept in English rather than broken
                kept += 1
    return out, kept


class TranslateIn(BaseModel):
    lang_json: str = Field(..., min_length=2, max_length=400000)  # the en_us.json contents
    languages: list[str] = Field(..., min_length=1, max_length=20)
    bedrock: bool = False


@router.post("/api/mc/translate")
async def api_translate(body: TranslateIn) -> Response:
    try:
        entries = json.loads(body.lang_json)
        assert isinstance(entries, dict)
        entries = {str(k): str(v) for k, v in entries.items()}
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "That isn't a Minecraft language file (en_us.json).") from None
    files, notes = {}, []
    for lang in body.languages:
        if lang not in LANGS:
            continue
        out, kept = await translate_lang(entries, lang)
        files[f"{lang}.json"] = json.dumps(out, ensure_ascii=False, indent=2).encode("utf-8")
        if body.bedrock:
            files[f"bedrock/{lang[:3]}{lang[3:].upper()}.lang"] = ("\n".join(f"{k}={v}" for k, v in out.items()) + "\n").encode("utf-8")
        if kept:
            notes.append(f"{LANGS[lang]}: {kept} lines kept in English (the translation broke a %s code).")
    files["README.txt"] = ("Put the .json files next to en_us.json in src/main/resources/assets/<modid>/lang/.\r\n"
                           + "\r\n".join(notes) + "\r\n").encode()
    return _zip(files, "translations")
