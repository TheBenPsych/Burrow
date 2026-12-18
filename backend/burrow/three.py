"""v0.70.0 3D.

- Colours on 3D shapes: every new 3D figure, prop and scan is painted from its picture (the engine makes the shape
  only), front and back.
- 3D props and level kits: describe a theme ("dungeon") and the parts, Burrow draws each one and turns it into a
  coloured 3D model, one at a time on the graphics card with the usual fit checks.
- 3D materials: any picture or description as a seamless material (colour, normal, height, roughness and shadow
  maps) for Blender, Unity, Unreal or Godot, with a preview ball.
- Rigged 3D characters: a 3D figure gets a skeleton (from the pose in its picture), skin weights and wave, idle and
  walk animations, as one GLB that game engines and Blender open.
- Scan real objects into 3D: photos of a real thing (front, and if you like left, back and right) into a 3D model.
- 3D printing helper: check any STL, OBJ or GLB (size, holes, overhangs, filament and cost), repair it, flatten the
  bottom and scale it to the height you want.
- Skybox maker: a 360 sky or scene as a panorama and the six cube sides game engines want.
- 3D to sprites: any 3D model drawn from 8 sides as a sprite sheet (optionally as pixel art).
- 2D puppet from a picture: a character cut into body parts with joints, as layers, a rig file, a moving preview
  page and an animated GIF.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import struct
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import config, meshkit
from .engine_jobs import Context, Graph, JobError, Kit, manager, output_path, register

router = APIRouter()


def _zip(files: dict[str, bytes], name: str) -> Response:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    safe = re.sub(r"[^A-Za-z0-9 _-]", "", name).strip() or "burrow-3d"
    return Response(b.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{safe}.zip"'})


def _png(im: Any) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


# ---------------------------------------------------------------------------------------------- colours from the picture

def paint(verts: np.ndarray, rgba: Any) -> np.ndarray:
    """Vertex colours (N×3, 0..1) from a front picture of the thing (trimmed, see-through around it). The shape is
    seen from the front: x across, y up. Points on the back take the mirrored front colours, slightly darker."""
    a = np.asarray(rgba.convert("RGBA")).astype(np.float32) / 255
    h, w = a.shape[:2]
    lo, hi = verts.min(axis=0), verts.max(axis=0)
    span = np.maximum(hi - lo, 1e-6)
    u = (verts[:, 0] - lo[0]) / span[0]
    v = 1 - (verts[:, 1] - lo[1]) / span[1]
    px = np.clip((u * (w - 1)).astype(int), 0, w - 1)
    py = np.clip((v * (h - 1)).astype(int), 0, h - 1)
    col = a[py, px, :3]
    alpha = a[py, px, 3]
    if (alpha < 0.5).any():  # points just outside the outline: take the nearest solid colour along the row
        import cv2
        solid = (a[..., 3] > 0.5).astype(np.uint8)
        if solid.any():
            _d, lab = cv2.distanceTransformWithLabels(1 - solid, cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL)
            ys, xs = np.nonzero(solid)
            where = np.zeros((lab.max() + 1, 2), int)
            where[lab[ys, xs]] = np.stack([ys, xs], 1)
            near = where[lab[py, px]]
            col = np.where((alpha < 0.5)[:, None], a[near[:, 0], near[:, 1], :3], col)
    back = verts[:, 2] < (lo[2] + hi[2]) / 2
    col = np.where(back[:, None], col * 0.85, col)
    return col.astype(np.float32)


def paint_glb(path: Path, rgba: Any) -> None:
    from .figure import glb_mesh
    v, t = glb_mesh(path.read_bytes())
    path.write_bytes(meshkit.write_glb(v, t, paint(v, rgba)))


# ---------------------------------------------------------------------------------------------- props and level kits

PROP_STYLE = ("single game prop, 3d render, three-quarter view, whole object in view, centered, plain white "
              "background, no ground, soft even light, clean shapes")
KITS = {
    "dungeon": ["stone wall section", "stone floor tile", "wooden door", "wall torch", "treasure chest", "barrel", "skull pile"],
    "forest": ["pine tree", "oak tree", "mossy rock", "tree stump", "bush", "mushroom cluster", "fallen log"],
    "sci-fi": ["metal wall panel", "floor grate", "sliding door", "computer console", "supply crate", "cable spool", "light pillar"],
    "village": ["small cottage", "market stall", "well", "wooden fence", "haystack", "cart", "lamp post"],
    "cozy room": ["bed", "armchair", "bookshelf", "desk", "potted plant", "rug", "floor lamp"],
}


class PropsIn(BaseModel):
    theme: str = Field("", max_length=80)
    items: list[str] = Field(..., min_length=1, max_length=12)
    style: str = Field("", max_length=120)  # e.g. "low poly", "hand painted", "realistic"
    model_id: str = ""


_kits: dict[str, dict[str, Any]] = {}


async def _wait_image(jid: str) -> dict[str, Any] | None:
    from . import images
    for _ in range(3600):
        j = images.manager.jobs.get(jid)
        if not j or j["state"] in ("done", "error", "cancelled"):
            return j
        await asyncio.sleep(2)
    return None


async def _wait_engine(jid: str) -> dict[str, Any] | None:
    for _ in range(3600):
        j = manager.get(jid)
        if not j or j["state"] in ("done", "error", "cancelled"):
            return j
        await asyncio.sleep(2)
    return None


async def _run_kit(kit: dict[str, Any], body: PropsIn) -> None:
    from . import figure
    from .main import ImageJobIn, start_image_job
    from .studio import _default_model
    model = body.model_id or _default_model()
    for item in kit["items"]:
        if kit.get("stop"):
            item["state"] = "stopped"
            continue
        try:
            item["state"] = "drawing"
            look = ", ".join(x for x in (body.style.strip(), body.theme.strip()) if x)
            j = await start_image_job(ImageJobIn(model_id=model, prompt=f"{PROP_STYLE}, {item['name']}" + (f", {look}" if look else ""),
                                                 negative="text, watermark, multiple objects, cropped, people", width=1024, height=1024))
            done = await _wait_image(j["id"])
            if not done or done["state"] != "done" or not done.get("images"):
                raise JobError((done or {}).get("error") or "The picture wasn't made.", "no_image")
            item["image_id"] = done["images"][0]["id"]
            item["state"] = "shaping"
            fj = figure.start_figure(figure.FigureIn(image_id=item["image_id"], height_mm=100))
            end = await _wait_engine(fj["id"])
            if not end or end["state"] != "done":
                raise JobError((end or {}).get("error") or "The 3D shape wasn't made.", "no_shape")
            item.update(state="done", figure_id=end["result"]["id"])
        except Exception as e:  # noqa: BLE001 - one part failing doesn't stop the kit
            item.update(state="error", error=str(getattr(e, "detail", e))[:200])
    kit["state"] = "done"


@router.post("/api/3d/props")
async def api_props(body: PropsIn) -> dict[str, Any]:
    from . import figure
    from . import shape3d
    if not (figure.FIGURE.ready() or shape3d.TRELLIS.ready()):  # v0.99.0 either 3D model will do
        raise HTTPException(409, "Get a 3D model first (3D page → Get it).")
    kid = uuid.uuid4().hex[:10]
    kit = {"id": kid, "theme": body.theme, "state": "running", "at": time.time(),
           "items": [{"name": n.strip()[:80], "state": "waiting"} for n in body.items if n.strip()]}
    _kits[kid] = kit
    config.background(_run_kit(kit, body))
    return kit


@router.get("/api/3d/props/{kid}")
def api_kit(kid: str) -> dict[str, Any]:
    if kid not in _kits:
        raise HTTPException(404, "No such kit.")
    return _kits[kid]


@router.post("/api/3d/props/{kid}/stop")
def api_kit_stop(kid: str) -> dict[str, bool]:
    if kid in _kits:
        _kits[kid]["stop"] = True
    return {"ok": True}


@router.get("/api/3d/props/{kid}/zip")
def api_kit_zip(kid: str) -> Response:
    from . import figure
    kit = _kits.get(kid)
    if not kit:
        raise HTTPException(404, "No such kit.")
    files = {}
    for it in kit["items"]:
        f = figure.get(it.get("figure_id", "")) if it.get("figure_id") else None
        if f and (figure.FIG_DIR / f["file"]).exists():
            slug = re.sub(r"[^a-z0-9]+", "-", it["name"].lower()).strip("-") or "part"
            files[f"{slug}.glb"] = (figure.FIG_DIR / f["file"]).read_bytes()
    if not files:
        raise HTTPException(400, "No parts are finished yet.")
    return _zip(files, f"{kit['theme'] or 'level'} kit")


@router.get("/api/3d/options")
def api_options() -> dict[str, Any]:
    return {"kits": KITS, "scan_ready": SCAN.ready()}


# ---------------------------------------------------------------------------------------------- materials

def seamless(im: Any, blend: float = 0.18) -> Any:
    """Make a picture tile without visible seams: the edges are blended with the opposite side."""
    from PIL import Image
    a = np.asarray(im.convert("RGB")).astype(np.float32)
    h, w = a.shape[:2]
    rolled = np.roll(np.roll(a, w // 2, axis=1), h // 2, axis=0)
    yy, xx = np.mgrid[0:h, 0:w]
    dx = np.minimum(xx, w - 1 - xx) / (w * blend)
    dy = np.minimum(yy, h - 1 - yy) / (h * blend)
    m = np.clip(np.minimum(dx, dy), 0, 1)[..., None]  # 1 in the middle (original), 0 at the edges (rolled copy)
    return Image.fromarray((a * m + rolled * (1 - m)).astype(np.uint8))


def _wrapped(fn: Any, a: np.ndarray, pad: int) -> np.ndarray:
    """Run an OpenCV filter as if the picture repeated on every side (so the maps tile too)."""
    p = np.pad(a, pad, mode="wrap")
    return fn(p)[pad:-pad, pad:-pad]


def material_maps(im: Any, strength: float = 1.0, metal: bool = False, size: int = 1024) -> dict[str, Any]:
    import cv2
    from PIL import Image
    base = seamless(im.convert("RGB").resize((size, size), Image.LANCZOS))
    g = np.asarray(base.convert("L")).astype(np.float32) / 255
    big = _wrapped(lambda x: cv2.GaussianBlur(x, (0, 0), size / 24), g, size // 4)
    height = np.clip(0.5 + (g - big) * 1.6, 0, 1)
    height = _wrapped(lambda x: cv2.GaussianBlur(x, (0, 0), 1.0), height, 8)
    gx = _wrapped(lambda x: cv2.Sobel(x, cv2.CV_32F, 1, 0, ksize=3), height, 4)
    gy = _wrapped(lambda x: cv2.Sobel(x, cv2.CV_32F, 0, 1, ksize=3), height, 4)
    k = 4.0 * strength
    n = np.dstack([-gx * k, gy * k, np.ones_like(g)])  # OpenGL style (green up), as Blender and Godot expect
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    normal = ((n * 0.5 + 0.5) * 255).astype(np.uint8)
    ao = np.clip(1 - np.maximum(0, _wrapped(lambda x: cv2.GaussianBlur(x, (0, 0), size / 64), height, size // 8) - height) * 3, 0, 1)
    rough = np.clip(0.55 + (0.5 - g) * 0.6 + (0.15 if not metal else -0.3), 0.05, 1)
    out = {"color": base, "normal": Image.fromarray(normal), "height": Image.fromarray((height * 255).astype(np.uint8)),
           "roughness": Image.fromarray((rough * 255).astype(np.uint8)), "ao": Image.fromarray((ao * 255).astype(np.uint8))}
    out["metallic"] = Image.new("L", (size, size), 255 if metal else 0)
    return out


def ball(maps: dict[str, Any], size: int = 384) -> Any:
    """A preview: the material on a lit ball."""
    from PIL import Image
    yy, xx = np.mgrid[-1:1:size * 1j, -1:1:size * 1j]
    r2 = xx ** 2 + yy ** 2
    inside = r2 <= 1
    z = np.sqrt(np.clip(1 - r2, 0, 1))
    u = ((np.arctan2(xx, z) / np.pi + 1) / 2 * 2) % 1
    v = (np.arccos(np.clip(-yy, -1, 1)) / np.pi)
    col = np.asarray(maps["color"]).astype(np.float32) / 255
    nm = np.asarray(maps["normal"]).astype(np.float32) / 255 * 2 - 1
    H, W = col.shape[:2]
    px, py = (u * (W - 1)).astype(int), (v * (H - 1)).astype(int)
    c = col[py, px]
    tn = nm[py, px]
    nrm = np.dstack([xx + tn[..., 0] * 0.4, -yy + tn[..., 1] * 0.4, z])
    nrm /= np.linalg.norm(nrm, axis=2, keepdims=True) + 1e-9
    light = np.array([-0.5, 0.6, 0.65])
    light /= np.linalg.norm(light)
    diff = np.clip((nrm * light).sum(axis=2), 0, 1)
    out = c * (0.25 + 0.75 * diff)[..., None]
    img = np.zeros((size, size, 4), np.uint8)
    img[..., :3] = np.clip(out * 255, 0, 255).astype(np.uint8)
    img[..., 3] = inside * 255
    return Image.fromarray(img)


class MaterialIn(BaseModel):
    image_id: str = ""
    strength: float = Field(1.0, ge=0.2, le=3)
    metal: bool = False
    size: int = Field(1024, ge=256, le=2048)
    name: str = Field("material", max_length=40)


MATERIAL_README = (b"color.png = Base Color / Albedo.  normal.png = Normal map (OpenGL, green up: Blender, Godot, Unity; in "
                   b"Unreal tick Flip Green Channel).  height.png = Height / Displacement.  roughness.png = Roughness.  "
                   b"ao.png = Ambient Occlusion.  metallic.png = Metallic.  All of them tile without seams.\r\n")


@router.post("/api/3d/material")
def api_material(body: MaterialIn) -> Response:
    from .studio import _img
    _im, pic = _img(body.image_id)
    maps = material_maps(pic, body.strength, body.metal, body.size)
    files = {f"{k}.png": _png(v) for k, v in maps.items()}
    files["preview.png"] = _png(ball(maps))
    files["README.txt"] = MATERIAL_README
    return _zip(files, body.name)


@router.post("/api/3d/material/preview")
def api_material_preview(body: MaterialIn) -> Response:
    from .studio import _img
    _im, pic = _img(body.image_id)
    return Response(_png(ball(material_maps(pic, body.strength, body.metal, 512))), media_type="image/png")


class DrawMaterialIn(BaseModel):
    what: str = Field(..., min_length=2, max_length=200)
    model_id: str = ""


@router.post("/api/3d/material/draw")
async def api_material_draw(body: DrawMaterialIn) -> dict[str, Any]:
    from .main import ImageJobIn, start_image_job
    from .studio import _default_model
    return await start_image_job(ImageJobIn(
        model_id=body.model_id or _default_model(), width=1024, height=1024,
        prompt=f"seamless tileable texture of {body.what}, flat top-down view, even lighting, no shadows, high detail, fills the whole picture",
        negative="perspective, objects, horizon, text, watermark, vignette, frame, border"))


# ---------------------------------------------------------------------------------------------- rigged characters

# (name, parent, OpenPose point(s) it sits at: one index, or two to take the middle)
BONES = [("hips", "", (8, 11)), ("spine", "hips", None), ("neck", "spine", (1,)), ("head", "neck", (0,)),
         ("shoulder.R", "spine", (2,)), ("elbow.R", "shoulder.R", (3,)), ("hand.R", "elbow.R", (4,)),
         ("shoulder.L", "spine", (5,)), ("elbow.L", "shoulder.L", (6,)), ("hand.L", "elbow.L", (7,)),
         ("hip.R", "hips", (8,)), ("knee.R", "hip.R", (9,)), ("foot.R", "knee.R", (10,)),
         ("hip.L", "hips", (11,)), ("knee.L", "hip.L", (12,)), ("foot.L", "knee.L", (13,))]


def _pose_points(rgba: Any) -> list[tuple[float, float] | None]:
    """The 18 body points in the picture, as 0..1 of its width and height (a standing guess when no person is found)."""
    from . import pose
    w, h = rgba.size
    try:
        if pose.have_model() or pose.fetch():
            from PIL import Image
            flat = Image.new("RGB", rgba.size, (255, 255, 255))
            flat.paste(rgba, (0, 0), rgba)
            b = io.BytesIO()
            flat.save(b, "PNG")
            people, _boxes, _size = pose.detect(b.getvalue(), max_people=1)
            if people:
                pts = [(p[0] / w, p[1] / h) if p is not None else None for p in people[0]]
                if sum(p is not None for p in pts) >= 10:
                    return pts
    except Exception:  # noqa: BLE001
        pass
    return _pose_points_default(h / max(w, 1))


def rig(verts: np.ndarray, pts: list[tuple[float, float] | None]) -> dict[str, Any]:
    """Joints placed inside the mesh from the picture's pose, and each vertex tied to its two nearest bones."""
    lo, hi = verts.min(axis=0), verts.max(axis=0)
    mid_z = float(np.median(verts[:, 2]))

    def at(idx: tuple[int, ...] | None) -> np.ndarray | None:
        got = [pts[i] for i in (idx or ()) if i < len(pts) and pts[i] is not None]
        if not got:
            return None
        u = sum(g[0] for g in got) / len(got)
        v = sum(g[1] for g in got) / len(got)
        x = lo[0] + u * (hi[0] - lo[0])
        y = hi[1] - v * (hi[1] - lo[1])
        near = np.abs(verts[:, 0] - x) + np.abs(verts[:, 1] - y) < 0.05 * float(np.ptp(verts[:, 1]))
        z = float(verts[near, 2].mean()) if near.any() else mid_z
        return np.array([x, y, z], np.float32)

    pos: dict[str, np.ndarray] = {}
    for name, parent, idx in BONES:
        p = at(idx)
        if p is None and name == "spine":
            hp, nk = pos.get("hips"), at((1,))
            p = (hp + nk) / 2 if hp is not None and nk is not None else None
        if p is None:
            p = pos.get(parent, np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, mid_z], np.float32)).copy()
            p[1] -= 0.05 * (hi[1] - lo[1])
        pos[name] = p
    names = [b[0] for b in BONES]
    parents = {b[0]: b[1] for b in BONES}
    # bone segments from each joint to its child (end joints: a short stub)
    segs = []
    for k, n in enumerate(names):
        kids = [c for c in names if parents[c] == n]
        end = np.mean([pos[c] for c in kids], axis=0) if kids else pos[n] + (pos[n] - pos[parents[n]]) * 0.5 if parents[n] else pos[n]
        segs.append((k, pos[n], end))
    d = np.zeros((len(verts), len(segs)), np.float32)
    for k, a, b in segs:
        ab = b - a
        t = np.clip(((verts - a) @ ab) / max(float(ab @ ab), 1e-9), 0, 1)
        d[:, k] = np.linalg.norm(verts - (a + t[:, None] * ab), axis=1)
    two = np.argsort(d, axis=1)[:, :2]
    dd = np.take_along_axis(d, two, axis=1)
    w = 1 / np.maximum(dd, 1e-4) ** 4
    w /= w.sum(axis=1, keepdims=True)
    idx4 = np.zeros((len(verts), 4), np.uint16)
    w4 = np.zeros((len(verts), 4), np.float32)
    idx4[:, :2], w4[:, :2] = two, w
    return {"joints": [{"name": n, "parent": parents[n], "pos": pos[n].tolist()} for n in names], "indices": idx4, "weights": w4}


