import base64
import io
import json
import struct
import zipfile

import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def _photo_url(w=320, h=200, color=(120, 90, 60)):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), color)
    ImageDraw.Draw(im).ellipse((w // 3, h // 4, 2 * w // 3, 3 * h // 4), fill=(200, 180, 160))
    b = io.BytesIO()
    im.save(b, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


@pytest.fixture()
def fake_cutout(monkeypatch):
    from PIL import Image, ImageDraw

    from burrow import cutout
    monkeypatch.setattr(cutout, "fetch", lambda: True)

    def mask(img):
        m = Image.new("L", img.size, 0)
        w, h = img.size
        ImageDraw.Draw(m).ellipse((w // 3, h // 4, 2 * w // 3, 3 * h // 4), fill=255)
        return m
    monkeypatch.setattr(cutout, "mask", mask)


def test_import_fix_batch(client, fake_cutout):
    p = client.post("/api/studio/import", json={"data": _photo_url(), "name": "holiday.jpg"}).json()
    assert p["params"]["photo"] is True and p["prompt"] == "holiday"
    f = client.post(f"/api/studio/{p['id']}/fix", json={"auto": True, "warmth": 0.3, "crop": "1:1", "turn": 1}).json()
    assert f["width"] == f["height"] == 200 and f["params"]["edited_from"] == p["id"]
    r = client.post(f"/api/studio/{p['id']}/fix", json={"background": "remove"}).json()
    assert r["file"].endswith(".png")
    assert client.post(f"/api/studio/{p['id']}/preview", json={"bw": True, "restore": True}).status_code == 200
    z = client.post("/api/studio/batch", json={"ids": [p["id"], f["id"]], "ops": {"max_side": 100}, "fmt": "webp",
                                                "label": "Ben 2026", "name": "trip"})
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert names == ["trip-001.webp", "trip-002.webp"]
    g = client.post("/api/studio/batch", json={"ids": [p["id"]], "to": "gallery", "ops": {"bw": True}}).json()
    assert len(g["made"]) == 1


def test_layers_and_print(client, fake_cutout):
    p = client.post("/api/studio/import", json={"data": _photo_url(600, 400), "name": "x"}).json()
    z = zipfile.ZipFile(io.BytesIO(client.post(f"/api/studio/{p['id']}/layers").content))
    assert {"layers.ora", "front.png", "background.png"} <= set(z.namelist())
    ora = zipfile.ZipFile(io.BytesIO(z.read("layers.ora")))
    assert ora.namelist()[0] == "mimetype" and ora.read("mimetype") == b"image/openraster"
    checks = client.get(f"/api/studio/{p['id']}/print-check").json()
    assert all(not c["sharp"] for c in checks if c["id"] == "a2")
    r = client.get(f"/api/studio/{p['id']}/print?product=photo6x4")
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and int(r.headers["x-print-dpi"]) < 200
    s = client.get(f"/api/studio/{p['id']}/print?product=sticker")
    assert s.content.startswith(b"\x89PNG")


def test_library_and_collage(client, monkeypatch):
    from burrow import studio, tagger
    a = client.post("/api/studio/import", json={"data": _photo_url(), "name": "a"}).json()
    b = client.post("/api/studio/import", json={"data": _photo_url(color=(10, 40, 90)), "name": "b"}).json()
    monkeypatch.setattr(tagger, "have_model", lambda: True)
    monkeypatch.setattr(tagger, "raw_tags", lambda data: ([("beach", 0.9), ("sky", 0.8), ("rating", 0.9)], []))
    monkeypatch.setattr(tagger, "is_look", lambda t: False)
    for _ in range(3):
        client.post("/api/studio/import", json={"data": _photo_url(), "name": "more"})
    assert studio.sort_new() >= 5
    lib = client.get("/api/studio/library").json()
    assert any(x["name"] == "beach" for x in lib["albums"]) and lib["photos"] >= 5
    found = client.get("/api/studio/library/find?words=beach").json()
    assert any(x["id"] == a["id"] for x in found)
    c = client.post("/api/studio/collage", json={"ids": [a["id"], b["id"]], "title": "Summer", "shape": "wide"}).json()
    assert c["width"] == 2400


def _st(path, tensors, dtype="F16"):
    import numpy as np
    head, blob, off = {}, b"", 0
    for k, arr in tensors.items():
        raw = np.asarray(arr, dtype="<f2" if dtype == "F16" else "<f4").tobytes()
        head[k] = {"dtype": dtype, "shape": list(np.asarray(arr).shape), "data_offsets": [off, off + len(raw)]}
        blob += raw
        off += len(raw)
    hj = json.dumps(head).encode()
    path.write_bytes(struct.pack("<Q", len(hj)) + hj + blob)


def test_mix_files(tmp_path):
    import numpy as np

    from burrow import studio
    a, b, out = tmp_path / "a.safetensors", tmp_path / "b.safetensors", tmp_path / "out.safetensors"
    _st(a, {"w": [1.0, 2.0], "only_a": [5.0]})
    _st(b, {"w": [3.0, 6.0]})
    r = studio.mix_files(a, b, out, 0.75)
    assert r == {"mixed": 1, "copied": 1}
    h, start = studio._header(out)
    raw = out.read_bytes()
    w = np.frombuffer(raw[start + h["w"]["data_offsets"][0]: start + h["w"]["data_offsets"][1]], "<f2")
    assert list(w) == [1.5, 3.0] and "burrow_mix" in h["__metadata__"]
    x = np.array([1.5, -2.25], dtype=np.float32)
    assert list(studio._as_f32(studio._back(x, "BF16"), "BF16")) == [1.5, -2.25]
