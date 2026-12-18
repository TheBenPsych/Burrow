"""v0.70.0 Small 3D toolkit on the processor: write GLB files (colours, skins, animations), clean up and measure
meshes for 3D printing, simplify them, and draw them from any angle without a graphics card."""

from __future__ import annotations

import json
import struct
from typing import Any

import numpy as np


# ---------------------------------------------------------------------------------------------- GLB writer

def write_glb(verts: np.ndarray, tris: np.ndarray, colors: np.ndarray | None = None,
              skin: dict[str, Any] | None = None, animations: list[dict[str, Any]] | None = None) -> bytes:
    """A GLB with one mesh. colors: N×3 (0..1) vertex colours. skin: {"joints": [{"name", "parent", "pos"}],
    "weights": N×4 float, "indices": N×4 int}. animations: [{"name", "times": [..], "joints": {name: [quat, ...]}}]."""
    verts = np.ascontiguousarray(verts, np.float32)
    tris = np.ascontiguousarray(tris, np.uint32)
    blob = bytearray()
    views: list[dict[str, Any]] = []
    accs: list[dict[str, Any]] = []

    def add(arr: np.ndarray, kind: str, ctype: int, target: int | None = None, minmax: bool = False) -> int:
        while len(blob) % 4:
            blob.append(0)
        data = np.ascontiguousarray(arr).tobytes()
        v: dict[str, Any] = {"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)}
        if target:
            v["target"] = target
        views.append(v)
        blob.extend(data)
        a: dict[str, Any] = {"bufferView": len(views) - 1, "componentType": ctype, "count": int(len(arr)), "type": kind}
        if minmax:
            a["min"] = [float(x) for x in np.atleast_2d(arr).min(axis=0)] if arr.ndim > 1 else [float(arr.min())]
            a["max"] = [float(x) for x in np.atleast_2d(arr).max(axis=0)] if arr.ndim > 1 else [float(arr.max())]
        accs.append(a)
        return len(accs) - 1

    attrs: dict[str, int] = {"POSITION": add(verts, "VEC3", 5126, 34962, True)}
    if colors is not None:
        attrs["COLOR_0"] = add(np.ascontiguousarray(colors, np.float32), "VEC3", 5126, 34962)
    nodes: list[dict[str, Any]] = []
    doc: dict[str, Any] = {"asset": {"version": "2.0", "generator": "Burrow"}, "scene": 0}
    if skin:
        attrs["JOINTS_0"] = add(np.asarray(skin["indices"], np.uint16), "VEC4", 5123, 34962)
        attrs["WEIGHTS_0"] = add(np.asarray(skin["weights"], np.float32), "VEC4", 5126, 34962)
    idx = add(tris.reshape(-1), "SCALAR", 5125, 34963)
    doc["meshes"] = [{"primitives": [{"attributes": attrs, "indices": idx, "mode": 4,
                                      "material": 0}]}]
    doc["materials"] = [{"pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0,
                                                  "roughnessFactor": 0.8}, "doubleSided": True}]
    nodes.append({"name": "mesh", "mesh": 0})
    if skin:
        joints = skin["joints"]
        first = len(nodes)
        names = {j["name"]: first + k for k, j in enumerate(joints)}
        for j in joints:
            pos = np.asarray(j["pos"], np.float32)
            parent = next((p for p in joints if p["name"] == j["parent"]), None)
            local = pos - np.asarray(parent["pos"], np.float32) if parent else pos
            nodes.append({"name": j["name"], "translation": [float(x) for x in local]})
        for j in joints:
            kids = [names[c["name"]] for c in joints if c["parent"] == j["name"]]
            if kids:
                nodes[names[j["name"]]]["children"] = kids
        ibm = np.zeros((len(joints), 16), np.float32)
        for k, j in enumerate(joints):
            m = np.eye(4, dtype=np.float32)
            m[:3, 3] = -np.asarray(j["pos"], np.float32)
            ibm[k] = m.T.reshape(-1)  # column-major
        doc["skins"] = [{"joints": [names[j["name"]] for j in joints], "inverseBindMatrices": add(ibm, "MAT4", 5126),
                         "skeleton": first}]
        nodes[0]["skin"] = 0
        roots = [names[j["name"]] for j in joints if not j["parent"]]
        doc["scenes"] = [{"nodes": [0, *roots]}]
        anims = []
        for an in animations or []:
            t = add(np.asarray(an["times"], np.float32), "SCALAR", 5126, None, True)
            samplers, channels = [], []
            for jn, quats in an["joints"].items():
                if jn not in names:
                    continue
                samplers.append({"input": t, "output": add(np.asarray(quats, np.float32), "VEC4", 5126), "interpolation": "LINEAR"})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": names[jn], "path": "rotation"}})
            if channels:
                anims.append({"name": an["name"], "samplers": samplers, "channels": channels})
        if anims:
            doc["animations"] = anims
    else:
        doc["scenes"] = [{"nodes": [0]}]
    doc["nodes"] = nodes
    doc["accessors"] = accs
    doc["bufferViews"] = views
    while len(blob) % 4:
        blob.append(0)
    doc["buffers"] = [{"byteLength": len(blob)}]
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js
            + struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))