def animations() -> list[dict[str, Any]]:
    q0 = meshkit.quat((0, 0, 1), 0)
    times = [0, 0.5, 1.0, 1.5, 2.0]
    wave = {"shoulder.R": [q0, meshkit.quat((0, 0, 1), 150), meshkit.quat((0, 0, 1), 150), meshkit.quat((0, 0, 1), 150), q0],
            "elbow.R": [q0, meshkit.quat((0, 0, 1), 25), meshkit.quat((0, 0, 1), -25), meshkit.quat((0, 0, 1), 25), q0]}
    idle = {"spine": [q0, meshkit.quat((1, 0, 0), 3), q0, meshkit.quat((1, 0, 0), -2), q0],
            "head": [q0, meshkit.quat((0, 1, 0), 8), q0, meshkit.quat((0, 1, 0), -8), q0]}
    sw = 28
    walk = {"hip.R": [meshkit.quat((1, 0, 0), sw), meshkit.quat((1, 0, 0), -sw), meshkit.quat((1, 0, 0), sw), meshkit.quat((1, 0, 0), -sw), meshkit.quat((1, 0, 0), sw)],
            "hip.L": [meshkit.quat((1, 0, 0), -sw), meshkit.quat((1, 0, 0), sw), meshkit.quat((1, 0, 0), -sw), meshkit.quat((1, 0, 0), sw), meshkit.quat((1, 0, 0), -sw)],
            "shoulder.R": [meshkit.quat((1, 0, 0), -sw * 0.7), meshkit.quat((1, 0, 0), sw * 0.7), meshkit.quat((1, 0, 0), -sw * 0.7), meshkit.quat((1, 0, 0), sw * 0.7), meshkit.quat((1, 0, 0), -sw * 0.7)],
            "shoulder.L": [meshkit.quat((1, 0, 0), sw * 0.7), meshkit.quat((1, 0, 0), -sw * 0.7), meshkit.quat((1, 0, 0), sw * 0.7), meshkit.quat((1, 0, 0), -sw * 0.7), meshkit.quat((1, 0, 0), sw * 0.7)]}
    return [{"name": "Wave", "times": times, "joints": wave}, {"name": "Idle", "times": times, "joints": idle},
            {"name": "Walk", "times": times, "joints": walk}]


