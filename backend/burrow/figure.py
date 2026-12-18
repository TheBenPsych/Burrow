"""3D figures and Minecraft skins of characters (v0.40.0).

- **3D figure**: Hunyuan3D 2.1 (in the picture engine, a "kit") turns one picture of a character into a 3D shape.
  It comes out as a GLB (opens in Windows' 3D Viewer, Blender, game engines) and as an STL for 3D printing, stood
  up and scaled to the height asked for. The shape has no colours (the free engine makes the shape only).
- **Minecraft skin**: no AI needed, it runs on the processor in a second. The character is cut out of a full-body
  picture, split into head, body, arms and legs the way a Minecraft player is built, and each part is shrunk to the
  skin's pixel sizes. The sides, back and top are filled from the front's colours (hair on the back of the head).
"""

from __future__ import annotations

import io
import json
import shutil
import struct
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import config, db
from .engine_jobs import Context, Graph, JobError, Kit, manager, output_path, register

router = APIRouter()

FIG_DIR = config.DATA_DIR / "figures"
KEEP = 60

FIGURE = register(Kit(
    "figure", "3D figures",
    {"ckpt": {"repo": "Comfy-Org/hunyuan3D_2.1_repackaged", "path": "hunyuan_3d_v2.1.safetensors", "kind": "checkpoint",
              "size_mb": 7400, "label": "Hunyuan3D 2.1 (picture to 3D shape)"}},
    licence="Tencent Hunyuan 3D 2.1 Community licence (free for personal use; not licensed in the EU, UK or South Korea)",
    need_mb=lambda p: {"need_mb": 14000, "min_mb": 10000}, ram_mb=8000,
    about="Turns a picture of a character into a 3D shape: a GLB to spin around and an STL for 3D printing."))

SCHEMA = """
CREATE TABLE IF NOT EXISTS figures (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    file TEXT NOT NULL,
    image_id TEXT NOT NULL DEFAULT '',
    character_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    params TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_figures_created ON figures(created_at);
"""
_ready = False


def _tx():  # type: ignore[no-untyped-def]
    global _ready
    if not _ready:
        with db.tx() as conn:
            conn.executescript(SCHEMA)
        _ready = True
    return db.tx()


def _row(r: Any) -> dict[str, Any] | None:
    if r is None:
        return None
    d = dict(r)
    d["params"] = json.loads(d["params"] or "{}")
    return d