def quat(axis: tuple[float, float, float], degrees: float) -> list[float]:
    a = np.asarray(axis, np.float64)
    a /= np.linalg.norm(a)
    h = np.radians(degrees) / 2
    return [*(a * np.sin(h)).tolist(), float(np.cos(h))]


# ---------------------------------------------------------------------------------------------- clean-up and measuring

def weld(verts: np.ndarray, tris: np.ndarray, tol: float = 1e-5) -> tuple[np.ndarray, np.ndarray]:
    """Join vertices at the same spot and drop flat or repeated triangles."""
    span = float(np.ptp(verts, axis=0).max()) or 1.0
    key = np.round(verts / (span * tol)).astype(np.int64)
    _u, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    v = verts[first]
    t = inv.reshape(-1)[tris]
    ok = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
    t = t[ok]
    srt = np.sort(t, axis=1)
    _u2, keep = np.unique(srt, axis=0, return_index=True)
    return v, t[np.sort(keep)]


def volume(verts: np.ndarray, tris: np.ndarray) -> float:
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def edges_report(tris: np.ndarray) -> dict[str, int]:
    e = np.sort(np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1)
    _u, counts = np.unique(e, axis=0, return_counts=True)
    return {"open_edges": int((counts == 1).sum()), "shared_by_3_or_more": int((counts > 2).sum())}