class RigIn(BaseModel):
    figure_id: str
    max_triangles: int = Field(60000, ge=5000, le=300000)


@router.post("/api/3d/rig")
def api_rig(body: RigIn) -> dict[str, Any]:
    from . import figure
    f = figure.get(body.figure_id)
    if not f or not (figure.FIG_DIR / f["file"]).exists():
        raise HTTPException(404, "That 3D figure is gone.")
    v, t = figure.glb_mesh((figure.FIG_DIR / f["file"]).read_bytes())
    v, t = meshkit.weld(v, t)
    _im, path = figure._picture(f["image_id"]) if f.get("image_id") else (None, None)
    rgba = figure.cut_out(path) if path else None
    cols = paint(v, rgba) if rgba is not None else None
    v, t, cols = meshkit.simplify(v, t, body.max_triangles, cols)
    pts = _pose_points(rgba) if rgba is not None else _pose_points_default(float(np.ptp(v[:, 1]) / max(np.ptp(v[:, 0]), 1e-6)))
    sk = rig(v, pts)
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}-rigged.glb"
    (figure.FIG_DIR / name).write_bytes(meshkit.write_glb(v, t, cols, sk, animations()))
    rec = figure.add("rigged", name, f.get("image_id") or "", f.get("character_id") or "", f"{f.get('title') or 'Figure'} (rigged)",
                     {"from": f["id"], "joints": len(sk["joints"]), "animations": ["Wave", "Idle", "Walk"], "triangles": int(len(t))})
    return rec


