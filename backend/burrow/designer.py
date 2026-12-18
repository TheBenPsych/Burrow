"""v0.87.0 Pixel Designer: Minecraft textures, 3D block models and whole buildings, designed by talking.

How it works:
- Two models work together. The picture model makes a first draft (good shapes and colours): for a texture that
  draft becomes the starting pixels, and for a 3D model or a building it's a reference picture. Then the chat model
  edits the real thing with drawing tools (pixels, fills, outlines, shading, boxes, walls, roofs...). If the chat
  model can see pictures, Burrow shows it how the result looks after every change and it fixes what's wrong
  ("look and fix", a few rounds). Studies of chat models drawing pixel art found this loop is what makes them good.
- Chat only: when the PC can't run the picture model as well, or there is none, the chat model designs everything
  by itself.
- Memory check (check()): before a design starts, Burrow works out whether the chat model and the picture model can
  each fit on this PC's graphics card (they take turns: one at a time, swapped automatically), and whether there is
  enough normal RAM to swap between them without Windows running out. If not, it designs with the chat model alone
  and says why. Nothing here is fixed to one graphics card: every number comes from the PC it runs on.
- Pixel-art add-ons: a small pixel-art LoRA for the picture model's family is suggested (and used once installed).
- Results: a texture as a PNG (or straight into Game art, for the pixel editor and mods), a 3D block model as a
  resource pack or mod files, and a building as a data pack you place with one command.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter()

DIR = config.DATA_DIR / "designer"
KINDS = ("texture", "model", "build")
MAX_BUILD = 64  # blocks along each side of a building
LO, HI = -16, MAX_BUILD + 15  # room for overhangs past the 0..63 box (the command file places blocks relative to you)
MAX_BLOCKS = 60000
MAX_ELEMENTS = 64  # cuboids in one 3D block model
UNDO = 15
ROUNDS_DEFAULT = 3  # one drawing round, then up to two look-and-fix rounds
# Picture model drafts per texture (the chat model picks the better one when it can see)
DRAFTS = 2

# Recommended pixel-art add-ons (keys in recommendations.json), by the picture model's family tree.
PIXEL_LORAS = {"illustrious": "pixel-ill", "sdxl": "pixel-xl", "pony": "pixel-xl"}
PIXEL_WORDS = re.compile(r"pixel", re.I)
# A general picture model to suggest when there's none: an anime model draws clean, flat shapes for pixel art.
IMAGE_SUGGESTION = "wai-illustrious"

TEXTURE_TAGS = {
    "block": "seamless tileable texture, flat square tile seen straight on, pixel art, minecraft block texture, even "
             "lighting, fills the whole picture, no border",
    "item": "single minecraft item icon, pixel art, one object in the middle, flat colours, bold shapes, dark outline, "
            "plain white background, no shadow",
}
REF_TAGS = {
    "model": "a single object, simple blocky shapes, front three-quarter view, plain white background, game asset, "
             "pixel art style, flat colours",
    "build": "minecraft build, isometric view, made of blocks, whole building in view, plain background, daylight",
}
NEG = "text, watermark, signature, frame, border, blurry, photo, hands, person"

# ---------------------------------------------------------------------------------------------- blocks for buildings

# Full blocks Burrow can place and their average colour (for the preview). Unknown names are swapped for stone and
# the chat model is told, because one wrong name stops the whole command file from loading in Minecraft.
BUILD_COLORS: dict[str, tuple[int, int, int]] = {
    "glass": (175, 213, 219), "white_stained_glass": (226, 232, 232), "light_blue_stained_glass": (102, 153, 216),
    "oak_log": (109, 85, 50), "spruce_log": (58, 37, 16), "birch_log": (216, 215, 210), "dark_oak_log": (60, 46, 26),
    "jungle_log": (85, 67, 25), "acacia_log": (103, 96, 86), "cherry_log": (54, 33, 44), "mangrove_log": (84, 66, 36),
    "stripped_oak_log": (177, 144, 86), "stripped_spruce_log": (116, 90, 52), "stripped_dark_oak_log": (96, 76, 49),
    "oak_wood": (109, 85, 50), "spruce_wood": (58, 37, 16),
    "stone_bricks": (122, 121, 122), "mossy_stone_bricks": (115, 121, 105), "cracked_stone_bricks": (118, 117, 118),
    "chiseled_stone_bricks": (119, 118, 119), "bricks": (150, 97, 83), "mud_bricks": (137, 103, 79),
    "deepslate_bricks": (70, 70, 71), "deepslate_tiles": (54, 54, 55), "polished_deepslate": (72, 72, 73),
    "cobbled_deepslate": (77, 77, 80), "andesite": (136, 136, 137), "polished_andesite": (132, 134, 133),
    "granite": (149, 103, 85), "polished_granite": (154, 106, 89), "diorite": (188, 188, 188),
    "polished_diorite": (192, 193, 194), "smooth_stone": (158, 158, 158), "mossy_cobblestone": (110, 118, 94),
    "smooth_sandstone": (223, 214, 170), "cut_sandstone": (217, 206, 159), "chiseled_sandstone": (216, 203, 155),
    "red_sandstone": (186, 99, 29), "smooth_red_sandstone": (181, 97, 31), "nether_bricks": (44, 21, 26),
    "red_nether_bricks": (69, 7, 9), "end_stone_bricks": (218, 224, 162), "purpur_block": (169, 125, 169),
    "quartz_bricks": (234, 229, 221), "smooth_quartz": (235, 229, 222), "quartz_pillar": (235, 230, 224),
    "calcite": (223, 224, 220), "tuff": (108, 109, 102), "tuff_bricks": (98, 103, 95), "polished_tuff": (97, 104, 99),
    "polished_blackstone": (53, 48, 56), "polished_blackstone_bricks": (48, 42, 49), "obsidian": (15, 10, 24),
    "mangrove_planks": (117, 54, 48), "cherry_planks": (226, 178, 172), "bamboo_planks": (193, 173, 80),
    "acacia_planks": (168, 90, 50), "jungle_planks": (160, 115, 80), "crimson_planks": (101, 48, 70),
    "warped_planks": (43, 104, 99), "pale_oak_planks": (227, 217, 216),
    "oak_leaves": (60, 120, 30), "spruce_leaves": (50, 90, 50), "birch_leaves": (110, 150, 70),
    "cherry_leaves": (229, 172, 194), "azalea_leaves": (90, 117, 44),
    "dirt": (134, 96, 67), "grass_block": (95, 159, 53), "coarse_dirt": (119, 85, 59), "podzol": (91, 63, 24),
    "rooted_dirt": (144, 103, 76), "mud": (60, 57, 60), "packed_mud": (142, 106, 79), "sand": (219, 207, 163),
    "red_sand": (190, 102, 33), "gravel": (131, 127, 126), "clay": (160, 166, 179), "dirt_path": (148, 122, 65),
    "hay_block": (166, 136, 38), "bookshelf": (117, 94, 59), "glowstone": (171, 131, 84), "sea_lantern": (172, 199, 190),
    "shroomlight": (240, 146, 70), "ochre_froglight": (250, 245, 206), "copper_block": (192, 107, 79),
    "cut_copper": (191, 106, 80), "exposed_copper": (161, 125, 103), "weathered_copper": (108, 153, 110),
    "oxidized_copper": (82, 162, 132), "waxed_copper_block": (192, 107, 79), "iron_bars": (136, 139, 135),
    "chain": (60, 64, 75), "lantern": (106, 91, 83), "pumpkin": (198, 118, 24), "melon": (111, 145, 30),
    "barrel": (134, 100, 58), "crafting_table": (120, 73, 42), "furnace": (110, 109, 109), "chest": (162, 120, 46),
    "white_glazed_terracotta": (188, 212, 202), "dried_kelp_block": (50, 58, 38), "bone_block": (229, 225, 207),
    "ice": (145, 183, 253), "packed_ice": (141, 180, 250), "blue_ice": (116, 167, 253), "snow_block": (249, 254, 254),
    "water": (63, 118, 228), "lava": (207, 92, 20),
}
SEE_THROUGH = {"glass", "white_stained_glass", "light_blue_stained_glass", "iron_bars", "chain", "lantern", "water",
               "ice", "oak_leaves", "spruce_leaves", "birch_leaves", "cherry_leaves", "azalea_leaves"}
SHAPES = ("_stairs", "_slab", "_fence", "_wall", "_fence_gate", "_pane", "_trapdoor")
# Which states a shape may carry (anything else is dropped: a wrong state stops the command file loading)
STATES = {"_stairs": {"facing": ("north", "south", "east", "west"), "half": ("top", "bottom")},
          "_slab": {"type": ("top", "bottom", "double")},
          "_trapdoor": {"facing": ("north", "south", "east", "west"), "half": ("top", "bottom"),
                        "open": ("true", "false")},
          "_fence_gate": {"facing": ("north", "south", "east", "west")},
          "axis": {"axis": ("x", "y", "z")}}
# Shapes of materials whose plain block has another name
SHAPE_BASE = {"stone_brick": "stone_bricks", "mossy_stone_brick": "mossy_stone_bricks", "brick": "bricks",
              "mud_brick": "mud_bricks", "deepslate_brick": "deepslate_bricks", "deepslate_tile": "deepslate_tiles",
              "nether_brick": "nether_bricks", "red_nether_brick": "red_nether_bricks", "quartz": "quartz_block",
              "end_stone_brick": "end_stone_bricks", "purpur": "purpur_block", "tuff_brick": "tuff_bricks",
              "polished_blackstone_brick": "polished_blackstone_bricks", "glass": "glass", "prismarine_brick": "prismarine"}


def block_colors() -> dict[str, tuple[int, int, int]]:
    from . import mc
    return {**mc.BLOCKS, **BUILD_COLORS}


def _shape_base(name: str) -> tuple[str, str] | None:
    """"oak_stairs" → ("oak_stairs" shape "_stairs", base colour block "oak_planks")."""
    colors = block_colors()
    for sfx in SHAPES:
        if name.endswith(sfx):
            stem = name[: -len(sfx)]
            for cand in (SHAPE_BASE.get(stem, ""), stem, stem + "s", stem + "_planks", stem + "_block"):
                if cand and cand in colors:
                    return sfx, cand
    return None


def clean_block(raw: str) -> tuple[str, str | None]:
    """A block name from the chat model → (safe Minecraft block with only valid states, a note when it was changed)."""
    s = str(raw or "").strip().lower().replace("minecraft:", "").replace(" ", "_")
    m = re.fullmatch(r"([a-z0-9_]+)(?:\[([a-z0-9_=,]*)\])?", s)
    if not m:
        return "stone", f"'{raw}' isn't a block name"
    name, state = m.group(1), m.group(2) or ""
    colors = block_colors()
    allowed: dict[str, tuple[str, ...]] = {}
    if name in colors:
        if re.search(r"_(log|wood|pillar)$|^(hay_block|bone_block|basalt|chain)$", name):
            allowed = STATES["axis"]
    else:
        shaped = _shape_base(name)
        if not shaped:
            return "stone", f"'{name}' isn't a block Burrow knows, so it became stone"
        allowed = STATES.get(shaped[0], {})
    keep = []
    for part in [p for p in state.split(",") if p]:
        k, _, v = part.partition("=")
        if k in allowed and v in allowed[k]:
            keep.append(f"{k}={v}")
    return (f"{name}[{','.join(keep)}]" if keep else name), None


def block_color(block: str) -> tuple[int, int, int]:
    name = block.split("[", 1)[0]
    colors = block_colors()
    if name in colors:
        return colors[name]
    shaped = _shape_base(name)
    return colors[shaped[1]] if shaped else (125, 125, 125)


# ---------------------------------------------------------------------------------------------- colours

def hex_color(v: Any) -> tuple[int, int, int, int] | None:
    """"#a1b2c3" / "a1b2c3" / "#abc" / [r, g, b] → RGBA; None/"none"/"clear" → None (see-through)."""
    if v is None:
        return None
    if isinstance(v, (list, tuple)) and len(v) >= 3:
        return (int(v[0]) & 255, int(v[1]) & 255, int(v[2]) & 255, 255)
    s = str(v).strip().lower()
    if s in ("", "none", "clear", "transparent", "null", "."):
        return None
    s = s.lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if not re.fullmatch(r"[0-9a-f]{6}", s):
        raise ValueError(f"'{v}' isn't a colour like #8a5a2b")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), 255)


def to_hex(c: tuple[int, ...] | None) -> str:
    return "none" if c is None else "#%02x%02x%02x" % tuple(c[:3])


def shade(c: tuple[int, ...], f: float) -> tuple[int, int, int, int]:
    """Lighter (f > 1) or darker (f < 1) version of a colour."""
    if f >= 1:
        return tuple(min(255, int(x + (255 - x) * (f - 1))) for x in c[:3]) + (255,)  # type: ignore[return-value]
    return tuple(max(0, int(x * f)) for x in c[:3]) + (255,)  # type: ignore[return-value]


# ---------------------------------------------------------------------------------------------- texture canvas

Grid = list[list[Any]]


def blank(size: int) -> Grid:
    return [[None] * size for _ in range(size)]


def grid_from_png(data: bytes, size: int) -> Grid:
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        rgba = im.convert("RGBA").resize((size, size), Image.NEAREST)
    px = rgba.load()
    return [[(px[x, y][0], px[x, y][1], px[x, y][2], 255) if px[x, y][3] >= 128 else None for x in range(size)]
            for y in range(size)]


def grid_png(g: Grid, scale: int = 1) -> bytes:
    from PIL import Image
    n = len(g)
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    for y, row in enumerate(g):
        for x, c in enumerate(row):
            if c is not None:
                im.putpixel((x, y), tuple(c))
    if scale > 1:
        im = im.resize((n * scale, n * scale), Image.NEAREST)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def _inside(g: Grid, x: int, y: int) -> bool:
    return 0 <= y < len(g) and 0 <= x < len(g)


def _edges(g: Grid) -> list[tuple[int, int, set[str]]]:
    """Opaque pixels next to see-through ones (or the canvas edge), with which sides are open."""
    out = []
    for y, row in enumerate(g):
        for x, c in enumerate(row):
            if c is None:
                continue
            sides = {s for s, (dx, dy) in {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}.items()
                     if not _inside(g, x + dx, y + dy) or g[y + dy][x + dx] is None}
            if sides:
                out.append((x, y, sides))
    return out


def apply_texture_op(g: Grid, op: dict[str, Any], seed: int = 0) -> None:
    """One drawing step on a texture. Raises ValueError with a plain reason when the step makes no sense."""
    import random
    kind = str(op.get("op", "")).lower()
    n = len(g)

    def c_of(key: str = "c") -> Any:
        return hex_color(op.get(key, op.get("color")))

    def put(x: int, y: int, c: Any) -> None:
        if _inside(g, x, y):
            g[y][x] = c

    if kind == "rows":  # the main way to draw: rows of letters and a key of colours
        key = {str(k)[:1]: hex_color(v) for k, v in (op.get("key") or {}).items()}
        ox, oy = int(op.get("x", 0)), int(op.get("y", 0))
        rows = op.get("rows") or []
        if not isinstance(rows, list) or not rows:
            raise ValueError("rows needs a list of strings")
        for dy, row in enumerate(rows[: n]):
            for dx, ch in enumerate(str(row)[: n]):
                if ch in key:
                    put(ox + dx, oy + dy, key[ch])
                elif ch in ".":
                    put(ox + dx, oy + dy, None)
                # any other character (like a space or "_") leaves that pixel as it is
    elif kind in ("px", "pixel", "pixels"):
        c = c_of()
        pts = op.get("pts") or [[op.get("x"), op.get("y")]]
        for p in pts:
            put(int(p[0]), int(p[1]), c)
    elif kind == "rect":
        c = c_of()
        x, y, w, h = int(op["x"]), int(op["y"]), int(op.get("w", 1)), int(op.get("h", 1))
        filled = op.get("filled", True)
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                if filled or yy in (y, y + h - 1) or xx in (x, x + w - 1):
                    put(xx, yy, c)
    elif kind == "line":
        c = c_of()
        x1, y1, x2, y2 = int(op["x1"]), int(op["y1"]), int(op["x2"]), int(op["y2"])
        steps = max(abs(x2 - x1), abs(y2 - y1), 1)
        for i in range(steps + 1):
            put(round(x1 + (x2 - x1) * i / steps), round(y1 + (y2 - y1) * i / steps), c)
    elif kind == "fill":  # flood fill the area of one colour
        c = c_of()
        x, y = int(op["x"]), int(op["y"])
        if not _inside(g, x, y):
            raise ValueError("fill starts outside the canvas")
        target = g[y][x]
        if target == c:
            return
        stack = [(x, y)]
        while stack:
            px, py = stack.pop()
            if _inside(g, px, py) and g[py][px] == target:
                g[py][px] = c
                stack += [(px + 1, py), (px - 1, py), (px, py + 1), (px, py - 1)]
    elif kind in ("clear", "erase"):
        if "x" in op:
            for yy in range(int(op["y"]), int(op["y"]) + int(op.get("h", 1))):
                for xx in range(int(op["x"]), int(op["x"]) + int(op.get("w", 1))):
                    put(xx, yy, None)
        else:
            for row in g:
                row[:] = [None] * n
    elif kind == "outline":  # the edge of the shape in a darker colour (Minecraft items have one)
        fixed = c_of() if op.get("c", op.get("color")) else None
        for x, y, _ in _edges(g):
            g[y][x] = fixed or shade(g[y][x], 0.55)
    elif kind == "shade":  # light from the top-left: lighter top/left edges, darker bottom/right edges
        amt = max(0.05, min(float(op.get("amount", 0.25)), 0.6))
        for x, y, sides in _edges(g):
            if sides & {"up", "left"}:
                g[y][x] = shade(g[y][x], 1 + amt)
            elif sides & {"down", "right"}:
                g[y][x] = shade(g[y][x], 1 - amt)
    elif kind == "recolor":
        a, b = hex_color(op.get("from")), hex_color(op.get("to"))
        tol = int(op.get("tolerance", 24))
        for y in range(n):
            for x in range(n):
                c = g[y][x]
                if c is not None and a is not None and sum(abs(c[i] - a[i]) for i in range(3)) <= tol * 3:
                    g[y][x] = b
                elif c is None and a is None:
                    g[y][x] = b
    elif kind == "mirror":  # copy the left half onto the right (or top onto bottom)
        if str(op.get("axis", "x")) == "y":
            for y in range(n // 2):
                g[n - 1 - y] = list(g[y])
        else:
            for row in g:
                for x in range(n // 2):
                    row[n - 1 - x] = row[x]
    elif kind == "noise":  # small light/dark speckles, like stone or dirt
        rnd = random.Random(int(op.get("seed", seed)))
        amt = max(0.02, min(float(op.get("amount", 0.12)), 0.4))
        for y in range(n):
            for x in range(n):
                if g[y][x] is not None and rnd.random() < float(op.get("chance", 0.35)):
                    g[y][x] = shade(g[y][x], 1 + amt if rnd.random() < 0.5 else 1 - amt)
    elif kind == "palette":  # limit the colours, like a hand-made texture
        limit_colors(g, int(op.get("n", 16)))
    elif kind == "shift":
        dx, dy = int(op.get("dx", 0)), int(op.get("dy", 0))
        old = [list(r) for r in g]
        for y in range(n):
            for x in range(n):
                sx, sy = x - dx, y - dy
                g[y][x] = old[sy % n][sx % n] if op.get("wrap") else (old[sy][sx] if _inside(old, sx, sy) else None)
    elif kind == "material":  # v1.0.3: a real Minecraft-style base (dirt, stone, planks, grass_side...) to build on
        from . import materials
        name = str(op.get("name") or op.get("material") or "").lower()
        tint = c_of() if op.get("c", op.get("color")) else None
        made = materials.make(name, n, int(op.get("seed", seed + 1)), tint)
        for y in range(n):
            g[y][:] = made[y]
    else:
        raise ValueError(f"'{kind}' isn't a texture step")


def limit_colors(g: Grid, k: int) -> None:
    from PIL import Image
    n = len(g)
    pts = [(x, y) for y in range(n) for x in range(n) if g[y][x] is not None]
    if not pts:
        return
    strip = Image.new("RGB", (len(pts), 1))
    strip.putdata([tuple(g[y][x][:3]) for x, y in pts])
    q = strip.quantize(colors=max(2, min(k, 64)), method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    for i, (x, y) in enumerate(pts):
        g[y][x] = tuple(q.getpixel((i, 0))) + (255,)


LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def texture_text(g: Grid) -> str:
    """The texture as rows of letters plus a colour key, so the chat model can read it exactly."""
    key: dict[tuple[int, ...], str] = {}
    rows = []
    for row in g:
        line = ""
        for c in row:
            if c is None:
                line += "."
                continue
            k = tuple(c[:3])
            if k not in key:
                if len(key) >= len(LETTERS):  # too many colours to list: use the nearest listed one
                    near = min(key, key=lambda q: sum(abs(q[i] - k[i]) for i in range(3)))
                    line += key[near]
                    continue
                key[k] = LETTERS[len(key)]
            line += key[k]
        rows.append(line)
    return json.dumps({"rows": rows, "key": {v: to_hex(k) for k, v in key.items()}, ".": "see-through"})


def texture_checks(g: Grid, tex_kind: str) -> list[str]:
    """Plain problems Burrow can spot by itself, given to the chat model to fix."""
    n = len(g)
    notes = []
    opaque = sum(1 for row in g for c in row if c is not None)
    colors = {tuple(c[:3]) for row in g for c in row if c is not None}
    if not opaque:
        return ["The canvas is empty."]
    if tex_kind == "block":
        if opaque < n * n:
            notes.append(f"{n * n - opaque} pixels are see-through, but a block texture must fill every pixel.")
        def diff(a: Any, b: Any) -> int:
            return 0 if a is None or b is None else sum(abs(a[i] - b[i]) for i in range(3))
        lr = sum(diff(g[y][0], g[y][n - 1]) for y in range(n)) / n
        tb = sum(diff(g[0][x], g[n - 1][x]) for x in range(n)) / n
        if max(lr, tb) > 150:
            notes.append("The left/right or top/bottom edges are very different colours, so a seam will show when "
                         "blocks sit next to each other.")
    else:
        if any(g[0][x] is not None or g[n - 1][x] is not None for x in range(n)) and opaque > n * n * 0.85:
            notes.append("The item fills almost the whole square; Minecraft items are a shape on a see-through "
                         "background.")
        lone = sum(1 for y in range(n) for x in range(n) if g[y][x] is not None and all(
            not _inside(g, x + dx, y + dy) or g[y + dy][x + dx] is None for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))))
        if lone >= 3:
            notes.append(f"{lone} single pixels float on their own; remove or connect them.")
    if len(colors) > (24 if n <= 16 else 40):
        notes.append(f"It uses {len(colors)} colours; Minecraft textures look best with about 6 to 16.")
    return notes


# ---------------------------------------------------------------------------------------------- buildings (voxels)

Voxels = dict[tuple[int, int, int], str]


def _box(x1: int, y1: int, z1: int, x2: int, y2: int, z2: int) -> tuple[range, range, range]:
    lo = [max(LO, min(a, b)) for a, b in ((x1, x2), (y1, y2), (z1, z2))]
    hi = [min(HI, max(a, b)) for a, b in ((x1, x2), (y1, y2), (z1, z2))]
    return range(lo[0], hi[0] + 1), range(lo[1], hi[1] + 1), range(lo[2], hi[2] + 1)


def apply_build_op(v: Voxels, op: dict[str, Any], notes: list[str]) -> None:
    """One building step. X = east, Y = up, Z = south; the build starts at 0,0,0 and fits in 64 blocks each way."""
    kind = str(op.get("op", "")).lower()

    def blk(key: str = "block") -> str | None:
        raw = op.get(key, op.get("b"))
        if raw in (None, "air", "minecraft:air", "none"):
            return None
        name, note = clean_block(str(raw))
        if note and note not in notes:
            notes.append(note)
        return name

    def put(x: int, y: int, z: int, b: str | None) -> None:
        if not (LO <= x <= HI and LO <= y <= HI and LO <= z <= HI):
            return
        if b is None:
            v.pop((x, y, z), None)
        else:
            v[(x, y, z)] = b

    def n(key: str, default: int = 0) -> int:
        return int(op.get(key, default))

    if kind in ("box", "clear"):
        b = None if kind == "clear" else blk()
        xs, ys, zs = _box(n("x1"), n("y1"), n("z1"), n("x2"), n("y2"), n("z2"))
        hollow = bool(op.get("hollow"))
        for x in xs:
            for y in ys:
                for z in zs:
                    if not hollow or x in (xs[0], xs[-1]) or y in (ys[0], ys[-1]) or z in (zs[0], zs[-1]):
                        put(x, y, z, b)
    elif kind == "walls":  # four walls, no floor or roof
        b = blk()
        xs, ys, zs = _box(n("x1"), n("y1"), n("z1"), n("x2"), n("y2"), n("z2"))
        for x in xs:
            for y in ys:
                for z in zs:
                    if x in (xs[0], xs[-1]) or z in (zs[0], zs[-1]):
                        put(x, y, z, b)
    elif kind == "floor":
        b = blk()
        xs, _, zs = _box(n("x1"), 0, n("z1"), n("x2"), 0, n("z2"))
        for x in xs:
            for z in zs:
                put(x, n("y"), z, b)
    elif kind in ("place", "block"):
        b = blk()
        for p in op.get("pts") or [[op.get("x"), op.get("y"), op.get("z")]]:
            put(int(p[0]), int(p[1]), int(p[2]), b)
    elif kind == "line":
        b = blk()
        a = [n("x1"), n("y1"), n("z1")]
        c = [n("x2"), n("y2"), n("z2")]
        steps = max(abs(c[i] - a[i]) for i in range(3)) or 1
        for i in range(steps + 1):
            put(*(round(a[k] + (c[k] - a[k]) * i / steps) for k in range(3)), b)  # type: ignore[call-arg]
    elif kind == "roof":  # stepped roof over a rectangle: gable (two slopes), pyramid (four) or flat
        b = blk()
        x1, x2 = sorted((n("x1"), n("x2")))
        z1, z2 = sorted((n("z1"), n("z2")))
        y = n("y")
        style = str(op.get("style", "gable"))
        if style == "flat":
            apply_build_op(v, {"op": "floor", "x1": x1, "z1": z1, "x2": x2, "z2": z2, "y": y, "block": op.get("block")}, notes)
            return
        along_x = str(op.get("axis", "x" if (x2 - x1) >= (z2 - z1) else "z")) == "x"
        level = 0
        while x1 <= x2 and z1 <= z2 and level < MAX_BUILD:
            for x in range(x1, x2 + 1):
                for z in range(z1, z2 + 1):
                    edge = (z in (z1, z2)) if along_x else (x in (x1, x2))
                    if style == "pyramid":
                        edge = x in (x1, x2) or z in (z1, z2)
                    if edge or (x1 == x2 or z1 == z2):
                        put(x, y + level, z, b)
            if style == "pyramid":
                x1, x2, z1, z2 = x1 + 1, x2 - 1, z1 + 1, z2 - 1
            elif along_x:
                z1, z2 = z1 + 1, z2 - 1
            else:
                x1, x2 = x1 + 1, x2 - 1
            level += 1
    elif kind == "cylinder":  # towers
        b = blk()
        cx, cz, r = n("cx"), n("cz"), max(1, n("r", 3))
        hollow = bool(op.get("hollow", True))
        for y in range(n("y1"), n("y2") + 1):
            for x in range(cx - r, cx + r + 1):
                for z in range(cz - r, cz + r + 1):
                    d = ((x - cx) ** 2 + (z - cz) ** 2) ** 0.5
                    if d <= r + 0.35 and (not hollow or d >= r - 0.65):
                        put(x, y, z, b)
    elif kind == "layers":  # rows of letters per level, bottom level first
        key = {str(k)[:1]: v2 for k, v2 in (op.get("key") or {}).items()}
        ox, oy, oz = n("x"), n("y"), n("z")
        for dy, layer in enumerate(op.get("layers") or []):
            for dz, row in enumerate(layer or []):
                for dx, ch in enumerate(str(row)):
                    if ch == "." or (ch in key and str(key[ch]).replace("minecraft:", "") in ("air", "none")):
                        put(ox + dx, oy + dy, oz + dz, None)
                    elif ch in key:
                        name, note = clean_block(str(key[ch]))
                        if note and note not in notes:
                            notes.append(note)
                        put(ox + dx, oy + dy, oz + dz, name)
    elif kind == "mirror":  # copy one half onto the other, across x = at (or z = at)
        axis = str(op.get("axis", "x"))
        at = float(op.get("at", 0))
        for (x, y, z), b in list(v.items()):
            if axis == "x" and x < at:
                put(int(round(2 * at - x)), y, z, b)
            elif axis == "z" and z < at:
                put(x, y, int(round(2 * at - z)), b)
    elif kind == "replace":
        a, _ = clean_block(str(op.get("from", "")))
        b = blk("to")
        for k, cur in list(v.items()):
            if cur.split("[")[0] == a.split("[")[0]:
                put(*k, b)
    elif kind == "wipe":
        v.clear()
    else:
        raise ValueError(f"'{kind}' isn't a building step")
    if len(v) > MAX_BLOCKS:
        raise ValueError(f"That's more than {MAX_BLOCKS} blocks; keep the build smaller.")


def build_text(v: Voxels) -> str:
    """A short description of the building for the chat model (size, blocks used, each level's outline)."""
    if not v:
        return "Nothing is built yet."
    xs = [k[0] for k in v]
    ys = [k[1] for k in v]
    zs = [k[2] for k in v]
    counts: dict[str, int] = {}
    for b in v.values():
        counts[b] = counts.get(b, 0) + 1
    out = [f"Size: x {min(xs)}..{max(xs)}, y {min(ys)}..{max(ys)}, z {min(zs)}..{max(zs)}; {len(v)} blocks.",
           "Blocks: " + ", ".join(f"{b} {c}" for b, c in sorted(counts.items(), key=lambda t: -t[1])[:20])]
    if (max(xs) - min(xs)) <= 24 and (max(zs) - min(zs)) <= 24:  # small enough to list every level
        letters: dict[str, str] = {}
        for y in range(min(ys), max(ys) + 1):
            rows = []
            for z in range(min(zs), max(zs) + 1):
                row = ""
                for x in range(min(xs), max(xs) + 1):
                    b = v.get((x, y, z))
                    if b is None:
                        row += "."
                        continue
                    if b not in letters:
                        letters[b] = LETTERS[len(letters) % len(LETTERS)]
                    row += letters[b]
                rows.append(row)
            out.append(f"Level y={y} (rows go north to south, x from {min(xs)}): " + " / ".join(rows))
        out.append("Key: " + ", ".join(f"{l}={b}" for b, l in letters.items()))
    return "\n".join(out)


def build_checks(v: Voxels, notes: list[str]) -> list[str]:
    out = list(notes)
    if not v:
        return ["Nothing is built yet."]
    ys = [k[1] for k in v]
    if min(ys) > 0:
        out.append(f"The lowest block is at y={min(ys)}, so the build floats; start it at y=0.")
    return out


# ---------------------------------------------------------------------------------------------- 3D block models

def apply_model_op(els: list[dict[str, Any]], op: dict[str, Any]) -> None:
    """One step on a Minecraft block model: boxes (cuboids) measured in sixteenths of a block, from -16 to 32."""
    kind = str(op.get("op", "")).lower()

    def vec(key: str) -> list[float]:
        val = op.get(key)
        if not isinstance(val, (list, tuple)) or len(val) != 3:
            raise ValueError(f"{key} needs three numbers [x, y, z]")
        return [max(-16.0, min(32.0, round(float(x) * 4) / 4)) for x in val]

    def find() -> int:
        name = str(op.get("name", ""))
        for i, e in enumerate(els):
            if name and e.get("name") == name:
                return i
        if "index" in op and 0 <= int(op["index"]) < len(els):
            return int(op["index"])
        raise ValueError(f"no box called '{name}'")

    if kind in ("cube", "box", "add"):
        a, b = vec("from"), vec("to")
        lo = [min(a[i], b[i]) for i in range(3)]
        hi = [max(a[i], b[i]) for i in range(3)]
        if any(hi[i] - lo[i] <= 0 for i in range(3)):
            raise ValueError("a box needs some size on every side")
        if len(els) >= MAX_ELEMENTS:
            raise ValueError(f"a block model can hold at most {MAX_ELEMENTS} boxes")
        c = hex_color(op.get("c", op.get("color", "#888888"))) or (136, 136, 136, 255)
        el = {"name": str(op.get("name") or f"box{len(els) + 1}")[:32], "from": lo, "to": hi, "c": to_hex(c),
              "skin": bool(op.get("skin"))}
        top = op.get("top")
        if top:
            el["top"] = to_hex(hex_color(top))
        els.append(el)
    elif kind in ("remove", "delete"):
        els.pop(find())
    elif kind in ("color", "recolor"):
        e = els[find()]
        e["c"] = to_hex(hex_color(op.get("c", op.get("color"))))
        if op.get("top"):
            e["top"] = to_hex(hex_color(op["top"]))
    elif kind == "move":
        e = els[find()]
        d = vec("by")
        e["from"] = [e["from"][i] + d[i] for i in range(3)]
        e["to"] = [e["to"][i] + d[i] for i in range(3)]
    elif kind == "resize":
        e = els[find()]
        e["from"], e["to"] = vec("from"), vec("to")
    elif kind == "wipe":
        els.clear()
    else:
        raise ValueError(f"'{kind}' isn't a model step")


def model_text(els: list[dict[str, Any]]) -> str:
    if not els:
        return "No boxes yet."
    return json.dumps([{k: e[k] for k in ("name", "from", "to", "c", "top", "skin") if k in e} for e in els])


def model_checks(els: list[dict[str, Any]]) -> list[str]:
    if not els:
        return ["The model has no boxes yet."]
    out = []
    if not any(e["from"][1] <= 0.01 for e in els):
        out.append("Nothing touches the bottom of the block (y=0), so it floats.")
    return out


# ---------------------------------------------------------------------------------------------- previews

def _iso(x: float, y: float, z: float, s: float, ox: float, oy: float) -> tuple[float, float]:
    return ox + (x - z) * s * 0.866, oy + (x + z) * s * 0.5 - y * s


def _turn(x: float, z: float, turn: int, w: float, d: float) -> tuple[float, float]:
    for _ in range(turn % 4):
        x, z = d - z, x
        w, d = d, w
    return x, z


def render_boxes(boxes: list[tuple[list[float], list[float], tuple[int, ...], tuple[int, ...] | None]],
                 size: int = 512, turn: int = 0) -> Any:
    """Boxes (from, to, side colour, top colour) seen from above at an angle, lit from the top-left."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (size, size), (34, 32, 38, 255))
    if not boxes:
        return im
    lo = [min(b[0][i] for b in boxes) for i in range(3)]
    hi = [max(b[1][i] for b in boxes) for i in range(3)]
    w, d = hi[0] - lo[0], hi[2] - lo[2]
    turned = []
    for a, b, side, top in boxes:
        corners = [_turn(x - lo[0], z - lo[2], turn, w, d) for x in (a[0], b[0]) for z in (a[2], b[2])]
        nx = [c[0] for c in corners]
        nz = [c[1] for c in corners]
        turned.append(([min(nx), a[1] - lo[1], min(nz)], [max(nx), b[1] - lo[1], max(nz)], side, top))
    W = max(max(t[1][0] for t in turned), 1)
    D = max(max(t[1][2] for t in turned), 1)
    H = max(max(t[1][1] for t in turned), 1)
    s = (size * 0.86) / max((W + D) * 0.866, (W + D) * 0.5 + H, 1)
    ox = size / 2 - (W - D) * s * 0.866 / 2
    oy = size / 2 - ((W + D) * s * 0.5 - H * s) / 2
    dr = ImageDraw.Draw(im)
    for a, b, side, top in sorted(turned, key=lambda t: (t[0][0] + t[0][2] + t[0][1], t[0][1])):
        (x1, y1, z1), (x2, y2, z2) = a, b
        p = lambda x, y, z: _iso(x, y, z, s, ox, oy)  # noqa: E731
        topc = tuple(top or side)
        dr.polygon([p(x1, y2, z1), p(x2, y2, z1), p(x2, y2, z2), p(x1, y2, z2)], fill=tuple(shade(topc, 1.08)))
        dr.polygon([p(x2, y1, z1), p(x2, y2, z1), p(x2, y2, z2), p(x2, y1, z2)], fill=tuple(shade(side, 0.78)))
        dr.polygon([p(x1, y1, z2), p(x2, y1, z2), p(x2, y2, z2), p(x1, y2, z2)], fill=tuple(shade(side, 0.6)))
    return im


def render_build(v: Voxels, size: int = 512, turn: int = 0) -> Any:
    """Only blocks with an open side are drawn (a solid inside never shows)."""
    def open_side(x: int, y: int, z: int) -> bool:
        return any(v.get((x + dx, y + dy, z + dz)) is None or v[(x + dx, y + dy, z + dz)].split("[")[0] in SEE_THROUGH
                   for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, -1), (0, -1, 0)))
    boxes = []
    for (x, y, z), b in v.items():
        if not open_side(x, y, z):
            continue
        c = block_color(b) + (255,)
        top = (95, 159, 53, 255) if b == "grass_block" else None
        h = 0.5 if "_slab" in b and "type=double" not in b else 1.0
        boxes.append(([x, y, z], [x + 1, y + h, z + 1], c, top))
    return render_boxes(boxes, size, turn)


def render_model(els: list[dict[str, Any]], size: int = 512, turn: int = 0) -> Any:
    boxes = [(e["from"], e["to"], hex_color(e["c"]) or (136, 136, 136, 255),
              hex_color(e["top"]) if e.get("top") else None) for e in els]
    # the block's own space, so a small model shows at its real size
    return render_boxes(boxes + [([0, 0, 0], [16, 0.01, 16], (60, 58, 66, 255), (60, 58, 66, 255))], size, turn)


def render_texture(g: Grid, size: int = 512, lines: bool = True) -> Any:
    """Big pixels on a checkerboard, with a faint grid (lines=False: clean pixels, for sheets)."""
    from PIL import Image, ImageDraw
    n = len(g)
    cell = max(1, size // n)
    im = Image.new("RGBA", (n * cell, n * cell), (0, 0, 0, 255))
    dr = ImageDraw.Draw(im)
    for y in range(n):
        for x in range(n):
            c = g[y][x]
            box = [x * cell, y * cell, (x + 1) * cell - 1, (y + 1) * cell - 1]
            if c is None:
                dr.rectangle(box, fill=(70, 70, 70, 255) if (x + y) % 2 else (100, 100, 100, 255))
            else:
                dr.rectangle(box, fill=tuple(c))
    if cell >= 8 and lines:
        for i in range(n + 1):
            dr.line([(i * cell, 0), (i * cell, n * cell)], fill=(0, 0, 0, 60))
            dr.line([(0, i * cell), (n * cell, i * cell)], fill=(0, 0, 0, 60))
    return im


def tiled(g: Grid, times: int = 3, scale: int = 8) -> Any:
    from PIL import Image
    one = Image.open(io.BytesIO(grid_png(g, scale)))
    out = Image.new("RGBA", (one.width * times, one.height * times))
    for i in range(times):
        for j in range(times):
            out.paste(one, (i * one.width, j * one.height))
    return out


FACES = ("side", "top", "bottom")


def faces_of(d: dict[str, Any]) -> dict[str, Grid]:
    """v0.89.1 (Ben: show a block "like a corner", not only the flat side): a block texture has a side (the main
    grid), a top and a bottom. Faces the designer didn't draw are worked out from the side: a grass-style side (a
    different band along the top) gives a top of that band's colours and a bottom of the rest; any other block uses
    its side everywhere."""
    side = grid_of(d)
    out = {"side": side}
    drawn = d.get("faces") or {}
    auto = auto_faces(side)
    for f in ("top", "bottom"):
        g = drawn.get(f)
        out[f] = [[tuple(c) if c else None for c in row] for row in g] if g else auto[f]
    return out


def auto_faces(side: Grid) -> dict[str, Grid]:
    import random
    n = len(side)
    band = max(2, n // 4)
    def colors(rows: Grid) -> list[tuple[int, ...]]:
        return [tuple(c) for row in rows for c in row if c is not None]
    top_c, rest_c = colors(side[:band]), colors(side[band:])
    if not top_c or not rest_c:
        return {"top": [list(r) for r in side], "bottom": [list(r) for r in side]}
    def avg(cs: list[tuple[int, ...]]) -> list[float]:
        return [sum(c[i] for c in cs) / len(cs) for i in range(3)]
    a, b = avg(top_c), avg(rest_c)
    if sum(abs(a[i] - b[i]) for i in range(3)) < 60:  # same material all the way down (stone, planks, ore)
        return {"top": [list(r) for r in side], "bottom": [list(r) for r in side]}
    # the band's own colours (top rows that differ from the body: the grass on a grass block side)
    own = [c for c in top_c if sum(abs(c[i] - b[i]) for i in range(3)) >= 40] or top_c
    rnd = random.Random(len(own) * 31 + n)
    top = [[rnd.choice(own) for _ in range(n)] for _ in range(n)]
    low = side[band:]
    bottom = [[low[(y + rnd.randrange(len(low))) % len(low)][(x + rnd.randrange(n)) % n] or rnd.choice(rest_c)
               for x in range(n)] for y in range(n)]
    return {"top": top, "bottom": bottom}


def render_cube(faces: dict[str, Grid], size: int = 256) -> Any:
    """The block seen from a corner: its top and two sides, pixel by pixel, lit from the top-left."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    n = len(faces["side"])
    s = size / (2 * 0.866 * n) * 0.98  # one pixel's edge length on screen
    cx, top_y = size / 2, size / 2 - n * s
    # corners of the cube: up at top_y; the top face is a diamond, the sides hang below it
    def tp(x: float, z: float) -> tuple[float, float]:  # a point on the top face (x east, z south)
        return cx + (x - z) * s * 0.866, top_y + (x + z) * s * 0.5
    for z in range(n):
        for x in range(n):
            c = faces["top"][z][x]
            if c is None:
                continue
            dr.polygon([tp(x, z), tp(x + 1, z), tp(x + 1, z + 1), tp(x, z + 1)], fill=tuple(shade(tuple(c), 1.05)))
    # south face (left, lit) and east face (right, darker): x/z along the bottom edge of the top face, y down
    for y in range(n):
        for i in range(n):
            c = faces["side"][y][i]
            if c is None:
                continue
            x0, y0 = tp(i, n)
            x1, y1 = tp(i + 1, n)
            dr.polygon([(x0, y0 + y * s), (x1, y1 + y * s), (x1, y1 + (y + 1) * s), (x0, y0 + (y + 1) * s)],
                       fill=tuple(shade(tuple(c), 0.82)))
            x0, y0 = tp(n, n - i)
            x1, y1 = tp(n, n - i - 1)
            dr.polygon([(x0, y0 + y * s), (x1, y1 + y * s), (x1, y1 + (y + 1) * s), (x0, y0 + (y + 1) * s)],
                       fill=tuple(shade(tuple(c), 0.62)))
    return im


