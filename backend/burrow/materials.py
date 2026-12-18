"""v1.0.3 Minecraft-style starting materials for the Pixel Designer.

Ben asked for "a Minecraft grass block" and got one flat green square: the picture model's draft, shrunk to 16x16,
loses everything that makes a block read as Minecraft (the grass fringe over dirt, stone streaks, plank seams). These
little generators paint a real, tiling base for the common materials, the way Minecraft's own textures are built:
a handful of shades per material, light from the top-left, no blur. The chat model then refines it (moss, cracks,
a glow...) with its normal drawing steps, and a block it recognises starts with all three faces painted.
"""
from __future__ import annotations

import random
import re
from typing import Any

Color = tuple[int, int, int, int]
Grid = list[list[Any]]


def _c(h: str) -> Color:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)


def _pal(*hexes: str) -> list[Color]:
    return [_c(h) for h in hexes]


DIRT = _pal("#5b3d27", "#6b4831", "#79553a", "#866043", "#94704f")
GRASS = _pal("#4c7d27", "#5a8f2f", "#67a138", "#74b041", "#83bd4c")
STONE = _pal("#6b6b6b", "#767676", "#7f7f7f", "#888888", "#939393")
SAND = _pal("#cfc187", "#d8cc96", "#ded3a0", "#e6dcae")
GRAVEL = _pal("#5e5a58", "#6f6a67", "#7f7a76", "#8e8884", "#9a8f86", "#6d635b")
SNOW = _pal("#dfeeee", "#e9f5f5", "#f2fafa", "#ffffff")
PLANKS = _pal("#7d6136", "#8f7042", "#a2814f", "#b4925d")
BARK = _pal("#3f3020", "#4d3b26", "#5c472e", "#6a5436")
RINGS = _pal("#8f7042", "#a2814f", "#b4925d", "#c19f69")
BRICK = _pal("#8a4b3c", "#975545", "#a5604e", "#b06b58")
MORTAR = _pal("#9e978c", "#b0a99d")
LEAVES = _pal("#2f5a1b", "#3a6b22", "#467d2a", "#538f33")
COBBLE = _pal("#5c5c5c", "#6e6e6e", "#7f7f7f", "#8f8f8f", "#a0a0a0")
EDGE = _c("#454545")

ORES = {"diamond": "#5decf5", "gold": "#fcee4b", "iron": "#d8af93", "emerald": "#17dd62", "redstone": "#e01c1c",
        "lapis": "#2a52be", "coal": "#262626", "copper": "#e0734d", "amethyst": "#a46de0", "quartz": "#ece4da",
        "ruby": "#d01a3a", "sapphire": "#2457d6", "topaz": "#f2a33a", "mythril": "#7fd3e8", "silver": "#c9d3dc",
        "tin": "#b8c0c4", "uranium": "#59e04a", "obsidian": "#2a1840"}


def _shade(c: Color, f: float) -> Color:
    return (max(0, min(255, round(c[0] * f))), max(0, min(255, round(c[1] * f))), max(0, min(255, round(c[2] * f))), 255)


def _speckle(n: int, pal: list[Color], rnd: random.Random, weights: list[int] | None = None) -> Grid:
    """Each pixel one of the shades, middle shades most often (that's what keeps Minecraft dirt calm)."""
    w = weights or [1, 3, 4, 3, 1][: len(pal)] + [1] * max(0, len(pal) - 5)
    return [[rnd.choices(pal, w)[0] for _ in range(n)] for _ in range(n)]


def _clumps(g: Grid, pal: list[Color], rnd: random.Random, count: int, dark: bool = True) -> None:
    """Small 2-3 pixel clumps of the darkest (or lightest) shade, wrapping around the edges so the block tiles."""
    n = len(g)
    c = pal[0] if dark else pal[-1]
    for _ in range(count):
        x, y = rnd.randrange(n), rnd.randrange(n)
        for dx, dy in [(0, 0)] + rnd.sample([(1, 0), (0, 1), (-1, 0), (0, -1), (1, 1)], rnd.randint(1, 2)):
            g[(y + dy) % n][(x + dx) % n] = c