def _pose_points_default(aspect: float = 2.0) -> list[tuple[float, float] | None]:
    """A person standing straight, filling a picture `aspect` times taller than wide."""
    from . import pose
    return [(0.5 + x * aspect * 0.96, 0.02 + y * 0.96) for x, y in pose.STAND]


# ---------------------------------------------------------------------------------------------- scan real objects

SCAN = register(Kit(
    "scan3d", "3D from photos",
    {"ckpt": {"repo": "Comfy-Org/hunyuan3D_2.0_repackaged", "path": "split_files/hunyuan3d-dit-v2-mv_fp16.safetensors",
              "kind": "checkpoint", "size_mb": 4930, "label": "Hunyuan3D 2.0 multi-view (photos from several sides to 3D)"}},
    licence="Tencent Hunyuan 3D 2.0 Community licence (free for personal use; not licensed in the EU, UK or South Korea)",
    need_mb=lambda p: {"need_mb": 12000, "min_mb": 9000}, ram_mb=8000,
    about="Turns photos of a real object from the front (and left, back, right) into a 3D model."))
VIEWS = ("front", "left", "back", "right")


def scan_workflow(s: dict[str, Any]) -> dict[str, Any]:
    g = Graph()
    ck = g.add("ImageOnlyCheckpointLoader", ckpt_name=s["files"]["ckpt"])
    model = g.add("ModelSamplingAuraFlow", model=[ck, 0], shift=1.0)
    seen = {}
    for view, img in s["views"].items():
        seen[view] = [g.add("CLIPVisionEncode", clip_vision=[ck, 1], image=[g.add("LoadImage", image=img), 0], crop="center"), 0]
    cond = g.add("Hunyuan3Dv2ConditioningMultiView", **seen)
    lat = g.add("EmptyLatentHunyuan3Dv2", resolution=3072, batch_size=1)
    out = g.add("KSampler", model=[model, 0], seed=s["seed"], steps=30, cfg=5.0, sampler_name="euler", scheduler="normal",
                positive=[cond, 0], negative=[cond, 1], latent_image=[lat, 0], denoise=1.0)
    vox = g.add("VAEDecodeHunyuan3D", samples=[out, 0], vae=[ck, 2], num_chunks=8000, octree_resolution=s["octree"])
    mesh = g.add("VoxelToMesh", voxel=[vox, 0], algorithm="surface net", threshold=0.6)
    g.add("SaveGLB", mesh=[mesh, 0], filename_prefix=s["prefix"])
    return g.nodes