def is_block(d: dict[str, Any]) -> bool:
    return d.get("kind") == "texture" and d.get("tex_kind") == "block"


def _png(im: Any) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def _data_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()


# ---------------------------------------------------------------------------------------------- saved designs

def _folder(did: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{16}", did or ""):
        raise HTTPException(404, "No such design.")
    return DIR / did


def load(did: str) -> dict[str, Any]:
    p = _folder(did) / "design.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(404, "No such design.") from None


def save(d: dict[str, Any]) -> None:
    f = _folder(d["id"])
    f.mkdir(parents=True, exist_ok=True)
    d["updated"] = time.time()
    tmp = f / "design.json.tmp"
    tmp.write_text(json.dumps(d), encoding="utf-8")
    tmp.replace(f / "design.json")


def state_of(d: dict[str, Any]) -> Any:
    return {"texture": d.get("grid"), "model": d.get("elements"), "build": d.get("blocks")}.get(d["kind"])


def voxels(d: dict[str, Any]) -> Voxels:
    out: Voxels = {}
    for k, b in (d.get("blocks") or {}).items():
        x, y, z = (int(p) for p in k.split(","))
        out[(x, y, z)] = b
    return out


def set_voxels(d: dict[str, Any], v: Voxels) -> None:
    d["blocks"] = {f"{x},{y},{z}": b for (x, y, z), b in v.items()}


def grid_of(d: dict[str, Any]) -> Grid:
    return [[tuple(c) if c else None for c in row] for row in (d.get("grid") or blank(d.get("size", 16)))]


def set_grid(d: dict[str, Any], g: Grid) -> None:
    d["grid"] = [[list(c) if c else None for c in row] for row in g]


def preview(d: dict[str, Any], turn: int = 0, size: int = 512) -> Any:
    if d["kind"] == "sheet":
        return sheet_image(d)
    if d["kind"] == "texture":
        return render_texture(grid_of(d), size)
    if d["kind"] == "model":
        return render_model(d.get("elements") or [], size, turn)
    return render_build(voxels(d), size, turn)


def _write_preview(d: dict[str, Any]) -> None:
    try:
        (_folder(d["id"]) / "preview.png").write_bytes(_png(preview(d, 0, 384)))
    except Exception:  # noqa: BLE001 - a preview is never worth failing a design over
        pass


def _log(d: dict[str, Any], text: str, state: str = "done") -> None:
    d.setdefault("log", []).append({"text": text, "state": state, "at": time.time()})
    d["log"] = d["log"][-60:]
    d["status"] = text
    save(d)


def _snapshot(d: dict[str, Any]) -> None:
    undo = d.setdefault("undo", [])
    undo.append(json.dumps(state_of(d)))
    d["undo"] = undo[-UNDO:]


# ---------------------------------------------------------------------------------------------- memory check

def _engine_rss() -> int:
    """RAM Burrow's own engines hold right now (it comes back when they swap)."""
    from . import comfy, llm, warm
    total = 0
    proc = getattr(llm.manager, "proc", None)
    if proc is not None and getattr(proc, "returncode", 1) is None:
        total += warm.rss_mb(proc.pid)
    try:
        total += warm.rss_mb(comfy.manager.pid())
    except Exception:  # noqa: BLE001
        pass
    return total


def _chat_part(budget: int, ram_usable: int) -> dict[str, Any]:
    from . import fit, llm, startup, vram
    model, ctx, _ = startup.pick()
    if not model:
        return {"ok": False, "name": "", "reason": "There's no chat model yet. Get one in Models (or Recommended setups)."}
    ctx = min(int(ctx or 8192), 16384)  # the designer needs little memory for words: never plan for a huge context
    info = llm.model_info(model)
    sees = llm.vision_file(model) is not None
    weights = llm.fit_bytes(model, sees)
    kv = info.get("kv_bytes_per_token") or None
    need = fit.estimate_mb(weights, ctx, kv) + (llm.VISION_EXTRA_MB + _size_mb(llm.vision_file(model)) if sees else 0)
    host = vram.chat_host_mb(model)
    level = fit.classify(need, budget) if budget else "unknown"
    spill = None
    if level == "too_big":
        if fit.auto_fit(weights, ctx, kv, budget):
            level = "tight"
        else:
            spill = llm.moe_spill(info, weights, ctx, kv, budget, ram_usable)
            if spill:
                level = "tight"
                host += int(spill["ram_mb"])
                need = int(spill["need_mb"])
    out = {"ok": level != "too_big", "name": model["name"], "id": model["id"], "need_mb": need, "ram_mb": host,
           "sees": sees, "level": level}
    if level == "too_big":
        out["reason"] = (f"{model['name']} needs about {need / 1024:.1f} GB of graphics memory, more than this PC "
                         f"has free ({budget / 1024:.1f} GB).")
    return out


def _size_mb(p: Path | None) -> int:
    try:
        return p.stat().st_size // (1024 * 1024) if p else 0
    except OSError:
        return 0


def _pixel_lora(model: dict[str, Any]) -> dict[str, Any] | None:
    """An installed pixel-art LoRA that works on this picture model (its family tree), or None."""
    from . import lineage
    for lm in db.list_models("lora"):
        if PIXEL_WORDS.search(f"{lm['name']} {lm['files'][0] if lm.get('files') else ''}") and \
                lineage.usable(lineage.fit(lm, model)):
            return lm
    return None


def _image_part(budget: int) -> dict[str, Any]:
    from . import images, lineage, pictures
    model = pictures.pick_model({}, [], "pixel art")
    if not model:
        return {"ok": False, "name": "", "reason": "There's no picture model yet, so only the chat model designs."}
    lora = _pixel_lora(model)
    p = {"model_id": model["id"], "width": 1024, "height": 1024, "batch": DRAFTS,
         "loras": [{"id": lora["id"], "strength": 0.9}] if lora else []}
    try:
        plan = images.manager.plan(p)
    except images.ImageError as e:
        return {"ok": False, "name": model["name"], "reason": str(e)}
    except Exception as e:  # noqa: BLE001 - an odd model file never breaks the designer
        return {"ok": False, "name": model["name"], "reason": f"Burrow couldn't check {model['name']} ({e})."[:200]}
    tree = lineage.tree(model)
    out = {"ok": True, "name": model["name"], "id": model["id"], "need_mb": int(plan["need_mb"]),
           "min_mb": int(plan["min_mb"]), "ram_mb": int(model.get("size_bytes", 0)) // (1024 * 1024),
           "tree": tree, "lora": {"id": lora["id"], "name": lora["name"]} if lora else None,
           "family": plan["family"]}
    if budget and plan["min_mb"] > budget:
        out.update(ok=False, reason=f"{model['name']} needs at least {plan['min_mb'] / 1024:.1f} GB of graphics memory "
                                    f"and this PC has {budget / 1024:.1f} GB to spare.")
    return out


def _suggest_vision(budget: int) -> dict[str, Any] | None:
    """The biggest recommended chat model that can see pictures and fits this PC's graphics card."""
    from . import recommend
    try:
        data = recommend.current()
    except Exception:  # noqa: BLE001
        return None
    best = None
    for key, m in (data.get("models") or {}).items():
        if m.get("role") != "chat" or not m.get("vision") or m.get("source") == "soon":
            continue
        if budget and recommend._fit(m, 8192, budget) == "too_big":
            continue
        size = float(m.get("gpu_gb", m.get("size_gb", 0)))
        if not best or size > best[1]:
            best = (key, size, m)
    if not best:
        return None
    return {"key": best[0], "name": best[2].get("name", best[0]), "gb": round(best[1], 1)}


def check(kind: str = "texture") -> dict[str, Any]:
    """Can this PC run the chat model and the picture model for the designer? Plain-words answer + what to get.

    verdict "both": each model fits on the graphics card (together, or taking turns) and there's RAM to swap them;
    "chat": only the chat model (the picture model doesn't fit, isn't there, or RAM is short); "none": no chat model
    can run, so the designer can't start."""
    from . import fit, gpu, warm
    g = gpu.status()
    budget = fit.total_budget_mb(g)
    r = warm.ram()
    total_ram = int(r.get("total_mb") or 0)
    usable = int(r.get("available_mb") or 0) + _engine_rss()
    if total_ram:
        usable = min(usable, total_ram)
    chat = _chat_part(budget, usable)
    image = _image_part(budget)
    notes: list[str] = []
    together = bool(chat["ok"] and image["ok"] and budget and chat["need_mb"] + image["need_mb"] <= budget)
    ram_need = config.RAM_FLOOR_MB + int(chat.get("ram_mb") or 0) + int(image.get("ram_mb") or 0)
    ram_ok = not total_ram or usable >= ram_need
    if not chat["ok"]:
        verdict = "none"
    elif not image["ok"]:
        verdict = "chat"
        notes.append(image.get("reason", ""))
    elif not ram_ok:
        verdict = "chat"
        notes.append(f"Swapping between the two models needs about {ram_need / 1024:.1f} GB of free RAM and this PC "
                     f"has about {usable / 1024:.1f} GB to spare, so the chat model designs by itself (no freezing).")
    else:
        verdict = "both"
    if verdict == "both":
        notes.insert(0, "Both models fit at the same time." if together else
                     "The two models take turns on the graphics card: Burrow swaps them for you, one at a time.")
    suggest: list[dict[str, Any]] = []
    if chat["ok"] and not chat["sees"]:
        v = _suggest_vision(budget)
        notes.append("Your chat model can't see pictures, so it checks its work from a text view instead of looking.")
        if v:
            suggest.append({**v, "why": "A chat model that can see pictures looks at each version and fixes it."})
    if verdict == "both" and not image.get("lora") and image.get("tree") in PIXEL_LORAS:
        key = PIXEL_LORAS[image["tree"]]
        suggest.append({"key": key, "name": _rec_name(key), "gb": 0.2,
                        "why": "A small pixel-art add-on for your picture model: cleaner, blockier first drafts."})
    if not image.get("id") and budget >= 8 * 1024:
        suggest.append({"key": IMAGE_SUGGESTION, "name": _rec_name(IMAGE_SUGGESTION), "gb": 6.5,
                        "why": "A picture model for first drafts (it fits your graphics card)."})
    return {"verdict": verdict, "together": together, "notes": [n for n in notes if n], "suggest": suggest,
            "chat": chat, "image": image, "gpu": {"total_mb": int(g.get("total_mb") or 0), "budget_mb": budget,
                                                  "name": g.get("name", "")},
            "ram": {"total_mb": total_ram, "usable_mb": usable, "need_mb": ram_need, "ok": ram_ok}}


def _rec_name(key: str) -> str:
    from . import recommend
    try:
        return recommend.current()["models"][key].get("name", key)
    except Exception:  # noqa: BLE001
        return key


# ---------------------------------------------------------------------------------------------- the chat model's rules

COMMON = """You are Burrow's Pixel Designer. You design Minecraft art by giving drawing steps as JSON.
Reply with ONE JSON object and nothing else:
{"say": "one short sentence about what you changed", "ops": [ ...steps... ], "done": false}
Set "done": true (with "ops": [] or a few last fixes) when it matches the request and the checks list nothing
important. Never explain outside the JSON. Keep each reply under about 3000 characters of JSON."""

TEXTURE_RULES = """

You edit a {n}x{n} Minecraft {tex} texture. x goes right (0..{m}), y goes down (0..{m}). Colours are "#rrggbb";
"none" is see-through.
Steps:
- {{"op":"rows","x":0,"y":0,"rows":["..aab..", ...],"key":{{"a":"#5a3a1e","b":"#8a5a2b"}}}}  draw rows of letters;
  "." makes a pixel see-through, a space or "_" leaves it as it is. The best way to draw shapes and detail.
- {{"op":"rect","x":2,"y":3,"w":4,"h":2,"c":"#hex","filled":true}}   {{"op":"line","x1":..,"y1":..,"x2":..,"y2":..,"c":"#hex"}}
- {{"op":"px","pts":[[x,y],[x,y]],"c":"#hex"}}   {{"op":"fill","x":..,"y":..,"c":"#hex"}} (flood fill one colour area)
- {{"op":"outline"}} darker edge around the shape (or "c")   {{"op":"shade","amount":0.25}} light from the top-left
- {{"op":"noise","amount":0.12,"chance":0.35}} speckles   {{"op":"recolor","from":"#hex","to":"#hex"}}
- {{"op":"mirror","axis":"x"}} copy left half to the right   {{"op":"palette","n":12}} fewer colours
- {{"op":"shift","dx":1,"dy":0,"wrap":true}}   {{"op":"clear"}} (all) or {{"op":"clear","x":..,"y":..,"w":..,"h":..}}
- {{"op":"material","name":"stone","c":"#hex"}} paint the whole face as a real Minecraft material to build on
  (dirt, grass_top, grass_side, stone, cobblestone, sand, gravel, snow, planks, log_side, log_top, bricks, leaves,
  ore); "c" tints it (or is the ore's colour). Much better than flat colour: start blocks with it, then add detail.
Minecraft style: 6 to 16 colours, 3 to 5 shades per material, light from the top-left, no blur or smooth gradients,
no black outlines (use a dark shade of the colour). {style}"""

TEXTURE_STYLE = {
    "block": "A block texture fills every pixel and must tile without a seam: the left edge continues on the right "
             "and the top on the bottom. Keep noise subtle and even. The canvas starts as the block's SIDE. If the "
             "top or bottom looks different (grass, logs, crafting tables, pumpkins), switch with "
             "{\"op\":\"face\",\"face\":\"top\"} (or \"bottom\", or back to \"side\"; add \"from\":\"side\" to start "
             "from a copy) and draw that face too. Burrow shows the block as a 3D cube from a corner. Never leave a face one "
             "flat colour: real blocks have 3 to 5 shades in small clumps, streaks or seams. A grass-style side is "
             "dirt with an uneven fringe of the top's colour hanging 3 to 6 pixels down from the top edge.",
    "item": "An item is one shape on a see-through background with a 1-pixel darker outline. Tools and swords go "
            "diagonally from the bottom-left (handle) to the top-right (head), using most of the square.",
}

MODEL_RULES = COMMON + """

You build a Minecraft Java block model out of boxes. One block is 16 units; x goes east, y up, z south, all from
0 to 16 for a normal block (from -16 to 32 at most). Each box has one colour (and optionally a different top).
Steps:
- {"op":"cube","name":"seat","from":[2,6,2],"to":[14,8,14],"c":"#8a5a2b","top":"#a0703a"}
- {"op":"cube", ..., "skin":true}  use the design's texture on that box instead of a colour (only if one is set)
- {"op":"color","name":"seat","c":"#hex"}   {"op":"move","name":"seat","by":[0,1,0]}
- {"op":"resize","name":"seat","from":[..],"to":[..]}   {"op":"remove","name":"seat"}   {"op":"wipe"}
At most 64 boxes. Rest the model on y=0. Chunky, readable shapes in the Minecraft style; use thin boxes (1 or 2 units)
for details like legs, handles and trim."""

BUILD_RULES = COMMON + """

You build a Minecraft building with real blocks. x goes east, y up, z south; the build starts at x=0, y=0, z=0 and
fits inside 64 blocks each way. Use Minecraft block ids without "minecraft:" (oak_planks, stone_bricks, glass,
spruce_log[axis=y], oak_stairs[facing=north,half=bottom], cobblestone_wall, oak_slab[type=bottom]...).
Steps:
- {"op":"box","x1":0,"y1":0,"z1":0,"x2":8,"y2":0,"z2":6,"block":"cobblestone","hollow":false}
- {"op":"walls","x1":0,"y1":1,"z1":0,"x2":8,"y2":4,"z2":6,"block":"oak_planks"}  four walls only
- {"op":"floor","x1":..,"z1":..,"x2":..,"z2":..,"y":..,"block":".."}
- {"op":"roof","x1":-1,"z1":-1,"x2":9,"z2":7,"y":5,"block":"dark_oak_planks","style":"gable"}  gable, pyramid or flat
- {"op":"clear","x1":..,"y1":..,"z1":..,"x2":..,"y2":..,"z2":..}  cut doors and windows (air)
- {"op":"place","pts":[[x,y,z],...],"block":".."}   {"op":"line","x1":..,"y1":..,"z1":..,"x2":..,"y2":..,"z2":..,"block":".."}
- {"op":"cylinder","cx":..,"cz":..,"r":3,"y1":0,"y2":10,"block":"stone_bricks","hollow":true}  towers
- {"op":"layers","x":0,"y":0,"z":0,"layers":[["aaa","a.a","aaa"],["b.b",...]],"key":{"a":"stone","b":"glass"}}
  each layer is one level (bottom first), each string one row from north to south, "." is air
- {"op":"mirror","axis":"x","at":4}   {"op":"replace","from":"oak_planks","to":"spruce_planks"}   {"op":"wipe"}
Good Minecraft building: a foundation one block wider, log pillars on corners, walls set in, windows of glass panes,
a roof that overhangs by one, depth (trim, beams, stairs), 2 to 4 materials that go together. Leave doorways open
(no doors, beds or wall torches)."""


def rules(d: dict[str, Any]) -> str:
    if d["kind"] == "texture":
        n = int(d.get("size", 16))
        return COMMON + TEXTURE_RULES.format(n=n, m=n - 1, tex=d.get("tex_kind", "item"), style=TEXTURE_STYLE[d.get("tex_kind", "item")])
    return MODEL_RULES if d["kind"] == "model" else BUILD_RULES


def state_text(d: dict[str, Any]) -> str:
    if d["kind"] == "texture":
        if is_block(d) and d.get("faces"):
            return "\n".join(f"{f}: " + texture_text(g) for f, g in faces_of(d).items()
                              if f == "side" or f in (d.get("faces") or {}))
        return texture_text(grid_of(d))
    if d["kind"] == "model":
        return model_text(d.get("elements") or [])
    return build_text(voxels(d))


def run_checks(d: dict[str, Any], notes: list[str]) -> list[str]:
    if d["kind"] == "texture":
        return notes + texture_checks(grid_of(d), d.get("tex_kind", "item"))
    if d["kind"] == "model":
        return notes + model_checks(d.get("elements") or [])
    return build_checks(voxels(d), notes)


def apply_ops(d: dict[str, Any], ops: list[Any]) -> list[str]:
    """Apply the chat model's steps. Returns notes (skipped or changed steps) to tell it about."""
    notes: list[str] = []
    if not isinstance(ops, list):
        return ["'ops' must be a list of steps."]
    if d["kind"] == "texture":
        grids: dict[str, Grid] = {"side": grid_of(d)}
        for f, fg in (d.get("faces") or {}).items():
            if f in FACES and fg:
                grids[f] = [[tuple(c) if c else None for c in row] for row in fg]
        on = "side"
        for i, op in enumerate(ops[:200]):
            try:
                op = op if isinstance(op, dict) else {}
                if op.get("op") == "face":  # v0.89.1: blocks draw their top and bottom too
                    f = str(op.get("face") or "").lower()
                    if not is_block(d) or f not in FACES:
                        raise ValueError("only block textures have faces: side, top or bottom")
                    src = str(op.get("from") or "").lower()
                    if f not in grids:
                        grids[f] = [list(r) for r in (grids[src] if src in grids else blank(len(grids["side"])))]
                    elif src in grids and src != f:
                        grids[f] = [list(r) for r in grids[src]]
                    on = f
                    continue
                apply_texture_op(grids[on], op, seed=len(d.get("undo") or []) + i)
            except (ValueError, KeyError, TypeError, IndexError) as e:
                notes.append(f"Step {i + 1} skipped: {e}")
        set_grid(d, grids["side"])
        extra = {f: [[list(c) if c else None for c in row] for row in g] for f, g in grids.items() if f != "side"}
        if extra:
            d["faces"] = extra
    elif d["kind"] == "model":
        els = d.setdefault("elements", [])
        for i, op in enumerate(ops[:200]):
            try:
                apply_model_op(els, op if isinstance(op, dict) else {})
            except (ValueError, KeyError, TypeError, IndexError) as e:
                notes.append(f"Step {i + 1} skipped: {e}")
    else:
        v = voxels(d)
        for i, op in enumerate(ops[:300]):
            try:
                apply_build_op(v, op if isinstance(op, dict) else {}, notes)
            except (ValueError, KeyError, TypeError, IndexError) as e:
                notes.append(f"Step {i + 1} skipped: {e}")
        set_voxels(d, v)
    return notes[:12]


# ---------------------------------------------------------------------------------------------- running a design

_tasks: dict[str, asyncio.Task[None]] = {}
_image_jobs: dict[str, str] = {}


async def _ask(system: str, user: str, images: list[str] | None) -> Any:
    from .everyday import ask, json_from
    reply = await ask(system, user, images or None, 4000, 0.4)
    got = json_from(reply)
    if not isinstance(got, dict):
        raise ValueError("The chat model's answer wasn't in the right shape.")
    return got


async def _see() -> bool:
    """Turn on picture reading for the chat model when it has a picture reader. True if it can see now."""
    from .main import _picture_reader
    seen = False
    async for step in _picture_reader():
        if isinstance(step, bool):
            seen = step
    return seen


async def _draft(d: dict[str, Any], plan: dict[str, Any]) -> list[str]:
    """The picture model's first draft(s). Returns the file names saved in the design's folder."""
    from . import gameart, images, pictures
    model = db.get_model(plan["image"]["id"])
    if not model:
        return []
    what = d["what"]
    lora = plan["image"].get("lora")
    if d["kind"] == "texture":
        prompt = f"{what}, {TEXTURE_TAGS[d.get('tex_kind', 'item')]}"
        batch = DRAFTS
    else:
        prompt = f"{what}, {REF_TAGS[d['kind']]}"
        batch = 1
    if lora:  # the add-on's own trigger words (from Civitai), so it really switches on
        lm = db.get_model(lora["id"]) or {}
        words = [w for w in ((lm.get("meta") or {}).get("trained_words") or []) if isinstance(w, str)][:3]
        prompt = ", ".join(dict.fromkeys([*words, "pixel art"])) + ", " + prompt
    p: dict[str, Any] = {"model_id": model["id"], "prompt": prompt, "negative": NEG, "batch": batch, "seed": -1,
                         "loras": [{"id": lora["id"], "strength": 0.9}] if lora else [], "style": None,
                         "character_ids": [], "people": "", "quick": True}
    pictures._size(p, model, "square", False)
    job = gameart._start_job(p)
    _image_jobs[d["id"]] = job["id"]
    for _ in range(3600):
        j = images.manager.jobs.get(job["id"])
        if not j or j["state"] in ("done", "error", "cancelled"):
            break
        st = j.get("status") or ""
        if st and st != d.get("status"):
            d["status"] = st
            save(d)
        await asyncio.sleep(1.5)
    _image_jobs.pop(d["id"], None)
    j = images.manager.jobs.get(job["id"]) or {}
    if j.get("state") != "done":
        raise RuntimeError(j.get("error") or "The picture model didn't finish the draft.")
    folder = _folder(d["id"])
    files = []
    for n, src in enumerate(gameart._image_paths(j)):
        if d["kind"] == "texture":
            data = await asyncio.to_thread(gameart.make_texture, src, d.get("tex_kind", "item"), int(d["size"]), 16)
            name = f"draft{n + 1}.png"
            (folder / name).write_bytes(data)
        else:
            from PIL import Image
            with Image.open(src) as im:
                small = im.convert("RGB")
                small.thumbnail((512, 512))
                name = f"ref{n + 1}.png"
                small.save(folder / name)
        files.append(name)
    return files


def _rounds() -> int:
    try:
        return max(1, min(int(db.get_setting("designer_rounds", ROUNDS_DEFAULT) or ROUNDS_DEFAULT), 6))
    except (TypeError, ValueError):
        return ROUNDS_DEFAULT


async def _run(did: str, request: str, first: bool) -> None:
    from . import llm
    d = load(did)
    d.update(state="working", error="")
    _log(d, "Checking memory: can this PC run both models?", "running")
    try:
        plan = await asyncio.to_thread(check, d["kind"])
        d["plan"] = {"verdict": plan["verdict"], "notes": plan["notes"]}
        if plan["verdict"] == "none":
            raise RuntimeError(plan["chat"].get("reason") or "No chat model can run on this PC.")
        drafts: list[str] = list(d.get("drafts") or [])  # a design sheet hands each design its draft already
        use_image = (first and not drafts and d.get("mode", "auto") != "chat" and plan["verdict"] == "both"
                     and not d.get("starter"))  # v1.0.3 a known block starts painted; a blurry draft only hurts it
        if first and d.get("mode") == "both" and plan["verdict"] != "both":
            _log(d, "The picture model can't help this time: " + (plan["notes"][0] if plan["notes"] else "not enough memory"))
        _log(d, "Memory check: " + (plan["notes"][0] if plan["notes"] else "the chat model designs by itself"))
        if use_image:
            _log(d, f"Drawing a first draft with {plan['image']['name']}", "running")
            try:
                drafts = await _draft(d, plan)
                d = load(did)
                d["drafts"] = drafts
                if drafts and d["kind"] == "texture":
                    set_grid(d, grid_from_png((_folder(did) / drafts[0]).read_bytes(), int(d["size"])))
                _log(d, f"First draft ready ({len(drafts)} version{'s' if len(drafts) != 1 else ''})")
            except Exception as e:  # noqa: BLE001 - the chat model carries on without a draft
                d = load(did)
                _log(d, f"The picture model couldn't draw a draft ({str(getattr(e, 'detail', e))[:120]}); "
                        "the chat model designs it by itself", "error")
        _log(d, "Getting the chat model ready", "running")
        from .goals import _ensure_model
        await _ensure_model()
        sees = await _see()
        d = load(did)
        d["sees"] = sees
        _log(d, f"{llm.manager.status().get('model_name') or 'The chat model'} is designing"
                + (" (it looks at every version)" if sees else " (it checks a text view of each version)"))
        system = rules(d)
        images: list[str] = []
        folder = _folder(did)
        if drafts and sees:
            for f in drafts[:DRAFTS]:
                data = (folder / f).read_bytes()
                images.append(_data_url(_png(render_texture(grid_from_png(data, int(d["size"])), 256))
                                        if d["kind"] == "texture" else data))
        if sees and first and d.get("starter") and not images:
            images.append(_data_url(_png(render_cube(faces_of(d), 384))))
        ask = f"Request: {request}\n\n"
        if drafts and d["kind"] == "texture":
            ask += (f"The picture model drew {len(drafts)} draft{'s' if len(drafts) > 1 else ''}"
                    + (" (shown)" if sees else "") + ". Draft 1 is on the canvas now. If another draft is better, add "
                    '"pick": its number. Then fix and improve it with steps.\n')
        elif drafts:
            ask += "A reference picture from the picture model is shown: build what it shows, in Minecraft style.\n" if sees \
                else ""
        if first and d.get("starter"):
            ask += (f"Burrow painted a real Minecraft {d['starter']} to start from, with its side, top and bottom faces"
                    + (" (shown)" if sees else "") + ". Keep what already looks right and change only what the request "
                    "asks for (colours, moss, cracks, glow, a pattern...). Use the face step to change the top or "
                    "bottom. If it already matches the request, add small details and reply done: true.\n")
        if d.get("history"):
            ask += "Earlier requests in this design: " + " | ".join(h[:120] for h in d["history"][-6:]) + "\n"
        if d["kind"] == "model" and d.get("skin"):
            ask += "A texture is set for this model: boxes with \"skin\": true use it.\n"
        ask += "\nThe design now:\n" + state_text(d)
        rounds = int(d.get("rounds") or _rounds())
        rounds = rounds if sees else min(rounds, 2)
        _snapshot(d)
        for r in range(rounds):
            _log(d, "Drawing" if r == 0 else f"Looking it over and fixing (round {r + 1} of {rounds})", "running")
            reply = await _ask(system, ask, images)
            d = load(did)
            pick = reply.get("pick")
            if r == 0 and drafts and d["kind"] == "texture" and isinstance(pick, int) and 1 <= pick <= len(drafts):
                set_grid(d, grid_from_png((folder / drafts[pick - 1]).read_bytes(), int(d["size"])))
            notes = apply_ops(d, reply.get("ops") or [])
            say = str(reply.get("say") or "").strip()[:240]
            d["say"] = say or d.get("say", "")
            save(d)
            _write_preview(d)
            checks = run_checks(d, notes)
            _log(d, say or "Changed the design")
            if reply.get("done") and r > 0 and not checks:
                break
            if r == rounds - 1:
                break
            ask = (f"Request: {request}\n\nThis is how it looks now (round {r + 1}). "
                   + ("Problems Burrow found: " + " ".join(checks) if checks else "Burrow's checks found nothing.")
                   + "\nCompare it with the request. Fix what's wrong with steps, or reply done: true.\n\n"
                   "The design now:\n" + state_text(d))
            images = [_data_url(_png(preview(d, 0, 512)))] if sees else []
            if sees and d["kind"] == "texture" and d.get("tex_kind") == "block":
                images.append(_data_url(_png(tiled(grid_of(d), 3, 6))))  # tiled 3x3, so seams show
                images.append(_data_url(_png(render_cube(faces_of(d), 384))))  # the block from a corner
        d = load(did)
        d.setdefault("history", []).append(request)
        d["state"] = "done"
        _log(d, "Done. Ask for changes, or download it.")
        _write_preview(d)
    except asyncio.CancelledError:
        d = load(did)
        d["state"] = "stopped"
        _log(d, "Stopped", "error")
        raise
    except Exception as e:  # noqa: BLE001 - say what went wrong in plain words
        d = load(did)
        d.update(state="error", error=str(getattr(e, "detail", e))[:300])
        _log(d, "Stopped: " + d["error"], "error")
    finally:
        _tasks.pop(did, None)


def _start(did: str, request: str, first: bool) -> None:
    if did in _tasks and not _tasks[did].done():
        raise HTTPException(409, "This design is still being worked on. Wait for it, or press Stop.")
    _tasks[did] = config.background(_run(did, request, first))


# ---------------------------------------------------------------------------------------------- exports

def texture_png(d: dict[str, Any]) -> bytes:
    return grid_png(grid_of(d))


def model_files(d: dict[str, Any], name: str, ns: str, replace: str = "", version: str = "") -> dict[str, bytes]:
    """A Java block model: model JSON, item model, blockstate and a palette texture (each colour one 2×2 patch)."""
    from PIL import Image
    from . import mc
    els = d.get("elements") or []
    if not els:
        raise HTTPException(400, "The model has no boxes yet.")
    colors: list[str] = []
    for e in els:
        for c in (e["c"], e.get("top") or e["c"]):
            if c not in colors:
                colors.append(c)
    if len(colors) > 64:
        colors = colors[:64]
    pal = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    for i, c in enumerate(colors):
        cx, cy = (i % 8) * 2, (i // 8) * 2
        col = hex_color(c) or (136, 136, 136, 255)
        for dx in range(2):
            for dy in range(2):
                pal.putpixel((cx + dx, cy + dy), tuple(col))
    if replace:
        ns, name = "minecraft", mc.slug(replace)
    tex = f"{ns}:block/{name}"
    skin_tex = f"{ns}:block/{name}_skin"

    def uv(c: str) -> list[float]:
        i = colors.index(c) if c in colors else 0
        return [(i % 8) * 2 + 0.5, (i // 8) * 2 + 0.5, (i % 8) * 2 + 1.5, (i // 8) * 2 + 1.5]
    elements = []
    for e in els:
        faces = {}
        for f in ("north", "south", "east", "west", "up", "down"):
            if e.get("skin") and d.get("skin"):
                faces[f] = {"uv": [0, 0, 16, 16], "texture": "#skin"}
            else:
                faces[f] = {"uv": uv(e.get("top") or e["c"]) if f == "up" else uv(e["c"]), "texture": "#palette"}
        elements.append({"from": e["from"], "to": e["to"], "faces": faces, "name": e.get("name", "")})
    textures = {"palette": tex, "particle": tex}
    files: dict[str, bytes] = {}
    if d.get("skin"):
        textures["skin"] = skin_tex
        sk = load(d["skin"]) if re.fullmatch(r"[0-9a-f]{16}", d["skin"]) else None
        if sk and sk["kind"] == "texture":
            files[f"assets/{ns}/textures/block/{name}_skin.png"] = texture_png(sk)
    model = {"credit": "Made with Burrow's Pixel Designer", "textures": textures, "elements": elements}
    files.update({
        f"assets/{ns}/models/block/{name}.json": json.dumps(model, indent=2).encode(),
        f"assets/{ns}/textures/block/{name}.png": _png(pal),
    })
    if not replace:
        files[f"assets/{ns}/models/item/{name}.json"] = json.dumps({"parent": f"{ns}:block/{name}"}, indent=2).encode()
        files[f"assets/{ns}/blockstates/{name}.json"] = json.dumps({"variants": {"": {"model": f"{ns}:block/{name}"}}},
                                                                   indent=2).encode()
        files["README.txt"] = (f"Mod files for the block '{name}' (namespace {ns}).\r\nCopy the assets folder into your "
                               "mod's src/main/resources folder. Your mod still needs to register the block.\r\n").encode()
    else:
        files["pack.mcmeta"] = mc.mcmeta(version or mc.NEWEST, f"{name} by Burrow's Pixel Designer", False)
        files["README.txt"] = (f"A resource pack that gives {replace.replace('_', ' ')} this 3D shape.\r\n"
                               "Put the ZIP in .minecraft/resourcepacks and turn it on in Options > Resource Packs.\r\n").encode()
    return files


# ---------------------------------------------------------------------------------------------- API

class NewIn(BaseModel):
    kind: str = Field("texture", pattern="^(texture|model|build)$")
    what: str = Field(min_length=2, max_length=600)
    size: int = Field(16, ge=8, le=32)
    tex_kind: str = Field("item", pattern="^(block|item)$")
    mode: str = Field("auto", pattern="^(auto|both|chat)$")
    name: str = Field("", max_length=60)


class SayIn(BaseModel):
    text: str = Field(min_length=1, max_length=600)


def new_design(body: NewIn) -> dict[str, Any]:
    did = uuid.uuid4().hex[:16]
    size = 32 if body.size > 16 else 16
    d: dict[str, Any] = {"id": did, "kind": body.kind, "what": body.what.strip(), "mode": body.mode,
                         "name": (body.name.strip() or body.what.strip())[:60], "size": size, "tex_kind": body.tex_kind,
                         "state": "queued", "status": "Starting…", "error": "", "log": [], "history": [],
                         "created": time.time(), "say": "", "drafts": []}
    if body.kind == "texture":
        set_grid(d, blank(size))
        if body.tex_kind == "block":  # v1.0.3: a block Burrow knows (grass, ore, logs…) starts as a real block
            from . import materials
            got = materials.starter(body.what, size, seed=int(time.time()) % 9973)
            if got:
                label, faces = got
                set_grid(d, faces["side"])
                d["faces"] = {f: [[list(c) if c else None for c in row] for row in faces[f]] for f in ("top", "bottom")}
                d["starter"] = label
    elif body.kind == "model":
        d["elements"] = []
    else:
        d["blocks"] = {}
    save(d)
    return d


def _out(d: dict[str, Any], full: bool = True) -> dict[str, Any]:
    keep = {k: d.get(k) for k in ("id", "kind", "what", "name", "mode", "size", "tex_kind", "state", "status", "error",
                                  "say", "drafts", "created", "updated", "sees", "plan", "skin", "parent", "children", "count",
                                  "ideas")}
    keep["working"] = (d["id"] in _tasks and not _tasks[d["id"]].done()) or bool(
        d.get("parent") and d["parent"] in _tasks and not _tasks[d["parent"]].done() and d.get("state") in ("working", "queued"))
    keep["can_undo"] = bool(d.get("undo"))
    if full:
        keep["log"] = d.get("log", [])[-30:]
        keep["history"] = d.get("history", [])
        if d["kind"] == "texture":
            keep["grid"] = d.get("grid")
        elif d["kind"] == "model":
            keep["elements"] = d.get("elements")
        else:
            keep["count"] = len(d.get("blocks") or {})
    return keep


@router.get("/api/designer/check")
def api_check(kind: str = "texture") -> dict[str, Any]:
    return check(kind if kind in KINDS else "texture")


@router.get("/api/designer")
def api_list() -> list[dict[str, Any]]:
    if not DIR.exists():
        return []
    out = []
    for f in DIR.iterdir():
        p = f / "design.json"
        if p.exists():
            try:
                one = json.loads(p.read_text(encoding="utf-8"))
                if not one.get("parent"):  # a design sheet's own designs show inside the sheet
                    out.append(_out(one, full=False))
            except (OSError, ValueError, KeyError):
                continue
    return sorted(out, key=lambda x: -(x.get("updated") or x.get("created") or 0))[:200]


@router.post("/api/designer")
async def api_new(body: NewIn) -> dict[str, Any]:
    d = new_design(body)
    _start(d["id"], d["what"], True)
    return _out(load(d["id"]))


@router.get("/api/designer/{did}")
def api_one(did: str) -> dict[str, Any]:
    return _out(load(did))


@router.post("/api/designer/{did}/say")
async def api_say(did: str, body: SayIn) -> dict[str, Any]:
    d = load(did)
    d["state"] = "queued"
    save(d)
    _start(did, body.text.strip(), False)
    return _out(load(did))


@router.post("/api/designer/{did}/stop")
def api_stop(did: str) -> dict[str, Any]:
    from . import images
    load(did)
    for jid in [j for j in (_image_jobs.get(did) or "").split(",") if j]:
        try:
            images.manager.cancel(jid)
        except Exception:  # noqa: BLE001
            pass
    t = _tasks.get(did)
    if t and not t.done():
        t.cancel()
    return {"ok": True}


@router.post("/api/designer/{did}/undo")
def api_undo(did: str) -> dict[str, Any]:
    d = load(did)
    if did in _tasks and not _tasks[did].done():
        raise HTTPException(409, "Wait for the designer to finish, or press Stop.")
    undo = d.get("undo") or []
    if not undo:
        raise HTTPException(409, "Nothing to undo.")
    st = json.loads(undo.pop())
    if d["kind"] == "texture":
        d["grid"] = st
    elif d["kind"] == "model":
        d["elements"] = st
    else:
        d["blocks"] = st
    d["undo"] = undo
    _log(d, "Went back one step")
    _write_preview(d)
    return _out(d)


class GridIn(BaseModel):
    png: str = Field(min_length=20, max_length=400_000)  # data URL from the pixel editor


@router.post("/api/designer/{did}/pixels")
def api_pixels(did: str, body: GridIn) -> dict[str, Any]:
    """Hand edits from the pixel editor become the design (the designer keeps working from them)."""
    d = load(did)
    if d["kind"] != "texture":
        raise HTTPException(400, "Only textures have pixels to edit.")
    raw = base64.b64decode(body.png.split(",", 1)[-1])
    _snapshot(d)
    set_grid(d, grid_from_png(raw, int(d["size"])))
    _log(d, "Saved your hand edits")
    _write_preview(d)
    return _out(d)


class SkinIn(BaseModel):
    texture_id: str = Field("", max_length=16)


@router.post("/api/designer/{did}/skin")
def api_skin(did: str, body: SkinIn) -> dict[str, Any]:
    """A 3D block model can wear one of your designed textures."""
    d = load(did)
    if d["kind"] != "model":
        raise HTTPException(400, "Only 3D models can wear a texture.")
    if body.texture_id:
        t = load(body.texture_id)
        if t["kind"] != "texture":
            raise HTTPException(400, "Pick a texture design.")
    d["skin"] = body.texture_id or None
    save(d)
    return _out(d)


@router.get("/api/designer/{did}/preview.png")
def api_preview(did: str, turn: int = 0, size: int = 512) -> Response:
    d = load(did)
    return Response(_png(preview(d, turn % 4, max(128, min(size, 1024)))), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@router.get("/api/designer/{did}/tiled.png")
def api_tiled(did: str) -> Response:
    d = load(did)
    if d["kind"] != "texture":
        raise HTTPException(400, "Only textures tile.")
    return Response(_png(tiled(grid_of(d), 3, 8)), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/api/designer/{did}/cube.png")
def api_cube(did: str, size: int = 256) -> Response:
    d = load(did)
    if not is_block(d):
        raise HTTPException(400, "Only block textures have a cube view.")
    return Response(_png(render_cube(faces_of(d), max(64, min(size, 1024)))), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@router.get("/api/designer/{did}/draft/{name}")
def api_draft(did: str, name: str) -> Response:
    if not re.fullmatch(r"(draft|ref)\d\.png", name):
        raise HTTPException(404, "No such file.")
    p = _folder(did) / name
    if not p.exists():
        raise HTTPException(404, "No such file.")
    return Response(p.read_bytes(), media_type="image/png")


def _zip(files: dict[str, bytes], name: str) -> Response:
    from . import mc
    return mc._zip(files, name)


@router.get("/api/designer/{did}/export")
def api_export(did: str, version: str = "", ns: str = "burrow", replace: str = "", scale: int = 1) -> Response:
    from . import mc
    d = load(did)
    name = mc.slug(d.get("name") or d["what"], "design")
    if is_block(d) and d.get("faces"):  # v0.89.1: a block with its own top or bottom exports every face
        sc = max(1, min(scale, 32))
        return _zip({f"{name}_{f}.png" if f != "side" else f"{name}.png": grid_png(g, sc)
                     for f, g in faces_of(d).items() if f == "side" or f in d["faces"]}, f"{name} textures")
    if d["kind"] == "texture":
        data = grid_png(grid_of(d), max(1, min(scale, 32)))
        return Response(data, media_type="image/png",
                        headers={"Content-Disposition": f'attachment; filename="{name}.png"'})
    version = version if version in mc.VERSIONS else mc.NEWEST
    if d["kind"] == "model":
        ns = mc.slug(ns, "burrow")
        rep = mc.slug(replace, "") if replace else ""
        return _zip(model_files(d, name, ns, rep, version), f"{name} {'resource pack' if rep else 'model'}")
    v = voxels(d)
    if not v:
        raise HTTPException(400, "Nothing is built yet.")
    lo_y = min(k[1] for k in v)
    return _zip(mc.build_pack(d.get("name") or "build", {(x, y - lo_y, z): b for (x, y, z), b in v.items()}, version),
                f"{name} build")


@router.post("/api/designer/{did}/to-gameart")
def api_to_gameart(did: str) -> dict[str, Any]:
    """A finished texture into Game art: its pixel editor, 3D preview, animations and "put it in my mod" all work."""
    from . import gameart
    d = load(did)
    if d["kind"] != "texture":
        raise HTTPException(400, "Only textures go to Game art.")
    art = gameart._new("texture", (d.get("name") or d["what"])[:80], {"kind": d.get("tex_kind", "item"),
                       "size": int(d["size"]), "colors": 16, "what": d["what"], "from_designer": did}, [])
    folder = gameart._folder(art["id"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "try1.png").write_bytes(texture_png(d))
    gameart._update(art["id"], state="done", files=["try1.png"], error="")
    return {"id": art["id"]}


@router.delete("/api/designer/{did}")
def api_delete(did: str) -> dict[str, bool]:
    import shutil
    d = load(did)
    if did in _tasks and not _tasks[did].done():
        _tasks[did].cancel()
    for cid in d.get("children") or []:  # a design sheet's own versions go with it
        if re.fullmatch(r"[0-9a-f]{16}", cid):
            shutil.rmtree(_folder(cid), ignore_errors=True)
    shutil.rmtree(_folder(did), ignore_errors=True)
    return {"ok": True}


ALLOWED_GETS = set(PIXEL_LORAS.values()) | {IMAGE_SUGGESTION}


@router.post("/api/designer/get/{key}")
async def api_get(key: str) -> dict[str, Any]:
    """Download one of the designer's suggestions (a pixel-art add-on, a picture model, or a chat model that sees),
    through the normal recommended-download path with its fit checks."""
    from . import recommend
    data = recommend.current()
    m = (data.get("models") or {}).get(key)
    if not m or (key not in ALLOWED_GETS and not (m.get("role") == "chat" and m.get("vision"))):
        raise HTTPException(404, "That isn't one of the designer's suggestions.")
    try:
        return await recommend.get_model(key)
    except recommend.RecError as e:
        raise HTTPException(409, str(e)) from e


# ---------------------------------------------------------------------------------------------- from a chat

def chat_job(kind: str, what: str, tex_kind: str = "item") -> dict[str, Any]:
    """Start a design from a chat (the chat-first tools): returns the design."""
    d = new_design(NewIn(kind=kind, what=what[:600], tex_kind=tex_kind))
    _start(d["id"], d["what"], True)
    return d


# ---------------------------------------------------------------------------------------------- design sheets

SHEET_DEFAULT = 4
SHEET_ROUNDS = 2  # each design on a sheet gets one drawing round and one look-and-fix round
IDEAS_RULES = """You suggest Minecraft item and block design ideas. Reply with ONE JSON object and nothing else:
{"name": "short name of the thing", "ideas": [{"title": "2 to 4 words", "look": "one sentence: shape, colours and
details, as a 16x16 Minecraft texture would show them"}]}
Make every idea clearly different (shape, colour scheme, material, mood). Keep to what reads at 16x16 pixels."""
FALLBACK_IDEAS = [("Classic", "the most obvious, iconic shape in two main colours with a bright highlight"),
                  ("Crystal", "made of glowing crystal facets with a light core and a dark rim"),
                  ("Ancient", "carved from old stone and worn gold, with a small glowing gem"),
                  ("Arcane", "dark metal frame with purple and cyan magic glow and sparkles"),
                  ("Natural", "made from wood, leaves and a soft green glow"),
                  ("Royal", "polished gold with red and white details")]


def new_sheet(what: str, tex_kind: str = "item", count: int = SHEET_DEFAULT, size: int = 16, conv_id: str = "",
              name: str = "") -> dict[str, Any]:
    did = uuid.uuid4().hex[:16]
    d: dict[str, Any] = {"id": did, "kind": "sheet", "what": what.strip()[:600], "name": (name or what).strip()[:60],
                         "mode": "auto", "size": 32 if size > 16 else 16, "tex_kind": tex_kind, "state": "queued",
                         "status": "Starting…", "error": "", "log": [], "history": [], "created": time.time(), "say": "",
                         "drafts": [], "children": [], "ideas": [], "count": max(1, min(int(count), 6)),
                         "conversation_id": conv_id}
    save(d)
    return d


async def _ideas(d: dict[str, Any]) -> tuple[str, list[dict[str, str]]]:
    n = int(d.get("count") or SHEET_DEFAULT)
    try:
        got = await _ask(IDEAS_RULES, f"Make {n} design ideas for this Minecraft {d.get('tex_kind', 'item')}:\n{d['what']}",
                         None)
        ideas = [{"title": str(i.get("title") or "")[:40].strip(), "look": str(i.get("look") or "")[:240].strip()}
                 for i in (got.get("ideas") or []) if isinstance(i, dict) and i.get("look")]
        name = str(got.get("name") or "").strip()[:40]
    except Exception:  # noqa: BLE001 - a small model that can't answer in JSON still gets a sheet
        ideas, name = [], ""
    for t, look in FALLBACK_IDEAS:
        if len(ideas) >= n:
            break
        ideas.append({"title": t, "look": look})
    return name, ideas[:n]


async def _sheet_drafts(d: dict[str, Any], plan: dict[str, Any], children: list[dict[str, Any]]) -> None:
    """One picture model draft per design, queued together so the picture model loads once."""
    from . import gameart, images, pictures
    model = db.get_model(plan["image"]["id"])
    if not model:
        return
    lora = plan["image"].get("lora")
    words: list[str] = []
    if lora:
        lm = db.get_model(lora["id"]) or {}
        words = [w for w in ((lm.get("meta") or {}).get("trained_words") or []) if isinstance(w, str)][:3]
        words = list(dict.fromkeys([*words, "pixel art"]))
    jobs = []
    for c in children:
        p: dict[str, Any] = {"model_id": model["id"], "negative": NEG, "batch": 1, "seed": -1, "style": None,
                             "prompt": ", ".join([*words, c["idea"], TEXTURE_TAGS[d.get("tex_kind", "item")]]),
                             "loras": [{"id": lora["id"], "strength": 0.9}] if lora else [],
                             "character_ids": [], "people": "", "quick": True}
        pictures._size(p, model, "square", False)
        jobs.append(gameart._start_job(p)["id"])
    _image_jobs[d["id"]] = ",".join(jobs)
    for n, jid in enumerate(jobs):
        for _ in range(3600):
            j = images.manager.jobs.get(jid)
            if not j or j["state"] in ("done", "error", "cancelled"):
                break
            d["status"] = f"Drawing draft {n + 1} of {len(jobs)}: {j.get('status') or 'waiting'}"
            save(d)
            await asyncio.sleep(1.5)
        j = images.manager.jobs.get(jid) or {}
        paths = gameart._image_paths(j) if j.get("state") == "done" else []
        if not paths:
            continue
        c = load(children[n]["id"])
        data = await asyncio.to_thread(gameart.make_texture, paths[0], c.get("tex_kind", "item"), int(c["size"]), 16)
        (_folder(c["id"]) / "draft1.png").write_bytes(data)
        c["drafts"] = ["draft1.png"]
        set_grid(c, grid_from_png(data, int(c["size"])))
        save(c)
    _image_jobs.pop(d["id"], None)


async def _run_sheet(did: str) -> None:
    d = load(did)
    d.update(state="working", error="")
    _log(d, "Checking memory: can this PC run both models?", "running")
    try:
        plan = await asyncio.to_thread(check, "texture")
        d["plan"] = {"verdict": plan["verdict"], "notes": plan["notes"]}
        if plan["verdict"] == "none":
            raise RuntimeError(plan["chat"].get("reason") or "No chat model can run on this PC.")
        _log(d, "Memory check: " + (plan["notes"][0] if plan["notes"] else "the chat model designs by itself"))
        _log(d, "Thinking up different design ideas", "running")
        from .goals import _ensure_model
        await _ensure_model()
        name, ideas = await _ideas(d)
        d = load(did)
        if name and d["name"] == d["what"][:60]:
            d["name"] = name
        d["ideas"] = ideas
        _log(d, f"{len(ideas)} ideas: " + ", ".join(i["title"] or "idea" for i in ideas))
        children = []
        for i, idea in enumerate(ideas):
            c = new_design(NewIn(kind="texture", what=f"{d['what']}\nThis version: {idea['title']}: {idea['look']}"[:600],
                                 size=int(d["size"]), tex_kind=d.get("tex_kind", "item"), mode="chat",
                                 name=f"{d['name'][:30]}: {idea['title'] or f'idea {i + 1}'}"))
            c.update(parent=did, rounds=SHEET_ROUNDS)
            save(c)
            children.append({"id": c["id"], "idea": f"{d['name']}, {idea['look']}"})
        d["children"] = [c["id"] for c in children]
        save(d)
        # v1.0.3 a block Burrow knows starts painted as the real block; a blurry picture draft would only replace it
        children_drafted = [c for c in children if not load(c["id"]).get("starter")]
        if plan["verdict"] == "both" and children_drafted:
            _log(d, f"Drawing {len(children_drafted)} first drafts with {plan['image']['name']}", "running")
            try:
                await _sheet_drafts(d, plan, children_drafted)
                d = load(did)
                _log(d, "First drafts ready")
            except Exception as e:  # noqa: BLE001 - the chat model carries on without drafts
                d = load(did)
                _log(d, f"The picture model couldn't draw drafts ({str(getattr(e, 'detail', e))[:120]}); the chat "
                        "model designs them by itself", "error")
        for n, c in enumerate(children):
            d = load(did)
            _log(d, f"Designing version {n + 1} of {len(children)}: {ideas[n]['title']}", "running")
            await _run(c["id"], load(c["id"])["what"], True)
            d = load(did)
            d["updated"] = time.time()
            save(d)
            _write_preview(d)
        d = load(did)
        d["state"] = "done"
        _log(d, "Design sheet ready. Open any version to change it, or download it.")
        _write_preview(d)
    except asyncio.CancelledError:
        d = load(did)
        d["state"] = "stopped"
        _log(d, "Stopped", "error")
        raise
    except Exception as e:  # noqa: BLE001
        d = load(did)
        d.update(state="error", error=str(getattr(e, "detail", e))[:300])
        _log(d, "Stopped: " + d["error"], "error")
    finally:
        _tasks.pop(did, None)


def start_sheet(what: str, tex_kind: str = "item", count: int = SHEET_DEFAULT, conv_id: str = "",
                name: str = "") -> dict[str, Any]:
    d = new_sheet(what, tex_kind, count, 16, conv_id, name)
    _tasks[d["id"]] = config.background(_run_sheet(d["id"]))
    return d


def sheet_image(d: dict[str, Any]) -> Any:
    """Every version side by side: big pixels on a checkerboard, the real size next to it, and its name."""
    from PIL import Image, ImageDraw, ImageFont
    kids = []
    for cid in d.get("children") or []:
        try:
            kids.append(load(cid))
        except HTTPException:
            continue
    n = max(len(kids), int(d.get("count") or 1))
    # v0.88.3 (Ben: "hard to read the text and see the pictures until I click into them"): two columns for 2 or 4
    # versions so the sheet shows big in a chat card, clean pixels with no grid lines, and bigger names
    cols = 2 if n in (2, 4) else min(n, 3)
    rows = (n + cols - 1) // cols
    cell_w, cell_h, big = 320, 350, 256
    W, H = cols * cell_w + 20, rows * cell_h + 64
    im = Image.new("RGBA", (W, H), (30, 28, 34, 255))
    dr = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=24)
        small = ImageFont.load_default(size=20)
        tiny = ImageFont.load_default(size=14)
    except TypeError:  # older Pillow
        font = small = tiny = ImageFont.load_default()
    # v0.89.1: the title is shortened to fit the sheet (it was cut off at the edge: "design shee")
    name = str(d.get("name") or "Design")
    head = f"{name}: design sheet"
    while len(name) > 4 and dr.textlength(head, font=font) > W - 32:
        name = name[:-2].rstrip()
        head = f"{name}…: design sheet"
    dr.text((16, 16), head, fill=(240, 236, 228, 255), font=font)
    for i in range(n):
        x0, y0 = 10 + (i % cols) * cell_w, 56 + (i // cols) * cell_h
        dr.rounded_rectangle([x0 + 4, y0, x0 + cell_w - 6, y0 + cell_h - 10], 12, fill=(44, 41, 50, 255))
        k = kids[i] if i < len(kids) else None
        bx, by = x0 + 16, y0 + 14
        if k is None or not k.get("grid"):
            dr.text((bx + 80, by + 110), "waiting…", fill=(150, 146, 140, 255), font=small)
            continue
        g = grid_of(k)
        if is_block(k):  # v0.89.1: the block from a corner, with each face flat beside it
            fc = faces_of(k)
            cube = render_cube(fc, 224)
            im.paste(cube, (bx, by + 16), cube)
            fx = x0 + cell_w - 6 - 64 - 12
            for j, f in enumerate(FACES):
                face = Image.open(io.BytesIO(grid_png(fc[f], 4)))
                im.paste(face, (fx, by + j * 84), face)
                dr.text((fx, by + j * 84 + 64), f, fill=(170, 166, 160, 255), font=tiny)
        else:
            tex = render_texture(g, big, lines=False).resize((big, big), Image.NEAREST)
            im.paste(tex, (bx, by))
            real = Image.open(io.BytesIO(grid_png(g, 2)))
            im.paste(real, (x0 + cell_w - 6 - real.width - 14, by + big + 14), real)
        title = (k.get("name") or "").split(": ", 1)[-1][:20]
        state = "" if k.get("state") == "done" else " (working)" if k.get("state") in ("working", "queued") else ""
        dr.text((x0 + 16, by + big + 18), f"{i + 1}. {title}{state}", fill=(236, 232, 224, 255), font=small)
    return im


# ---------------------------------------------------------------------------------------------- chat requests

_MC = re.compile(r"\b(minecraft|mc|mods?|modpack|data ?pack|resource ?pack|fabric|forge|neoforge|bedrock|"
                 r"16 ?x ?16|32 ?x ?32)\b", re.I)
_LOOK = re.compile(r"\b(look(s|ed)? like|how (it|that|this|they) (could|would|might|should) look|examples?|concepts?|"
                   r"concept art|sketch(es)?|mock ?ups?|design(s|ed)?|design sheet|textures?|sprites?|icons?|pixel ?art|"
                   r"draw|show me|ideas? for (the|its|a) look|visuals?|appearance|variants?|versions?)\b", re.I)
_ASK = re.compile(r"\b(make|create|build|draw|design|show|give|generate|come up with|sketch|paint|can you|could you|"
                  r"i need|i want|i'd like|let's see|what (could|would|might) .{0,40}look)\b", re.I)
_CODEY = re.compile(r"\b(code|java|json|class|registr(y|er|ation)|crash(es|ed)?|error|exception|fix|recipe|loot ?table|"
                    r"mixin|compile|gradle|build\.gradle|how (do|to|can) i|why|explain|tutorial|install)\b", re.I)
_BUILDING = re.compile(r"\b(house|castle|tower|cabin|hut|temple|church|bridge|base|shop|barn|windmill|lighthouse|"
                       r"mansion|fort|fortress|village|cottage|palace|statue|building)\b", re.I)
_MODEL3D = re.compile(r"\b(3d|three[- ]d|block model|furniture|chair|table|lamp|bench|statue model)\b", re.I)
_BLOCKY = re.compile(r"\b(block|ore|stone|planks?|log|bricks?|tiles?|glass|wall|floor|leaves|sand|gravel|wool|"
                     r"portal frame block)\b", re.I)
# a block that DOES something is a mod (code), not a look
_BEHAVES = re.compile(r"\b(when|whenever|if you|that (can|will|does|makes?|gives?|spawns?|drops?|lets?)|explod\w*|"
                      r"teleport\w*|spawns?|drops?|redstone signal|right[- ]click|step(s|ped)? on|works?|functional|"
                      r"crafting recipe|gui|menu|inventory|machine)\b", re.I)
# "make a mod that adds…" is a coding job (the textures come with it), not a look
_MAKE_MOD = re.compile(r"\b(make|create|build|write|code|start)\s+(me\s+)?(a|an|my|the|this)\s+(\w+\s+){0,3}"
                       r"(mod|modpack|data ?pack|resource ?pack|add-?on)\b", re.I)
_COUNT = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "a couple": 2, "a few": 3}


def design_request(text: str) -> dict[str, Any] | None:
    """A chat message asking what a Minecraft thing could look like (or to draw / design one) → what to design.

    {"kind": "sheet"|"model"|"build", "what", "tex_kind", "count", "name"}. Questions about code, crashes and how-tos
    stay with the chat model. Works the same whatever chat model is loaded (it's decided before the model replies)."""
    t = (text or "").strip()
    if len(t) > 1200 or not _MC.search(t) or not _ASK.search(t) or _CODEY.search(t) or _MAKE_MOD.search(t):
        return None
    m = re.search(r"\b(?:called|named)\s+(?:the\s+)?[\"']?([A-Z][\w'-]*(?:\s+[A-Z][\w'-]*){0,3})", t)
    name = m.group(1) if m else ""
    if re.search(r"\b(build|built|make|design|create)\b", t, re.I) and _BUILDING.search(t) and \
            not re.search(r"\b(item|texture|icon|sprite)\b", t, re.I):
        return {"kind": "build", "what": t[:600], "tex_kind": "", "count": 1, "name": name}
    if _MODEL3D.search(t):
        return {"kind": "model", "what": t[:600], "tex_kind": "", "count": 1, "name": name}
    if (_BLOCKY.search(t) and not _LOOK.search(t) and not _BEHAVES.search(t) and len(t) < 300
            and not re.search(r"\b(online|search|look (it )?up|latest|set ?up|then|tutorial|guide|steps?)\b", t, re.I)):
        # v1.0.3 Ben: "make a minecraft grass block" went to the old picture texture maker and came back as a flat
        # green square. One block, all three faces, designed pixel by pixel, shown as a cube right in the chat.
        return {"kind": "texture", "what": t[:600], "tex_kind": "block", "count": 1, "name": name}
    if not _LOOK.search(t):
        return None
    count = SHEET_DEFAULT
    n = re.search(r"\b([2-6])\s+(examples?|ideas?|designs?|versions?|variants?|options?|concepts?|textures?)\b", t, re.I)
    if n:
        count = int(n.group(1))
    else:
        for word, k in _COUNT.items():
            if re.search(rf"\b{word}\s+(examples?|ideas?|designs?|versions?|variants?|options?|concepts?|textures?)\b", t, re.I):
                count = k
                break
    held = re.search(r"\b(held|hold|item|tool|weapon|sword|wand|staff|gem|ingot|food|potion|charm|amulet|key|orb|star)\b",
                     t, re.I)
    tex = "block" if _BLOCKY.search(t) and not held else "item"
    return {"kind": "sheet", "what": t[:600], "tex_kind": tex, "count": count, "name": name}
