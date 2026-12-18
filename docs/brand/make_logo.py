"""Makes every Burrow logo file from one spiral path (v1.0.2).

Run from the repo root:  python docs/brand/make_logo.py      (needs Playwright's Chromium and Pillow)

v1.0.2 (Ben): no centre dot, and a no-background version. The Windows icon (desktop/burrow.ico) and the browser tab icon
are now just the teal spiral on a see-through background; the phone/home-screen icons keep their dark tile because
phones need a filled square.
"""
from __future__ import annotations

import io
import math
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]


def spiral(turns: float = 2.6, r0: float = 2, r1: float = 25, steps: int = 260) -> str:
    """The even (Archimedean) spiral of batch 22 #1, with enough points that it is smooth at any size."""
    pts = []
    for i in range(steps + 1):
        t = i / steps
        a, r = t * turns * 2 * math.pi, r0 + (r1 - r0) * t
        pts.append(f"{32 + r * math.cos(a):.2f} {32 + r * math.sin(a):.2f}")
    return "M" + "L".join(pts)


TEAL, TILE, WHITE = "#3ec7b5", "#161718", "#f2f4f5"
SPIRAL = spiral()
# the spiral's own box (with its stroke) is about x 5-54, y 12-56: this square view centres it with no empty tile around it
TIGHT = "4.75 9.25 50 50"
# v1.0.4 (Ben): ONE line thickness everywhere, matching the logo inside Burrow (app, taskbar, tab, files), so the logo looks the same at every size
STROKE = 5  # the thickness of the logo inside Burrow, which Ben picked


def mark(color: str, width: float = STROKE, view: str = TIGHT) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}"><path d="{SPIRAL}" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def tile(width: float = STROKE) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="'
            f'{TILE}"/><g transform="translate(7.04 7.04) scale(0.78)"><path d="{SPIRAL}" fill="none" stroke="{TEAL}" '
            f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/></g></svg>')


def main() -> None:
    files = {
        "frontend/public/logo.svg": mark("currentColor"),
        "frontend/public/logo-small.svg": mark("currentColor"),
        "frontend/public/favicon.svg": mark(TEAL),
        "docs/brand/burrow-logo.svg": mark("currentColor"),
        "docs/brand/burrow-icon.svg": tile(),
        "docs/brand/burrow-logo-transparent.svg": mark(TEAL),
        "docs/brand/burrow-logo-white.svg": mark(WHITE),
    }
    for rel, svg in files.items():
        (ROOT / rel).write_text(svg + "\n", "utf-8")

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()

        def png(svg: str, size: int) -> Image.Image:
            page.set_viewport_size({"width": size, "height": size})
            page.set_content(f'<style>html,body{{margin:0;background:transparent}}svg{{display:block;width:{size}px;'
                             f'height:{size}px}}</style>{svg}')
            return Image.open(io.BytesIO(page.screenshot(omit_background=True))).convert("RGBA")

        png(tile(), 512).save(ROOT / "frontend/public/app-512.png")
        png(tile(), 192).save(ROOT / "frontend/public/app-192.png")
        png(tile(), 512).save(ROOT / "docs/brand/burrow-icon-512.png")
        png(mark(TEAL), 1024).save(ROOT / "docs/brand/burrow-logo-transparent-1024.png")
        png(mark(WHITE), 1024).save(ROOT / "docs/brand/burrow-logo-white-1024.png")
        # Windows icon: drawn at each size, same line thickness as everywhere else
        sizes = [256, 128, 64, 48, 32, 24, 16]
        frames = [png(mark(TEAL), s) for s in sizes]
        frames[0].save(ROOT / "desktop/burrow.ico", format="ICO", sizes=[(s, s) for s in sizes], append_images=frames[1:])
        browser.close()
    print("Logo files written.")


if __name__ == "__main__":
    main()