def add(kind: str, file: str, image_id: str, character_id: str, title: str, params: dict[str, Any]) -> dict[str, Any]:
    fid = db.new_id()
    with _tx() as conn:
        conn.execute("INSERT INTO figures (id, kind, file, image_id, character_id, title, params, created_at)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (fid, kind, file, image_id, character_id, title, json.dumps(params), time.time()))
        old = conn.execute("SELECT id, file FROM figures WHERE kind = ? ORDER BY created_at DESC LIMIT -1 OFFSET ?",
                           (kind, KEEP)).fetchall()
        for o in old:
            conn.execute("DELETE FROM figures WHERE id = ?", (o["id"],))
            _unlink(o["file"])
        return _row(conn.execute("SELECT * FROM figures WHERE id = ?", (fid,)).fetchone())  # type: ignore[return-value]


def _unlink(file: str) -> None:
    for p in (FIG_DIR / file, (FIG_DIR / file).with_suffix(".stl"), (FIG_DIR / file).with_suffix(".3mf")):
        p.unlink(missing_ok=True)


def get(fid: str) -> dict[str, Any] | None:
    with _tx() as conn:
        return _row(conn.execute("SELECT * FROM figures WHERE id = ?", (fid,)).fetchone())


def list_all(kind: str = "", character_id: str = "") -> list[dict[str, Any]]:
    q, args = "SELECT * FROM figures WHERE 1=1", []
    if kind:
        q += " AND kind = ?"
        args.append(kind)
    if character_id:
        q += " AND character_id = ?"
        args.append(character_id)
    with _tx() as conn:
        return [_row(r) for r in conn.execute(q + " ORDER BY created_at DESC LIMIT 200", args)]  # type: ignore[misc]


def remove(fid: str) -> bool:
    f = get(fid)
    if not f:
        return False
    _unlink(f["file"])
    with _tx() as conn:
        conn.execute("DELETE FROM figures WHERE id = ?", (fid,))
    return True


# ---------------- the cut-out ----------------

def _picture(image_id: str) -> tuple[dict[str, Any], Path]:
    im = db.get_image(image_id)
    path = config.GALLERY_DIR / im["file"] if im else None
    if not im or not path or not path.exists():
        raise JobError("That picture is gone.", "no_image")
    return im, path


def cut_out(path: Path) -> Any:
    """The character on a transparent background (RGBA, trimmed). Without the cut-out tool: the background colour
    taken from the corners is made see-through instead."""
    from PIL import Image, ImageChops
    from . import cutout
    with Image.open(path) as src:
        src = src.convert("RGB")
        png = cutout.cut(src, height=1024)
        if png:
            return Image.open(io.BytesIO(png)).convert("RGBA")
        w, h = src.size
        corners = [src.getpixel(p) for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
        bg = tuple(sum(c[i] for c in corners) // 4 for i in range(3))
        diff = ImageChops.difference(src, Image.new("RGB", src.size, bg)).convert("L")
        alpha = diff.point(lambda v: 255 if v > 28 else 0)
        out = src.convert("RGBA")
        out.putalpha(alpha)
        box = alpha.getbbox() or (0, 0, w, h)
        return out.crop(box)


def on_white(rgba: Any, size: int = 1024) -> Any:
    """Centred on a white square (Hunyuan3D wants the whole figure with room around it)."""
    from PIL import Image
    w, h = rgba.size
    scale = size * 0.86 / max(w, h)
    small = rgba.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
    sq = Image.new("RGB", (size, size), "white")
    sq.paste(small, ((size - small.width) // 2, (size - small.height) // 2), small)
    return sq


# ---------------- 3D ----------------

def figure_workflow(s: dict[str, Any]) -> dict[str, Any]:
    g = Graph()
    ck = g.add("ImageOnlyCheckpointLoader", ckpt_name=s["files"]["ckpt"])
    model = g.add("ModelSamplingAuraFlow", model=[ck, 0], shift=1.0)
    seen = g.add("CLIPVisionEncode", clip_vision=[ck, 1], image=[g.add("LoadImage", image=s["image"]), 0], crop="center")
    cond = g.add("Hunyuan3Dv2Conditioning", clip_vision_output=[seen, 0])
    lat = g.add("EmptyLatentHunyuan3Dv2", resolution=4096, batch_size=1)
    out = g.add("KSampler", model=[model, 0], seed=s["seed"], steps=s["steps"], cfg=5.0, sampler_name="euler",
                scheduler="normal", positive=[cond, 0], negative=[cond, 1], latent_image=[lat, 0], denoise=1.0)
    vox = g.add("VAEDecodeHunyuan3D", samples=[out, 0], vae=[ck, 2], num_chunks=8000, octree_resolution=s["octree"])
    mesh = g.add("VoxelToMesh", voxel=[vox, 0], algorithm="surface net", threshold=0.6)
    g.add("SaveGLB", mesh=[mesh, 0], filename_prefix=s["prefix"])
    return g.nodes


def glb_mesh(data: bytes) -> tuple[Any, Any]:
    """Vertices (N×3 float) and triangles (M×3 int) of every triangle mesh in a GLB file."""
    import numpy as np
    magic, _ver, _len = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF":
        raise ValueError("not a GLB file")
    off, doc, binary = 12, None, b""
    while off < len(data):
        n, kind = struct.unpack_from("<II", data, off)
        chunk = data[off + 8: off + 8 + n]
        if kind == 0x4E4F534A:
            doc = json.loads(chunk.decode("utf-8"))
        elif kind == 0x004E4942:
            binary = chunk
        off += 8 + n
    if not doc:
        raise ValueError("GLB without JSON")
    types = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}
    sizes = {"SCALAR": 1, "VEC3": 3}

    def read(i: int) -> Any:
        a = doc["accessors"][i]
        bv = doc["bufferViews"][a["bufferView"]]
        start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        k = sizes[a["type"]]
        arr = np.frombuffer(binary, dtype=types[a["componentType"]], count=a["count"] * k, offset=start)
        return arr.reshape(-1, k) if k > 1 else arr
    verts, tris, base = [], [], 0
    for m in doc.get("meshes", []):
        for prim in m.get("primitives", []):
            if prim.get("mode", 4) != 4 or "POSITION" not in prim.get("attributes", {}):
                continue
            v = read(prim["attributes"]["POSITION"]).astype("float32")
            idx = read(prim["indices"]).astype("int64") if "indices" in prim else np.arange(len(v))
            verts.append(v)
            tris.append(idx.reshape(-1, 3) + base)
            base += len(v)
    if not verts:
        raise ValueError("GLB without a mesh")
    return np.concatenate(verts), np.concatenate(tris)


def printable(verts: Any, height_mm: float) -> Any:
    """Stood up (glTF's Y-up becomes the printer's Z-up), resting on the bed, centred, `height_mm` tall, in mm."""
    import numpy as np
    v = np.stack([verts[:, 0], -verts[:, 2], verts[:, 1]], axis=1).astype("float64")
    lo, hi = v.min(axis=0), v.max(axis=0)
    scale = height_mm / max(hi[2] - lo[2], 1e-6)
    return (v - [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]) * scale


def stl_bytes(verts: Any, tris: Any, height_mm: float) -> bytes:
    """Binary STL, stood up, resting on the bed, `height_mm` tall."""
    import numpy as np
    v = printable(verts, height_mm)
    a, b, c = v[tris[:, 0]], v[tris[:, 1]], v[tris[:, 2]]
    n = np.cross(b - a, c - a)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(tris), dtype=[("n", "<f4", 3), ("a", "<f4", 3), ("b", "<f4", 3), ("c", "<f4", 3), ("x", "<u2")])
    rec["n"], rec["a"], rec["b"], rec["c"] = n, a, b, c
    head = b"Burrow 3D figure".ljust(80, b" ")
    return head + struct.pack("<I", len(tris)) + rec.tobytes()


def _runner(s: dict[str, Any]):  # type: ignore[no-untyped-def]
    async def run(job: dict[str, Any], files: dict[str, str], ctx: Context) -> None:
        s["files"] = files
        s["prefix"] = f"burrow-3d/{job['id']}"
        inp = config.COMFY_WORK_DIR / "input" / s["image"]
        try:
            if s.get("model") == "trellis2":  # v0.99.0 the engine's own TRELLIS.2 workflow, with colours
                from . import shape3d
                outs = await ctx.run(await shape3d.trellis_workflow(s), "Shaping it")
            else:
                outs = await ctx.run(figure_workflow(s), "Shaping the figure")
        finally:
            inp.unlink(missing_ok=True)
        if ctx.cancelled():
            return
        glbs = [o for o in outs if o["filename"].lower().endswith(".glb")]
        if not glbs or not output_path(glbs[0]).exists():
            raise JobError("The engine finished but no 3D shape came out.", "no_output")
        FIG_DIR.mkdir(parents=True, exist_ok=True)
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}.glb"
        shutil.move(str(output_path(glbs[0])), FIG_DIR / name)
        if s.get("detail_pass"):  # v0.99.0 Direct3D-V3 sharpens the rough shape
            from . import shape3d
            ctx.say("Sharpening the shape…")
            try:
                await shape3d.detail_pass(ctx, FIG_DIR / name, s)
            except Exception as e:  # noqa: BLE001 - the rough shape is still good
                job["note"] = f"Detail pass skipped: {e}"
        ctx.say("Colouring it and making the 3D-printing files…")
        try:  # v0.70.0: the engine makes the shape only; colour it from the picture
            if s.get("model") == "trellis2":
                raise _Textured()
            from .three import paint_glb
            paint_glb(FIG_DIR / name, cut_out(_picture(s["image_id"])[1]))
        except _Textured:
            pass
        except Exception as e:  # noqa: BLE001 - the plain shape still works
            job["note"] = f"No colours: {e}"
        tris = 0
        try:
            v, t = glb_mesh((FIG_DIR / name).read_bytes())
            (FIG_DIR / name).with_suffix(".stl").write_bytes(stl_bytes(v, t, s["height_mm"]))
            tris = int(len(t))
            from .meshkit import write_3mf  # v0.99.0 slicers keep the size from a 3MF
            (FIG_DIR / name).with_suffix(".3mf").write_bytes(write_3mf(printable(v, s["height_mm"]), t, s["title"]))
        except (ValueError, KeyError, IndexError, struct.error) as e:  # the GLB still works
            job["note"] = f"No STL: {e}"
        rec = add("3d", name, s["image_id"], s["character_id"], s["title"],
                  {"seed": s["seed"], "height_mm": s["height_mm"], "triangles": tris, "detail": s["detail"]})
        job.update(result=rec)
    return run


class _Textured(Exception):
    """TRELLIS.2 paints its own textures: nothing to colour."""


class FigureIn(BaseModel):
    image_id: str = Field(..., min_length=1, max_length=64)
    character_id: str = Field("", max_length=64)
    height_mm: float = Field(100, ge=20, le=400)
    detail: str = Field("normal", pattern="^(normal|high)$")
    seed: int = -1
    model: str = Field("", pattern="^(|hunyuan21|trellis2)$")  # v0.99.0: "" = the best one installed
    detail_pass: bool = False  # v0.99.0 Direct3D-V3 sharpens the shape (when installed)


def start_figure(body: FigureIn) -> dict[str, Any]:
    import random
    from . import shape3d
    im, path = _picture(body.image_id)
    model = shape3d.pick_model(body.model)
    inp = config.COMFY_WORK_DIR / "input"
    inp.mkdir(parents=True, exist_ok=True)
    name = f"fig-{uuid.uuid4().hex[:10]}.png"
    if model == "trellis2":  # its workflow cuts the picture out itself
        shutil.copy(path, inp / name)
    else:
        on_white(cut_out(path)).save(inp / name)
    ch = db.get_character(body.character_id) if body.character_id else None
    s = {"image": name, "image_id": body.image_id, "character_id": body.character_id,
         "title": (ch or {}).get("name") or (im.get("prompt") or "Figure")[:40], "height_mm": body.height_mm,
         "detail": body.detail, "octree": 384 if body.detail == "high" else 256, "steps": 30,
         "seed": body.seed if body.seed >= 0 else random.randint(0, 2**31), "model": model,
         "detail_pass": bool(body.detail_pass and shape3d.detail_ready())}
    kit = shape3d.TRELLIS if model == "trellis2" else FIGURE
    return manager.start(kit, s, _runner(s), f"3D figure: {s['title']}")


# ---------------- Minecraft skin ----------------

# (x, y) of each face on the 64×64 skin: top, bottom, right, front, left, back (Minecraft's own layout)
HEAD = {"top": (8, 0), "bottom": (16, 0), "right": (0, 8), "front": (8, 8), "left": (16, 8), "back": (24, 8)}
BODY = {"top": (20, 16), "bottom": (28, 16), "right": (16, 20), "front": (20, 20), "left": (28, 20), "back": (32, 20)}
LIMBS = {  # w, d = 4: every arm and leg face is 4 wide (classic 4-pixel arms)
    "right_arm": {"top": (44, 16), "bottom": (48, 16), "right": (40, 20), "front": (44, 20), "left": (48, 20), "back": (52, 20)},
    "left_arm": {"top": (36, 48), "bottom": (40, 48), "right": (32, 52), "front": (36, 52), "left": (40, 52), "back": (44, 52)},
    "right_leg": {"top": (4, 16), "bottom": (8, 16), "right": (0, 20), "front": (4, 20), "left": (8, 20), "back": (12, 20)},
    "left_leg": {"top": (20, 48), "bottom": (24, 48), "right": (16, 52), "front": (20, 52), "left": (24, 52), "back": (28, 52)},
}


def _solid(part: Any, w: int, h: int) -> Any:
    """Shrink a part to w×h pixels; see-through pixels take the part's average colour (the skin's base layer must be
    solid)."""
    from PIL import Image
    if part.width < 1 or part.height < 1:
        return Image.new("RGB", (w, h), (128, 128, 128))
    small = part.resize((w, h), Image.BOX)
    px = list(small.getdata())
    seen = [p for p in px if p[3] > 100]
    avg = tuple(sum(p[i] for p in seen) // len(seen) for i in range(3)) if seen else (128, 128, 128)
    out = Image.new("RGB", (w, h))
    out.putdata([p[:3] if p[3] > 100 else avg for p in px])
    return out


def _avg(im: Any, box: tuple[int, int, int, int]) -> tuple[int, int, int]:
    px = list(im.crop(box).getdata())
    return tuple(sum(p[i] for p in px) // max(1, len(px)) for i in range(3))  # type: ignore[return-value]


def _band(alpha: Any, y0: int, y1: int) -> tuple[int, int]:
    """Left and right edge of what's drawn between two heights."""
    box = alpha.crop((0, y0, alpha.width, max(y0 + 1, y1))).getbbox()
    return (box[0], box[2]) if box else (0, alpha.width)


def _neck(alpha: Any) -> int:
    """The narrowest row between 8% and 30% of the height: where the head ends."""
    h = alpha.height
    best, at = None, int(h * 0.18)
    for y in range(int(h * 0.08), int(h * 0.30)):
        row = alpha.crop((0, y, alpha.width, y + 1)).getbbox()
        width = (row[2] - row[0]) if row else 0
        if width and (best is None or width < best):
            best, at = width, y
    return at


def skin_from(rgba: Any) -> Any:
    """A 64×64 Minecraft skin (classic arms) from a full-body cut-out, front view."""
    from PIL import Image
    alpha = rgba.getchannel("A").point(lambda v: 255 if v > 100 else 0)
    box = alpha.getbbox() or (0, 0, rgba.width, rgba.height)
    fig, alpha = rgba.crop(box), alpha.crop(box)
    W, H = fig.size
    neck = _neck(alpha)
    hip = neck + int((H - neck) * 0.45)
    skin = Image.new("RGBA", (64, 64), (0, 0, 0, 0))

    def put(face: Any, at: tuple[int, int]) -> None:
        skin.paste(face.convert("RGBA"), at)

    # head: its own square around the face
    hx0, hx1 = _band(alpha, 0, neck)
    side = max(hx1 - hx0, neck)
    cx = (hx0 + hx1) // 2
    head = fig.crop((cx - side // 2, neck - side, cx + side // 2, neck))
    front = _solid(head, 8, 8)
    hair = _avg(front, (0, 0, 8, 2))
    face_skin = _avg(front, (2, 6, 6, 8))
    put(front, HEAD["front"])
    put(Image.new("RGB", (8, 8), hair), HEAD["top"])
    put(Image.new("RGB", (8, 8), face_skin), HEAD["bottom"])
    back = Image.new("RGB", (8, 8), hair)
    back.paste(Image.new("RGB", (8, 1), face_skin), (0, 7))
    put(back, HEAD["back"])
    for k, col in (("right", 0), ("left", 7)):  # the sides: hair on top, the edge of the face below
        s = Image.new("RGB", (8, 8), hair)
        s.paste(front.crop((col, 4, col + 1, 8)).resize((3, 4)), (2 if k == "right" else 3, 4))
        put(s, HEAD[k])

    # body and arms: the torso band split 1/4 arm, 1/2 body, 1/4 arm (as wide as a Minecraft player)
    tx0, tx1 = _band(alpha, neck, hip)
    q = (tx1 - tx0) / 4
    parts = {"right_arm": (tx0, tx0 + q), "body": (tx0 + q, tx1 - q), "left_arm": (tx1 - q, tx1)}
    for name, (x0, x1) in parts.items():
        w = 8 if name == "body" else 4
        f = _solid(fig.crop((int(x0), neck, int(round(x1)), hip)), w, 12)
        faces = BODY if name == "body" else LIMBS[name]
        put(f, faces["front"])
        put(f.transpose(Image.FLIP_LEFT_RIGHT), faces["back"])
        put(f.crop((0, 0, 1, 12)).resize((4, 12)), faces["right"])
        put(f.crop((w - 1, 0, w, 12)).resize((4, 12)), faces["left"])
        put(Image.new("RGB", (w, 4), _avg(f, (0, 0, w, 1))), faces["top"])
        put(Image.new("RGB", (w, 4), _avg(f, (0, 11, w, 12))), faces["bottom"])

    # legs: the rest, split down the middle
    lx0, lx1 = _band(alpha, hip, H)
    mid = (lx0 + lx1) // 2
    for name, (x0, x1) in {"right_leg": (lx0, mid), "left_leg": (mid, lx1)}.items():
        f = _solid(fig.crop((x0, hip, max(x0 + 1, x1), H)), 4, 12)
        faces = LIMBS[name]
        put(f, faces["front"])
        put(f.transpose(Image.FLIP_LEFT_RIGHT), faces["back"])
        put(f.crop((0, 0, 1, 12)).resize((4, 12)), faces["right"])
        put(f.crop((3, 0, 4, 12)).resize((4, 12)), faces["left"])
        put(Image.new("RGB", (4, 4), _avg(f, (0, 0, 4, 1))), faces["top"])
        put(Image.new("RGB", (4, 4), _avg(f, (0, 11, 4, 12))), faces["bottom"])
    return skin


def make_skin(image_id: str, character_id: str = "") -> dict[str, Any]:
    im, path = _picture(image_id)
    rgba = cut_out(path)
    skin = skin_from(rgba)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}.png"
    skin.save(FIG_DIR / name)
    ch = db.get_character(character_id) if character_id else None
    title = (ch or {}).get("name") or (im.get("prompt") or "Skin")[:40]
    return add("skin", name, image_id, character_id, title, {})


# ---------------- endpoints ----------------

def _err(e: JobError) -> HTTPException:
    return HTTPException(409 if e.code in ("missing_files", "busy") else 400, str(e))


@router.get("/api/figures/status")
def status() -> dict[str, Any]:
    from . import cutout
    from . import shape3d
    return {"kit": FIGURE.status(), "cutout": cutout.status(), "models": shape3d.models_status(),
            "detail": shape3d.detail_status()}


@router.post("/api/figures/install")
async def install(model: str = "hunyuan21") -> dict[str, Any]:
    from . import shape3d
    if model == "trellis2":
        return {"started": shape3d.TRELLIS.install()}
    if model == "detail":
        return {"started": await shape3d.install_detail()}
    return {"started": FIGURE.install()}


@router.post("/api/figures/3d")
async def make_3d(body: FigureIn) -> dict[str, Any]:
    try:
        return start_figure(body)
    except JobError as e:
        raise _err(e) from e


class SkinIn(BaseModel):
    image_id: str = Field(..., min_length=1, max_length=64)
    character_id: str = Field("", max_length=64)


@router.post("/api/figures/skin")
def api_skin(body: SkinIn) -> dict[str, Any]:
    try:
        return make_skin(body.image_id, body.character_id)
    except JobError as e:
        raise _err(e) from e


@router.get("/api/figures/jobs")
def jobs() -> list[dict[str, Any]]:
    return [j for j in manager.list() if j["kit"] in ("figure", "trellis2")]


@router.post("/api/figures/jobs/{jid}/cancel")
def cancel(jid: str) -> dict[str, bool]:
    return {"ok": manager.cancel(jid)}


@router.get("/api/figures")
def api_list(kind: str = "", character_id: str = "") -> list[dict[str, Any]]:
    return list_all(kind, character_id)


@router.get("/api/figures/{fid}/file")
def api_file(fid: str, fmt: str = "", download: bool = False) -> Response:
    import re
    f = get(fid)
    if not f:
        raise HTTPException(404, "Not found")
    path = FIG_DIR / f["file"]
    if fmt in ("stl", "3mf"):
        path = path.with_suffix("." + fmt)
    if not path.exists():
        raise HTTPException(404, "The file is gone.")
    safe = re.sub(r"[^A-Za-z0-9 _-]+", "", f["title"]).strip().replace(" ", "_") or "figure"
    media = {".glb": "model/gltf-binary", ".stl": "model/stl", ".png": "image/png",
             ".3mf": "model/3mf"}[path.suffix]
    return FileResponse(path, media_type=media, filename=f"{safe[:50]}{path.suffix}" if download else None)


@router.delete("/api/figures/{fid}")
def api_delete(fid: str) -> dict[str, bool]:
    return {"ok": remove(fid)}