def dirt(n: int, rnd: random.Random) -> Grid:
    g = _speckle(n, DIRT, rnd)
    _clumps(g, DIRT, rnd, n // 2)
    _clumps(g, DIRT, rnd, n // 4, dark=False)
    return g


def grass_top(n: int, rnd: random.Random) -> Grid:
    g = _speckle(n, GRASS, rnd)
    _clumps(g, GRASS, rnd, n // 3)
    _clumps(g, GRASS, rnd, n // 3, dark=False)
    return g


def grass_side(n: int, rnd: random.Random) -> Grid:
    """Dirt with the grass hanging over the top edge in an uneven fringe, like the real grass block's side."""
    g = dirt(n, rnd)
    base = max(2, n * 3 // 16)  # 3 rows of solid grass on a 16x16
    prev = base
    for x in range(n):
        drip = base + rnd.choice([0, 0, 1, 1, 2, 3]) * max(1, n // 16)
        if abs(drip - prev) > 2 * max(1, n // 16):  # no long single-pixel icicles next to bare ones
            drip = (drip + prev) // 2
        prev = drip
        for y in range(drip):
            g[y][x] = rnd.choices(GRASS, [1, 3, 4, 3, 1])[0] if y < drip - 1 else GRASS[0]
    return g


def stone(n: int, rnd: random.Random) -> Grid:
    """Grey with short horizontal streaks of lighter and darker stone."""
    g = _speckle(n, STONE, rnd, [1, 3, 5, 3, 1])
    for _ in range(n // 2 + 2):
        y, x, ln = rnd.randrange(n), rnd.randrange(n), rnd.randint(2, max(3, n // 4))
        c = rnd.choice([STONE[0], STONE[-1], STONE[1]])
        for i in range(ln):
            g[y][(x + i) % n] = c
    return g


def sand(n: int, rnd: random.Random) -> Grid:
    return _speckle(n, SAND, rnd, [1, 4, 4, 2])


def gravel(n: int, rnd: random.Random) -> Grid:
    g = _speckle(n, GRAVEL[:4], rnd, [2, 3, 3, 2])
    for _ in range(n):  # pebbles: 2x2 blobs with a light top-left pixel
        x, y = rnd.randrange(n), rnd.randrange(n)
        c = rnd.choice(GRAVEL)
        for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            g[(y + dy) % n][(x + dx) % n] = c
        g[y][x] = _shade(c, 1.15)
    return g


def snow(n: int, rnd: random.Random) -> Grid:
    return _speckle(n, SNOW, rnd, [1, 3, 4, 2])


def planks(n: int, rnd: random.Random) -> Grid:
    """Four boards, each with a dark bottom seam, one cut where two planks meet, and a bit of grain."""
    g = _speckle(n, PLANKS[1:], rnd, [2, 5, 2])
    h = max(2, n // 4)
    for b in range(0, n, h):
        for x in range(n):
            g[min(n - 1, b + h - 1)][x] = PLANKS[0]
        cut = rnd.randrange(n)
        for y in range(b, min(n, b + h - 1)):
            g[y][cut] = PLANKS[0]
        for _ in range(2):  # grain streaks
            y, x = b + rnd.randrange(max(1, h - 1)), rnd.randrange(n)
            for i in range(rnd.randint(3, max(4, n // 3))):
                if g[y][(x + i) % n] != PLANKS[0]:
                    g[y][(x + i) % n] = PLANKS[1]
    return g


def log_side(n: int, rnd: random.Random) -> Grid:
    """Bark: vertical stripes of dark brown that run the whole height, broken here and there."""
    cols = [rnd.choices(BARK, [2, 3, 3, 2])[0] for _ in range(n)]
    g = [[cols[x] for x in range(n)] for _ in range(n)]
    for _ in range(n * 2):
        x, y = rnd.randrange(n), rnd.randrange(n)
        c = rnd.choice(BARK)
        for i in range(rnd.randint(1, 3)):
            g[(y + i) % n][x] = c
    return g


def log_top(n: int, rnd: random.Random) -> Grid:
    """The cut end: growth rings round the middle, a one-pixel bark rim."""
    m = (n - 1) / 2
    g: Grid = []
    for y in range(n):
        row = []
        for x in range(n):
            if x in (0, n - 1) or y in (0, n - 1):
                row.append(rnd.choice(BARK[:3]))
                continue
            r = max(abs(x - m), abs(y - m)) * 0.6 + ((x - m) ** 2 + (y - m) ** 2) ** 0.5 * 0.4
            ring = int(r) % 4
            c = RINGS[[1, 2, 3, 2][ring]]
            row.append(_shade(c, 0.94) if rnd.random() < 0.15 else c)
        g.append(row)
    return g


def bricks(n: int, rnd: random.Random) -> Grid:
    """Rows of bricks with light mortar lines, every other row shifted by half a brick."""
    g = _speckle(n, BRICK, rnd, [1, 3, 3, 1])
    h, w = max(2, n // 4), max(4, n // 2)
    for r, y0 in enumerate(range(0, n, h)):
        for x in range(n):
            g[min(n - 1, y0 + h - 1)][x] = rnd.choice(MORTAR)
        off = 0 if r % 2 == 0 else w // 2
        for x in range(off, n + off, w):
            for y in range(y0, min(n, y0 + h - 1)):
                g[y][x % n] = rnd.choice(MORTAR)
            if y0 < n:  # light top-left corner on each brick
                g[y0][(x + 1) % n] = BRICK[-1]
    return g


def cobblestone(n: int, rnd: random.Random) -> Grid:
    """Rounded stones of different greys with dark gaps between them (cells that wrap so the block tiles)."""
    pts = [(rnd.uniform(0, n), rnd.uniform(0, n), rnd.choice(COBBLE[1:])) for _ in range(max(6, n * 10 // 16))]

    def near(x: float, y: float) -> tuple[float, float, Any]:
        best = []
        for px, py, c in pts:
            dx = min(abs(x - px), n - abs(x - px))
            dy = min(abs(y - py), n - abs(y - py))
            best.append((dx * dx + dy * dy, c, px, py))
        best.sort(key=lambda t: t[0])
        return best[0][0], best[1][0], best[0]

    g: Grid = []
    for y in range(n):
        row = []
        for x in range(n):
            d1, d2, (_, c, px, py) = near(x + 0.5, y + 0.5)
            if d2 ** 0.5 - d1 ** 0.5 < 0.9:
                row.append(EDGE)
            else:
                lit = (x + 0.5 - px) + (y + 0.5 - py) < -1.2  # the top-left of each stone catches the light
                row.append(_shade(c, 1.12) if lit else c)
        g.append(row)
    return g


def leaves(n: int, rnd: random.Random) -> Grid:
    g = _speckle(n, LEAVES, rnd, [2, 3, 3, 2])
    _clumps(g, [_c("#1f3d12")], rnd, n // 2)
    return g


def ore(n: int, rnd: random.Random, color: Color, base: Grid | None = None) -> Grid:
    """Stone (or the given base) with 3-4 small clusters of the ore, each with a light and a dark pixel."""
    g = base or stone(n, rnd)
    light, dark = _shade(color, 1.25), _shade(color, 0.7)
    for _ in range(max(3, n * 4 // 16)):
        x, y = rnd.randrange(1, n - 2), rnd.randrange(1, n - 2)
        cells = [(0, 0), (1, 0), (0, 1), (1, 1), (2, 1), (1, 2)]
        for dx, dy in rnd.sample(cells, rnd.randint(3, 5)):
            g[y + dy][x + dx] = color
        g[y][x] = light
        g[min(n - 1, y + 2)][min(n - 1, x + 1)] = dark
    return g


MATERIALS: dict[str, Any] = {
    "dirt": dirt, "grass_top": grass_top, "grass_side": grass_side, "stone": stone, "sand": sand, "gravel": gravel,
    "snow": snow, "planks": planks, "log_side": log_side, "log_top": log_top, "bricks": bricks,
    "cobblestone": cobblestone, "leaves": leaves, "ore": None,
}


def tint(g: Grid, to: Color) -> None:
    """Move the whole texture's colour toward another one, keeping its light and dark shades (purple stone…)."""
    cols = [c for row in g for c in row if c is not None]
    if not cols:
        return
    avg = [sum(c[i] for c in cols) / len(cols) for i in range(3)]
    lum = max(1.0, sum(avg) / 3)
    for row in g:
        for x, c in enumerate(row):
            if c is not None:
                f = (sum(c[:3]) / 3) / lum
                row[x] = _shade(to, f)


def make(name: str, n: int = 16, seed: int = 0, color: Color | None = None) -> Grid:
    """A material by name. "ore" uses color for the ore; any other material is tinted toward color when it's given."""
    rnd = random.Random(seed or 7)
    name = name.lower().strip()
    if name == "ore":
        return ore(n, rnd, color or _c(ORES["diamond"]))
    fn = MATERIALS.get(name)
    if not fn:
        raise ValueError(f"'{name}' isn't a material. Materials: {', '.join(MATERIALS)}")
    g = fn(n, rnd)
    if color:
        tint(g, color)
    return g


# ---------------------------------------------------------------------------------------------- whole blocks

def _ore_color(text: str) -> Color | None:
    for k, h in ORES.items():
        if re.search(rf"\b{k}\b", text, re.I):
            return _c(h)
    return None


def starter(what: str, n: int = 16, seed: int = 0) -> tuple[str, dict[str, Grid]] | None:
    """A block Burrow recognises in the request → (what it is, {side, top, bottom}), painted as a real block.
    None when it's something new: then the chat model (and the picture model's draft) start from scratch."""
    t = what.lower()
    rnd_seed = seed or 11
    def m(name: str, s: int = 0, color: Color | None = None) -> Grid:
        return make(name, n, rnd_seed + s, color)
    if re.search(r"\bore\b", t):
        col = _ore_color(t) or _c(ORES["diamond"])
        base = "deepslate" if "deepslate" in t else "stone"
        side = ore(n, random.Random(rnd_seed), col, m("stone", 0, _c("#4d4d55")) if base == "deepslate" else None)
        return (f"{base} ore", {"side": side, "top": [list(r) for r in side], "bottom": [list(r) for r in side]})
    if re.search(r"\bgrass\b", t) and not re.search(r"\b(tall grass|grass plant|fern)\b", t):
        return ("grass block", {"side": m("grass_side"), "top": m("grass_top", 1), "bottom": m("dirt", 2)})
    if re.search(r"\bpodzol|mycelium\b", t):
        top = m("grass_top", 1, _c("#6a4a2a") if "podzol" in t else _c("#7a6a80"))
        side = m("grass_side")
        band = max(2, n * 3 // 16)
        for y in range(band + 1):
            for x in range(n):
                if side[y][x] in GRASS:
                    side[y][x] = top[y][x]
        return ("block", {"side": side, "top": top, "bottom": m("dirt", 2)})
    if re.search(r"\bsnowy?\b", t) and re.search(r"\b(grass|dirt)\b", t) is None:
        return ("snow block", {k: m("snow", i) for i, k in enumerate(("side", "top", "bottom"))})
    if re.search(r"\b(log|trunk|wood block)\b", t):
        return ("log", {"side": m("log_side"), "top": m("log_top", 1), "bottom": m("log_top", 1)})
    if re.search(r"\b(planks?|wooden block)\b", t):
        p = m("planks")
        return ("planks", {"side": p, "top": [list(r) for r in p], "bottom": [list(r) for r in p]})
    if re.search(r"\bbricks?\b", t):
        p = m("bricks")
        return ("bricks", {"side": p, "top": [list(r) for r in p], "bottom": [list(r) for r in p]})
    if re.search(r"\bcobble(stone)?\b", t):
        p = m("cobblestone")
        return ("cobblestone", {"side": p, "top": [list(r) for r in p], "bottom": [list(r) for r in p]})
    for name, rx in (("dirt", r"\bdirt\b"), ("sand", r"\bsand\b"), ("gravel", r"\bgravel\b"),
                     ("leaves", r"\bleaves\b"), ("stone", r"\bstone\b")):
        if re.search(rx, t):
            p = m(name)
            return (name, {"side": p, "top": [list(r) for r in p], "bottom": [list(r) for r in p]})
    return None