class ScanIn(BaseModel):
    front: str  # gallery picture ids (photos added on the Studio or 3D page)
    left: str = ""
    back: str = ""
    right: str = ""
    height_mm: float = Field(100, ge=10, le=400)
    detail: str = Field("normal", pattern="^(normal|high)$")


def start_scan(body: ScanIn) -> dict[str, Any]:
    import random
    import shutil

    from . import figure
    ids = {v: getattr(body, v) for v in VIEWS if getattr(body, v)}
    if len(ids) == 1:  # one photo: the picture-to-3D model does it (and is better with one view)
        return figure.start_figure(figure.FigureIn(image_id=body.front, height_mm=body.height_mm, detail=body.detail))
    inp = config.COMFY_WORK_DIR / "input"
    inp.mkdir(parents=True, exist_ok=True)
    views, front_rgba = {}, None
    for view, iid in ids.items():
        _im, path = figure._picture(iid)
        rgba = figure.cut_out(path)
        if view == "front":
            front_rgba = rgba
        name = f"scan-{uuid.uuid4().hex[:10]}.png"
        figure.on_white(rgba).save(inp / name)
        views[view] = name
    s = {"views": views, "seed": random.randint(0, 2**31), "octree": 384 if body.detail == "high" else 256}

    async def run(job: dict[str, Any], files: dict[str, str], ctx: Context) -> None:
        s["files"] = files
        s["prefix"] = f"burrow-3d/{job['id']}"
        try:
            outs = await ctx.run(scan_workflow(s), "Building the 3D model from your photos")
        finally:
            for n in views.values():
                (inp / n).unlink(missing_ok=True)
        if ctx.cancelled():
            return
        glbs = [o for o in outs if o["filename"].lower().endswith(".glb")]
        if not glbs or not output_path(glbs[0]).exists():
            raise JobError("The engine finished but no 3D model came out.", "no_output")
        figure.FIG_DIR.mkdir(parents=True, exist_ok=True)
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}.glb"
        shutil.move(str(output_path(glbs[0])), figure.FIG_DIR / name)
        try:
            if front_rgba is not None:
                paint_glb(figure.FIG_DIR / name, front_rgba)
            v, t = figure.glb_mesh((figure.FIG_DIR / name).read_bytes())
            (figure.FIG_DIR / name).with_suffix(".stl").write_bytes(figure.stl_bytes(v, t, body.height_mm))
        except (ValueError, KeyError, IndexError) as e:
            job["note"] = f"No colours or STL: {e}"
        job["result"] = figure.add("scan", name, body.front, "", "Scanned object",
                                   {"views": list(views), "height_mm": body.height_mm})
    return manager.start(SCAN, s, run, "3D from photos")


@router.post("/api/3d/scan")
def api_scan(body: ScanIn) -> dict[str, Any]:
    try:
        return start_scan(body)
    except JobError as e:
        raise HTTPException(409, str(e)) from None


@router.get("/api/3d/scan/status")
def api_scan_status() -> dict[str, Any]:
    return {"kit": SCAN.status()}


@router.post("/api/3d/scan/install")
def api_scan_install() -> dict[str, Any]:
    return {"started": len(SCAN.install()), "status": SCAN.status()}


# ---------------------------------------------------------------------------------------------- 3D printing helper

def _load_any(name: str, data: bytes) -> tuple[np.ndarray, np.ndarray, bool]:
    """(verts, tris, y_up) from an STL, OBJ or GLB file."""
    from .figure import glb_mesh
    ext = Path(name).suffix.lower()
    if ext == ".glb" or data[:4] == b"glTF":
        v, t = glb_mesh(data)
        return v, t, True
    if ext == ".obj":
        v, t = meshkit.read_obj(data.decode("utf-8", "replace"))
        return v, t, True
    if ext == ".stl" or len(data) > 84:
        v, t = meshkit.read_stl(data)
        return v, t, False
    raise HTTPException(400, "Use an STL, OBJ or GLB file.")


def _z_up(v: np.ndarray, y_up: bool) -> np.ndarray:
    return np.stack([v[:, 0], -v[:, 2], v[:, 1]], axis=1) if y_up else v


@router.post("/api/3d/print/check")
async def api_print_check(request: Request, name: str = "model.stl", price_per_kg: float = 20.0, units_mm: float = 1.0) -> dict[str, Any]:
    data = await request.body()
    if len(data) > 300 * 1024 * 1024:
        raise HTTPException(413, "That file is too big (over 300 MB).")
    try:
        v, t, y_up = await asyncio.to_thread(_load_any, name, data)
    except (ValueError, KeyError, IndexError, struct.error) as e:
        raise HTTPException(400, f"Burrow couldn't read that file ({e}).") from None
    v = _z_up(v, y_up)
    rep = await asyncio.to_thread(meshkit.print_report, v, t, units_mm, price_per_kg)
    if max(rep["size_mm"]) < 5:
        rep["problems"].append("It's tiny: the file may be in metres or centimetres. Set a height when you repair it.")
    return rep