def simplify(verts: np.ndarray, tris: np.ndarray, target: int, colors: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    """Fewer triangles by snapping vertices to a grid (fast, keeps the overall shape)."""
    if len(tris) <= target:
        return verts, tris, colors
    lo, span = verts.min(axis=0), float(np.ptp(verts, axis=0).max()) or 1.0
    cells = int(np.sqrt(target / 2)) * 2
    for _ in range(12):
        key = np.floor((verts - lo) / span * cells).astype(np.int64)
        _u, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
        inv = inv.reshape(-1)
        t = inv[tris]
        ok = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
        if ok.sum() <= target or cells < 8:
            break
        cells = int(cells * 0.85)
    sums = np.zeros((len(cnt), 3))
    np.add.at(sums, inv, verts)
    v = (sums / cnt[:, None]).astype(np.float32)
    c = None
    if colors is not None:
        cs = np.zeros((len(cnt), 3))
        np.add.at(cs, inv, colors)
        c = (cs / cnt[:, None]).astype(np.float32)
    t = t[ok]
    return v, t, c


def print_report(verts: np.ndarray, tris: np.ndarray, mm_per_unit: float = 1.0, price_per_kg: float = 20.0,
                 infill: float = 0.15) -> dict[str, Any]:
    """Size, volume, filament and time guesses for a print, and what would make it fail."""
    v = verts * mm_per_unit
    size = np.ptp(v, axis=0)
    vol_cm3 = abs(volume(v, tris)) / 1000
    a, b, c = v[tris[:, 0]], v[tris[:, 1]], v[tris[:, 2]]
    cr = np.cross(b - a, c - a)
    areas = np.linalg.norm(cr, axis=1) / 2
    area_cm2 = float(areas.sum()) / 100
    n = cr / np.maximum(np.linalg.norm(cr, axis=1, keepdims=True), 1e-12)
    low = (a[:, 2] + b[:, 2] + c[:, 2]) / 3 > v[:, 2].min() + 0.5  # not lying on the bed
    overhang = float(areas[(n[:, 2] < -0.7) & low].sum() / max(areas.sum(), 1e-9))
    shell_cm3 = area_cm2 * 0.12  # about three 0.4 mm walls
    used_cm3 = min(vol_cm3, shell_cm3 + max(0.0, vol_cm3 - shell_cm3) * infill)
    grams = used_cm3 * 1.24  # PLA
    er = edges_report(tris)
    problems = []
    if er["open_edges"]:
        problems.append(f"{er['open_edges']} open edges: there are holes in the surface (Repair closes small ones).")
    if overhang > 0.08:
        problems.append(f"About {overhang * 100:.0f}% of the surface hangs over empty space: turn on supports.")
    if size.min() < 2:
        problems.append("Some part is under 2 mm thick: make it bigger or it may break.")
    return {"size_mm": [round(float(x), 1) for x in size], "volume_cm3": round(vol_cm3, 1), "grams": round(grams, 1),
            "cost": round(grams / 1000 * price_per_kg, 2), "hours": round(max(0.2, used_cm3 / 11 + area_cm2 / 900), 1),
            "triangles": int(len(tris)), "watertight": er["open_edges"] == 0, "overhang": round(overhang, 3),
            "problems": problems}


def repair(verts: np.ndarray, tris: np.ndarray, flat_base_mm: float = 0.0, height_mm: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """Weld, close small holes (fans over each hole loop), face the outside out, optionally flatten the bottom and scale.
    Expects Z up."""
    v, t = weld(verts, tris)
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    srt = np.sort(e, axis=1)
    _u, inv, counts = np.unique(srt, axis=0, return_inverse=True, return_counts=True)
    open_e = e[counts[inv.reshape(-1)] == 1]
    if 0 < len(open_e) < 20000:
        nxt = {int(a): int(b) for a, b in open_e}
        seen: set[int] = set()
        new_v, new_t = [v], [t]
        base = len(v)
        for start in list(nxt):
            if start in seen:
                continue
            loop, cur = [], start
            while cur in nxt and cur not in seen and len(loop) < 5000:
                seen.add(cur)
                loop.append(cur)
                cur = nxt[cur]
            if len(loop) >= 3 and cur == start:
                centre = v[loop].mean(axis=0)
                new_v.append(centre[None])
                ci = base
                base += 1
                new_t.append(np.array([[loop[k + 1 if k + 1 < len(loop) else 0], loop[k], ci] for k in range(len(loop))]))
        v, t = np.concatenate(new_v).astype(np.float32), np.concatenate(new_t).astype(np.int64)
    if volume(v, t) < 0:
        t = t[:, ::-1]
    if height_mm:
        lo, hi = v.min(axis=0), v.max(axis=0)
        v = (v - [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]) * (height_mm / max(hi[2] - lo[2], 1e-6))
    if flat_base_mm:
        z0 = v[:, 2].min() + flat_base_mm
        v = v.copy()
        v[:, 2] = np.maximum(v[:, 2], z0) - z0
    return v.astype(np.float32), t


def stl(verts: np.ndarray, tris: np.ndarray, title: bytes = b"Burrow") -> bytes:
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    n = np.cross(b - a, c - a)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(tris), dtype=[("n", "<f4", 3), ("a", "<f4", 3), ("b", "<f4", 3), ("c", "<f4", 3), ("x", "<u2")])
    rec["n"], rec["a"], rec["b"], rec["c"] = n, a, b, c
    return title[:80].ljust(80, b" ") + struct.pack("<I", len(tris)) + rec.tobytes()


def write_3mf(verts: np.ndarray, tris: np.ndarray, title: str = "Burrow") -> bytes:
    """A 3MF file (v0.99.0): the ZIP that slicers (Bambu Studio, PrusaSlicer, Cura) open with the size kept, in mm.
    verts are already in millimetres, Z up."""
    import io
    import zipfile
    from xml.sax.saxutils import escape
    vx = "".join(f'<vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in verts.tolist())
    tx = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris.astype(int).tolist())
    model = ('<?xml version="1.0" encoding="UTF-8"?>'
             '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             f'<metadata name="Title">{escape(title)}</metadata><metadata name="Application">Burrow</metadata>'
             f'<resources><object id="1" type="model"><mesh><vertices>{vx}</vertices><triangles>{tx}</triangles>'
             '</mesh></object></resources><build><item objectid="1"/></build></model>')
    types = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", model)
    return buf.getvalue()


def read_stl(data: bytes) -> tuple[np.ndarray, np.ndarray]:
    if data[:5].lower() == b"solid" and b"facet" in data[:400]:
        nums = [list(map(float, ln.split()[1:4])) for ln in data.decode("ascii", "replace").splitlines() if ln.strip().startswith("vertex")]
        v = np.asarray(nums, np.float32)
    else:
        n = struct.unpack_from("<I", data, 80)[0]
        rec = np.frombuffer(data, dtype=[("n", "<f4", 3), ("a", "<f4", 3), ("b", "<f4", 3), ("c", "<f4", 3), ("x", "<u2")],
                            count=n, offset=84)
        v = np.stack([rec["a"], rec["b"], rec["c"]], axis=1).reshape(-1, 3)
    t = np.arange(len(v)).reshape(-1, 3)
    return weld(v, t)


def read_obj(text: str) -> tuple[np.ndarray, np.ndarray]:
    vs, fs = [], []
    for ln in text.splitlines():
        p = ln.split()
        if not p:
            continue
        if p[0] == "v":
            vs.append([float(x) for x in p[1:4]])
        elif p[0] == "f":
            idx = [int(x.split("/")[0]) for x in p[1:]]
            idx = [i - 1 if i > 0 else len(vs) + i for i in idx]
            fs += [[idx[0], idx[k], idx[k + 1]] for k in range(1, len(idx) - 1)]
    return np.asarray(vs, np.float32), np.asarray(fs, np.int64)


# ---------------------------------------------------------------------------------------------- drawing

def render(verts: np.ndarray, tris: np.ndarray, colors: np.ndarray | None = None, yaw: float = 30, pitch: float = 15,
           size: int = 512, background: tuple[int, int, int, int] = (0, 0, 0, 0), max_tris: int = 80000) -> Any:
    """The mesh drawn from an angle (Y up), with soft light, on the processor."""
    from PIL import Image, ImageDraw
    if len(tris) > max_tris:
        verts, tris, colors = simplify(verts, tris, max_tris, colors)
    y, p = np.radians(yaw), np.radians(pitch)
    ry = np.array([[np.cos(y), 0, np.sin(y)], [0, 1, 0], [-np.sin(y), 0, np.cos(y)]])
    rx = np.array([[1, 0, 0], [0, np.cos(p), -np.sin(p)], [0, np.sin(p), np.cos(p)]])
    v = (verts - (verts.min(axis=0) + verts.max(axis=0)) / 2) @ (rx @ ry).T
    span = float(np.ptp(v[:, :2], axis=0).max()) or 1.0
    s = size * 0.9 / span
    x = v[:, 0] * s + size / 2
    yy = size / 2 - v[:, 1] * s
    a, b, c = v[tris[:, 0]], v[tris[:, 1]], v[tris[:, 2]]
    n = np.cross(b - a, c - a)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    light = np.array([0.4, 0.6, 0.7])
    light /= np.linalg.norm(light)
    shade = 0.35 + 0.65 * np.abs(n @ light)
    if colors is not None:
        base = colors[tris].mean(axis=1)
    else:
        base = np.tile([0.78, 0.76, 0.74], (len(tris), 1))
    col = np.clip(base * shade[:, None] * 255, 0, 255).astype(np.uint8)
    depth = (a[:, 2] + b[:, 2] + c[:, 2]) / 3
    order = np.argsort(depth)  # far first (camera looks down -Z: bigger z is nearer)
    im = Image.new("RGBA", (size, size), background)
    d = ImageDraw.Draw(im)
    xs, ys = x[tris], yy[tris]
    for i in order:
        d.polygon([(xs[i, 0], ys[i, 0]), (xs[i, 1], ys[i, 1]), (xs[i, 2], ys[i, 2])], fill=(*col[i], 255))
    return im


# ---------------------------------------------------------------------------------------------- v0.96.0 parts that fit

def surface_samples(verts: np.ndarray, tris: np.ndarray, n: int = 6000) -> tuple[np.ndarray, np.ndarray]:
    """Points on the surface (triangle centres, the biggest first when there are many) and their outward normals."""
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    cr = np.cross(b - a, c - a)
    area = np.linalg.norm(cr, axis=1)
    keep = np.argsort(-area)[:n] if len(tris) > n else np.arange(len(tris))
    pts = ((a + b + c) / 3)[keep]
    nrm = cr[keep] / np.maximum(area[keep, None], 1e-12)
    return pts.astype(np.float32), nrm.astype(np.float32)


def fit_report(a_verts: np.ndarray, a_tris: np.ndarray, b_verts: np.ndarray, b_tris: np.ndarray,
               touch_mm: float = 1.0) -> dict[str, Any]:
    """How two printed parts, placed where they go together, fit: overlap, the gap where they meet, and what to change.
    Both in mm, in the same position as in the assembly."""
    pa, _ = surface_samples(a_verts, a_tris)
    pb, nb = surface_samples(b_verts, b_tris)
    near = np.empty(len(pa), np.float32)
    inside = np.zeros(len(pa), bool)
    for k in range(0, len(pa), 512):
        d = pa[k:k + 512, None, :] - pb[None, :, :]
        dist = np.einsum("ijk,ijk->ij", d, d)
        j = dist.argmin(axis=1)
        near[k:k + 512] = np.sqrt(dist[np.arange(len(j)), j])
        inside[k:k + 512] = np.einsum("ij,ij->i", d[np.arange(len(j)), j], nb[j]) < 0
    signed = np.where(inside, -near, near)
    closest = float(signed.min())
    meet = signed[signed < touch_mm]
    out: dict[str, Any] = {"closest_mm": round(closest, 2), "touching_share": round(float(len(meet) / max(len(pa), 1)), 3)}
    if not len(meet):
        out.update(verdict="apart", advice=f"The parts don't meet (closest {closest:.1f} mm apart). Put them in the "
                   "position they go together, then check again.")
        return out
    overlap = float(-meet.min()) if meet.min() < 0 else 0.0
    gap = float(np.median(np.clip(meet, 0, None)))
    out.update(overlap_mm=round(overlap, 2), gap_mm=round(gap, 2))
    if overlap > 0.05:
        out.update(verdict="overlap", advice=f"They overlap by about {overlap:.2f} mm, so they won't go together. Make "
                   f"the inner part {overlap + 0.25:.2f} mm smaller (or the hole that much bigger) for an easy fit.")
    elif gap < 0.15:
        out.update(verdict="tight", advice=f"Only about {gap:.2f} mm between them: too tight for most printers. Aim for "
                   "0.2 to 0.3 mm for parts that slide, 0.1 mm for a press fit.")
    elif gap <= 0.45:
        out.update(verdict="good", advice=f"About {gap:.2f} mm between them: a good fit for most printers.")
    else:
        out.update(verdict="loose", advice=f"About {gap:.2f} mm between them: they'll be loose. Make the gap 0.2 to "
                   "0.3 mm if they should hold together.")
    return out


# ---------------------------------------------------------------------------------------------- measured drawing

def drawing_svg(verts: np.ndarray, tris: np.ndarray, title: str = "") -> str:
    """A measured drawing: front, side and top views with their sizes in mm (Z up)."""
    import html
    if len(tris) > 4000:
        verts, tris, _ = simplify(verts, tris, 4000)
    lo, hi = verts.min(axis=0), verts.max(axis=0)
    size = hi - lo
    views = [("Front", 0, 2), ("Side", 1, 2), ("Top", 0, 1)]
    box = 240
    scale = box / max(float(size.max()), 1e-6)
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="900" height="380" viewBox="0 0 900 380" '
             'font-family="Segoe UI, Arial, sans-serif" font-size="13">', '<rect width="900" height="380" fill="#fff"/>']
    if title:
        parts.append(f'<text x="20" y="24" font-size="15" font-weight="600">{html.escape(title[:80])}</text>')
    for i, (name, ax, ay) in enumerate(views):
        ox, oy = 40 + i * 290, 60
        w, h = float(size[ax]) * scale, float(size[ay]) * scale
        poly = []
        for t in tris:
            pts = [(ox + (float(verts[k, ax]) - float(lo[ax])) * scale,
                    oy + box - (float(verts[k, ay]) - float(lo[ay])) * scale) for k in t]
            poly.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z")
        parts.append(f'<path d="{"".join(poly)}" fill="#9aa4b2" stroke="#9aa4b2" stroke-width="0.3"/>')
        by = oy + box + 18
        parts.append(f'<line x1="{ox}" y1="{by}" x2="{ox + w:.1f}" y2="{by}" stroke="#333"/>'
                     f'<line x1="{ox}" y1="{by - 5}" x2="{ox}" y2="{by + 5}" stroke="#333"/>'
                     f'<line x1="{ox + w:.1f}" y1="{by - 5}" x2="{ox + w:.1f}" y2="{by + 5}" stroke="#333"/>'
                     f'<text x="{ox + w / 2:.1f}" y="{by + 16}" text-anchor="middle">{float(size[ax]):.1f} mm</text>')
        rx = ox + w + 14
        parts.append(f'<line x1="{rx:.1f}" y1="{oy + box - h:.1f}" x2="{rx:.1f}" y2="{oy + box}" stroke="#333"/>'
                     f'<text x="{rx + 6:.1f}" y="{oy + box - h / 2:.1f}">{float(size[ay]):.1f} mm</text>')
        parts.append(f'<text x="{ox}" y="{oy - 10}" font-weight="600">{name}</text>')
    parts.append("</svg>")
    return "".join(parts)
