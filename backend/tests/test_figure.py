"""v0.40.0 3D figures and Minecraft skins."""
import struct
import time

import pytest
from fastapi.testclient import TestClient

from test_images import classes, last_prompt
from test_music import install_kit


def figure_png(path):
    """A simple 'person' on white: a round head, a body with arms, two legs."""
    from PIL import Image, ImageDraw
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (200, 400), "white")
    d = ImageDraw.Draw(im)
    d.ellipse((70, 20, 130, 80), fill=(240, 200, 170))   # face
    d.rectangle((70, 20, 130, 40), fill=(60, 30, 10))     # hair
    d.rectangle((90, 80, 110, 92), fill=(240, 200, 170))  # neck
    d.rectangle((50, 92, 150, 220), fill=(200, 30, 30))   # shirt and arms
    d.rectangle((70, 220, 130, 390), fill=(30, 30, 160))  # trousers
    d.rectangle((98, 230, 102, 390), fill="white")        # the gap between the legs
    im.save(path)


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c
        c.post("/api/images/stop-engine")


@pytest.fixture()
def picture(monkeypatch):
    from burrow import config, cutout, db
    monkeypatch.setattr(cutout, "cut", lambda im, height=900: None)  # use the corner-colour cut-out
    figure_png(config.GALLERY_DIR / "fig.png")
    return db.add_image("fig.png", 200, 400, "standing", {})


def test_skin(client, picture):
    from PIL import Image
    from burrow import figure
    r = client.post("/api/figures/skin", json={"image_id": picture["id"]}).json()
    skin = Image.open(figure.FIG_DIR / r["file"])
    assert skin.size == (64, 64) and skin.mode == "RGBA"
    px = skin.load()
    assert px[1 + 8, 1 + 8][:3][0] < 120          # hair at the top of the face
    assert px[20 + 4, 20 + 6][0] > 150             # a red shirt on the body front
    assert px[4 + 1, 20 + 8][2] > 120              # blue trousers on the right leg
    assert px[44 + 1, 20 + 2][0] > 150             # red sleeve on the right arm
    assert all(px[x, y][3] == 255 for x in range(8, 16) for y in range(8, 16))  # solid head
    assert px[0, 0][3] == 0                        # unused corner stays see-through
    assert client.get(f"/api/figures/{r['id']}/file").status_code == 200


def test_stl_from_glb():
    import numpy as np
    from burrow import figure
    verts = np.array([[0, 0, 0], [1, 0, 0], [0, 2, 0], [0, 0, 1]], dtype="float32")
    idx = np.array([0, 1, 2, 0, 2, 3], dtype="uint32")
    vb, ib = verts.tobytes(), idx.tobytes()
    doc = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(vb) + len(ib)}],
           "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(vb)},
                           {"buffer": 0, "byteOffset": len(vb), "byteLength": len(ib)}],
           "accessors": [{"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3"},
                         {"bufferView": 1, "componentType": 5125, "count": 6, "type": "SCALAR"}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}]}
    import json
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    binary = vb + ib
    glb = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(js) + 8 + len(binary)) + struct.pack("<II", len(js), 0x4E4F534A) \
        + js + struct.pack("<II", len(binary), 0x004E4942) + binary
    v, t = figure.glb_mesh(glb)
    assert v.shape == (4, 3) and t.shape == (2, 3)
    stl = figure.stl_bytes(v, t, 100)
    assert len(stl) == 84 + 2 * 50 and struct.unpack_from("<I", stl, 80)[0] == 2
    tri = np.frombuffer(stl[84:], dtype=[("n", "<f4", 3), ("a", "<f4", 3), ("b", "<f4", 3), ("c", "<f4", 3), ("x", "<u2")])
    zs = np.concatenate([tri["a"][:, 2], tri["b"][:, 2], tri["c"][:, 2]])
    assert abs(zs.min()) < 1e-4 and abs(zs.max() - 100) < 1e-3  # glTF's Y (2 tall) is the printer's Z, 100 mm


def test_3d_figure(client, picture):
    from burrow import figure
    st = client.get("/api/figures/status").json()
    assert not st["kit"]["ready"] and "Hunyuan" in st["kit"]["licence"]
    assert client.post("/api/figures/3d", json={"image_id": picture["id"]}).status_code == 409
    install_kit(figure.FIGURE)
    j = client.post("/api/figures/3d", json={"image_id": picture["id"], "height_mm": 80}).json()
    deadline = time.time() + 40
    while time.time() < deadline:
        j = next(x for x in client.get("/api/figures/jobs").json() if x["id"] == j["id"])
        if j["state"] in ("done", "error"):
            break
        time.sleep(0.1)
    assert j["state"] == "done", j
    p = last_prompt()
    assert {"Hunyuan3Dv2Conditioning", "VAEDecodeHunyuan3D", "VoxelToMesh", "SaveGLB"} <= set(classes(p))
    rec = j["result"]
    assert rec["kind"] == "3d" and (figure.FIG_DIR / rec["file"]).exists()
    assert client.get(f"/api/figures/{rec['id']}/file?download=true").status_code == 200
    assert client.delete(f"/api/figures/{rec['id']}").json()["ok"]