@router.post("/api/3d/print/fix")
async def api_print_fix(request: Request, name: str = "model.stl", height_mm: float = 0.0, flat_base_mm: float = 0.0) -> Response:
    data = await request.body()
    if len(data) > 300 * 1024 * 1024:
        raise HTTPException(413, "That file is too big (over 300 MB).")
    try:
        v, t, y_up = await asyncio.to_thread(_load_any, name, data)
    except (ValueError, KeyError, IndexError, struct.error) as e:  # v0.90.2: was a bare "Internal Server Error"
        raise HTTPException(400, f"Burrow couldn't read that file ({e}).") from None
    v, t = await asyncio.to_thread(meshkit.repair, _z_up(v, y_up), t, flat_base_mm, height_mm)
    out = meshkit.stl(v, t, b"Burrow repaired")
    rep = meshkit.print_report(v, t)
    return Response(out, media_type="model/stl", headers={"Content-Disposition": f'attachment; filename="{Path(name).stem}-fixed.stl"',
                                                          "X-Print-Report": json.dumps({k: rep[k] for k in ("size_mm", "grams", "hours", "watertight")})})


@router.post("/api/3d/print/drawing")
async def api_print_drawing(request: Request, name: str = "model.stl", units_mm: float = 1.0) -> Response:
    """v0.96.0 (batch 17, 7) a measured drawing: front, side and top with sizes in mm (SVG, prints on any printer)."""
    data = await request.body()
    if len(data) > 300 * 1024 * 1024:
        raise HTTPException(413, "That file is too big (over 300 MB).")
    try:
        v, t, y_up = await asyncio.to_thread(_load_any, name, data)
    except (ValueError, KeyError, IndexError, struct.error) as e:
        raise HTTPException(400, f"Burrow couldn't read that file ({e}).") from None
    svg = await asyncio.to_thread(meshkit.drawing_svg, _z_up(v, y_up) * units_mm, t, Path(name).stem)
    return Response(svg, media_type="image/svg+xml")


class FitIn(BaseModel):
    a_name: str = Field("part-a.stl", max_length=200)
    a: str = Field(..., max_length=140_000_000)
    b_name: str = Field("part-b.stl", max_length=200)
    b: str = Field(..., max_length=140_000_000)
    units_mm: float = 1.0


@router.post("/api/3d/print/fit")
async def api_print_fit(body: FitIn) -> dict[str, Any]:
    """v0.96.0 (batch 17, 7) do two parts fit together? Both exported in their assembled position."""
    import base64
    try:
        va, ta, ya = await asyncio.to_thread(_load_any, body.a_name, base64.b64decode(body.a.split(",", 1)[-1]))
        vb, tb, yb = await asyncio.to_thread(_load_any, body.b_name, base64.b64decode(body.b.split(",", 1)[-1]))
    except (ValueError, KeyError, IndexError, struct.error) as e:
        raise HTTPException(400, f"Burrow couldn't read a part ({e}).") from None
    return await asyncio.to_thread(meshkit.fit_report, _z_up(va, ya) * body.units_mm, ta, _z_up(vb, yb) * body.units_mm, tb)


# ---------------------------------------------------------------------------------------------- skyboxes

def equirect_to_faces(im: Any, size: int = 1024) -> dict[str, Any]:
    """The six cube sides (px nx py ny pz nz) from a 2:1 panorama."""
    from PIL import Image
    a = np.asarray(im.convert("RGB"))
    H, W = a.shape[:2]
    t = (np.arange(size) + 0.5) / size * 2 - 1
    uu, vv = np.meshgrid(t, -t)
    one = np.ones_like(uu)
    dirs = {"px": (one, vv, -uu), "nx": (-one, vv, uu), "py": (uu, one, -vv), "ny": (uu, -one, vv), "pz": (uu, vv, one), "nz": (-uu, vv, -one)}
    out = {}
    for k, (x, y, z) in dirs.items():
        lon = np.arctan2(x, z)
        lat = np.arctan2(y, np.sqrt(x * x + z * z))
        px = ((lon / (2 * np.pi) + 0.5) * W).astype(int) % W
        py = np.clip(((0.5 - lat / np.pi) * H).astype(int), 0, H - 1)
        out[k] = Image.fromarray(a[py, px])
    return out


def wrap_seam(im: Any, band: float = 0.04) -> Any:
    """Hide the seam where the panorama's left and right edges meet."""
    from PIL import Image
    a = np.asarray(im.convert("RGB")).astype(np.float32)
    w = a.shape[1]
    n = max(4, int(w * band))
    left, right = a[:, :n], a[:, -n:].copy()
    ramp = np.linspace(0, 1, n)[None, :, None]
    a[:, -n:] = right * (1 - ramp) + left * ramp  # the right edge fades into what the left edge starts with
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


class SkyIn(BaseModel):
    image_id: str
    size: int = Field(1024, ge=256, le=2048)


@router.post("/api/3d/skybox")
def api_skybox(body: SkyIn) -> Response:
    from PIL import Image

    from .studio import _img
    _im, pic = _img(body.image_id)
    pano = wrap_seam(pic.convert("RGB").resize((max(512, pic.width), max(256, pic.width // 2)), Image.LANCZOS))
    faces = equirect_to_faces(pano, body.size)
    s = body.size
    cross = Image.new("RGB", (s * 4, s * 3))
    for k, (x, y) in {"py": (1, 0), "nx": (0, 1), "pz": (1, 1), "px": (2, 1), "nz": (3, 1), "ny": (1, 2)}.items():
        cross.paste(faces[k], (x * s, y * s))
    files = {"panorama.png": _png(pano), "cross.png": _png(cross), **{f"cube/{k}.png": _png(v) for k, v in faces.items()},
             "README.txt": b"panorama.png: Blender (World > Environment Texture), Unity (Panoramic skybox), Godot (PanoramaSkyMaterial).\r\n"
                           b"cube/: the six sides (px = right, nx = left, py = up, ny = down, pz = front, nz = back).\r\n"
                           b"cross.png: the same as one picture, for engines that want a cube cross.\r\n"}
    return _zip(files, "skybox")


class DrawSkyIn(BaseModel):
    what: str = Field(..., min_length=2, max_length=300)
    model_id: str = ""


@router.post("/api/3d/skybox/draw")
async def api_sky_draw(body: DrawSkyIn) -> dict[str, Any]:
    from .main import ImageJobIn, start_image_job
    from .studio import _default_model
    return await start_image_job(ImageJobIn(
        model_id=body.model_id or _default_model(), width=2048, height=1024,
        prompt=f"360 degree equirectangular panorama, {body.what}, wide horizon in the middle, sky above, seamless, no people",
        negative="frame, border, text, watermark, fisheye circle, split image"))


# ---------------------------------------------------------------------------------------------- 3D to sprites

class SpritesIn(BaseModel):
    figure_id: str
    directions: int = Field(8, ge=1, le=16)
    size: int = Field(256, ge=32, le=1024)
    pitch: float = Field(20, ge=-10, le=80)
    pixel: int = Field(0, ge=0, le=256)  # 0 = smooth; else the pixel-art size (e.g. 32)
    colors: int = Field(24, ge=4, le=64)


def sprites(v: np.ndarray, t: np.ndarray, cols: np.ndarray | None, body: SpritesIn) -> tuple[Any, list[Any]]:
    from PIL import Image
    frames = []
    for k in range(body.directions):
        im = meshkit.render(v, t, cols, yaw=360 * k / body.directions, pitch=body.pitch, size=body.size)
        if body.pixel:
            small = im.resize((body.pixel, body.pixel), Image.BOX)
            alpha = small.getchannel("A").point(lambda x: 255 if x > 110 else 0)
            rgb = small.convert("RGB").quantize(body.colors, method=Image.Quantize.MEDIANCUT).convert("RGB")
            small = rgb.convert("RGBA")
            small.putalpha(alpha)
            im = small.resize((body.size, body.size), Image.NEAREST)
        frames.append(im)
    sheet = Image.new("RGBA", (body.size * len(frames), body.size), (0, 0, 0, 0))
    for k, f in enumerate(frames):
        sheet.alpha_composite(f, (k * body.size, 0))
    return sheet, frames


@router.post("/api/3d/sprites")
def api_sprites(body: SpritesIn) -> Response:
    from . import figure
    f = figure.get(body.figure_id)
    if not f or not (figure.FIG_DIR / f["file"]).exists():
        raise HTTPException(404, "That 3D model is gone.")
    v, t = figure.glb_mesh((figure.FIG_DIR / f["file"]).read_bytes())
    cols = None
    if f.get("image_id"):
        try:
            _im, path = figure._picture(f["image_id"])
            cols = paint(v, figure.cut_out(path))
        except JobError:
            cols = None
    sheet, frames = sprites(v, t, cols, body)
    files = {"sheet.png": _png(sheet), **{f"frames/{k:02d}.png": _png(fr) for k, fr in enumerate(frames)},
             "README.txt": f"{body.directions} directions, turning to the right from the front, each {body.size} x {body.size}.\r\n".encode()}
    return _zip(files, f"{f.get('title') or 'model'} sprites")


# ---------------------------------------------------------------------------------------------- 2D puppet

PARTS = [  # name, parent, from point, to point (OpenPose), draw order (back to front)
    ("upper_arm_L", "torso", 5, 6, 0), ("lower_arm_L", "upper_arm_L", 6, 7, 1), ("upper_leg_L", "torso", 11, 12, 2),
    ("lower_leg_L", "upper_leg_L", 12, 13, 3), ("upper_leg_R", "torso", 8, 9, 4), ("lower_leg_R", "upper_leg_R", 9, 10, 5),
    ("torso", "", 1, -1, 6), ("head", "torso", 1, 0, 7), ("upper_arm_R", "torso", 2, 3, 8), ("lower_arm_R", "upper_arm_R", 3, 4, 9)]


def puppet(rgba: Any) -> dict[str, Any]:
    """Cut a character picture into body parts with pivots (pixels), from the pose found in it."""
    import cv2
    from PIL import Image
    w, h = rgba.size
    pts = _pose_points(rgba)

    def P(i: int) -> np.ndarray:
        if i == -1:  # the middle of the hips
            a, b = pts[8], pts[11]
            got = [x for x in (a, b) if x]
            return np.array([sum(g[0] for g in got) / len(got) * w, sum(g[1] for g in got) / len(got) * h]) if got else np.array([w / 2, h * 0.55])
        p = pts[i] if i < len(pts) else None
        return np.array([p[0] * w, p[1] * h]) if p else np.array([w / 2, h / 2])

    alpha = np.asarray(rgba.getchannel("A"))
    yy, xx = np.mgrid[0:h, 0:w]
    xy = np.stack([xx, yy], -1).astype(np.float32)
    dist = []
    for _n, _p, a, b, _o in PARTS:
        A, B = P(a), P(b)
        if _n == "head":
            B = A + (B - A) * 1.8  # the head reaches above the nose
        elif _n.startswith("lower_"):
            B = A + (B - A) * 1.3  # hands and feet go past the wrist and ankle
        ab = B - A
        t = np.clip(((xy - A) @ ab) / max(float(ab @ ab), 1e-6), 0, 1)
        d = np.linalg.norm(xy - (A + t[..., None] * ab), axis=-1)
        if _n == "torso":
            d = d * 0.4  # the body is wide
        dist.append(d)
    owner = np.argmin(np.stack(dist), axis=0)
    parts = []
    src = np.asarray(rgba)
    for k, (name, parent, a, b, order) in enumerate(PARTS):
        m = ((owner == k) & (alpha > 20)).astype(np.uint8) * 255
        m = cv2.dilate(m, np.ones((5, 5), np.uint8))  # a little overlap so joints have no gaps
        m = np.minimum(m, alpha)
        if not m.any():
            continue
        x0, y0, bw, bh = cv2.boundingRect(m)
        piece = src[y0:y0 + bh, x0:x0 + bw].copy()
        piece[..., 3] = m[y0:y0 + bh, x0:x0 + bw]
        pivot = P(a)
        parts.append({"name": name, "parent": parent, "order": order, "x": int(x0), "y": int(y0), "w": int(bw), "h": int(bh),
                      "pivot": [float(pivot[0]), float(pivot[1])], "image": Image.fromarray(piece)})
    return {"width": w, "height": h, "parts": sorted(parts, key=lambda p: p["order"])}


MOVES = {  # degrees over one loop of 8 steps
    "idle": {"head": [0, 3, 5, 3, 0, -3, -5, -3], "upper_arm_L": [0, 2, 4, 2, 0, -2, -4, -2], "upper_arm_R": [0, -2, -4, -2, 0, 2, 4, 2]},
    "wave": {"upper_arm_R": [120, 130, 140, 130, 120, 130, 140, 130], "lower_arm_R": [0, -25, -40, -25, 0, 25, 40, 25]},
    "walk": {"upper_leg_L": [20, 10, 0, -10, -20, -10, 0, 10], "upper_leg_R": [-20, -10, 0, 10, 20, 10, 0, -10],
             "upper_arm_L": [-15, -8, 0, 8, 15, 8, 0, -8], "upper_arm_R": [15, 8, 0, -8, -15, -8, 0, 8],
             "lower_leg_L": [0, 10, 20, 10, 0, 0, 0, 0], "lower_leg_R": [0, 0, 0, 0, 0, 10, 20, 10]},
}


def pose_frame(pup: dict[str, Any], angles: dict[str, float]) -> Any:
    """The puppet drawn with each part turned by its angle around its pivot (children follow their parent)."""
    from PIL import Image
    by = {p["name"]: p for p in pup["parts"]}

    def world(name: str) -> np.ndarray:
        """A 3×3 matrix for the part: rotations of the part and every parent around their pivots."""
        m = np.eye(3)
        chain = []
        n = name
        while n and n in by:
            chain.append(n)
            n = by[n]["parent"]
        for n in reversed(chain):
            a = np.radians(angles.get(n, 0.0))
            px, py = by[n]["pivot"]
            r = np.array([[np.cos(a), -np.sin(a), px - np.cos(a) * px + np.sin(a) * py],
                          [np.sin(a), np.cos(a), py - np.sin(a) * px - np.cos(a) * py], [0, 0, 1]])
            m = m @ r
        return m

    out = Image.new("RGBA", (pup["width"], pup["height"]), (0, 0, 0, 0))
    for p in pup["parts"]:
        m = world(p["name"]) @ np.array([[1, 0, p["x"]], [0, 1, p["y"]], [0, 0, 1]])
        inv = np.linalg.inv(m)
        layer = p["image"].transform(out.size, Image.AFFINE, tuple(inv[:2].reshape(-1)), resample=Image.BILINEAR)
        out.alpha_composite(layer)
    return out


def puppet_html(pup: dict[str, Any], title: str) -> str:
    import base64
    parts = []
    for p in pup["parts"]:
        b64 = base64.b64encode(_png(p["image"])).decode()
        parts.append({k: p[k] for k in ("name", "parent", "x", "y", "w", "h", "pivot")} | {"src": f"data:image/png;base64,{b64}"})
    data = json.dumps({"w": pup["width"], "h": pup["height"], "parts": parts, "moves": MOVES})
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
<style>body{{margin:0;background:#1b1824;color:#eee;font-family:sans-serif;display:flex;flex-direction:column;align-items:center}}
#stage{{position:relative;margin:16px}}#stage img{{position:absolute;transform-origin:0 0}}button{{margin:4px;padding:8px 14px}}</style></head>
<body><div><button onclick="mv='idle'">Idle</button><button onclick="mv='wave'">Wave</button><button onclick="mv='walk'">Walk</button></div>
<div id="stage"></div><script>
const D={data};let mv='idle';const st=document.getElementById('stage');const s=Math.min(1,600/D.h);
st.style.width=D.w*s+'px';st.style.height=D.h*s+'px';const by={{}};
D.parts.forEach(p=>{{const i=new Image();i.src=p.src;st.appendChild(i);by[p.name]={{...p,el:i}}}});
function mat(n,ang){{let m=[1,0,0,1,0,0];const ch=[];while(n&&by[n]){{ch.push(n);n=by[n].parent}}
for(const k of ch.reverse()){{const a=(ang[k]||0)*Math.PI/180,[px,py]=by[k].pivot,c=Math.cos(a),si=Math.sin(a);
const r=[c,si,-si,c,px-c*px+si*py,py-si*px-c*py];m=[m[0]*r[0]+m[2]*r[1],m[1]*r[0]+m[3]*r[1],m[0]*r[2]+m[2]*r[3],m[1]*r[2]+m[3]*r[3],m[0]*r[4]+m[2]*r[5]+m[4],m[1]*r[4]+m[3]*r[5]+m[5]]}}return m}}
function tick(t){{const k=(t/120)%8,i=Math.floor(k),f=k-i,ang={{}};const M=D.moves[mv];for(const n in M){{const a=M[n];ang[n]=a[i]*(1-f)+a[(i+1)%8]*f}}
for(const n in by){{const p=by[n],m=mat(n,ang);p.el.style.transform=`scale(${{s}}) matrix(${{m.join(',')}}) translate(${{p.x}}px,${{p.y}}px)`}}requestAnimationFrame(tick)}}
requestAnimationFrame(tick);</script></body></html>"""


class PuppetIn(BaseModel):
    image_id: str
    move: str = Field("idle", pattern=r"^(idle|wave|walk)$")


@router.post("/api/3d/puppet")
def api_puppet(body: PuppetIn) -> Response:
    from PIL import Image

    from . import figure
    _im, path = figure._picture(body.image_id)
    rgba = figure.cut_out(path)
    if max(rgba.size) > 1200:
        rgba.thumbnail((1200, 1200))
    pup = puppet(rgba)
    files: dict[str, bytes] = {f"parts/{p['name']}.png": _png(p["image"]) for p in pup["parts"]}
    files["rig.json"] = json.dumps({"width": pup["width"], "height": pup["height"], "moves": MOVES,
                                    "parts": [{k: p[k] for k in ("name", "parent", "order", "x", "y", "w", "h", "pivot")} for p in pup["parts"]]},
                                   indent=1).encode()
    files["preview.html"] = puppet_html(pup, "Burrow puppet").encode()
    for move in MOVES:
        frames = []
        for k in range(16):
            i, f = divmod(k / 2, 1)
            i = int(i)
            ang = {n: a[i] * (1 - f) + a[(i + 1) % 8] * f for n, a in MOVES[move].items()}
            fr = pose_frame(pup, ang)
            back = Image.new("RGBA", fr.size, (255, 255, 255, 255))
            back.alpha_composite(fr)
            frames.append(back.convert("RGB"))
        b = io.BytesIO()
        frames[0].save(b, "GIF", save_all=True, append_images=frames[1:], duration=90, loop=0)
        files[f"{move}.gif"] = b.getvalue()
    files["README.txt"] = (b"parts/: each body part on its own, see-through.  rig.json: where each part sits and the point "
                           b"it turns around (pivot), and its parent.  preview.html: open it to see the puppet move.  "
                           b"The GIFs: idle, wave and walk.\r\n")
    return _zip(files, "puppet")
