import io
import json
import zipfile

import numpy as np
import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def _box(w=1.0, h=2.0, d=0.6):
    v = np.array([[0, 0, 0], [w, 0, 0], [w, h, 0], [0, h, 0], [0, 0, d], [w, 0, d], [w, h, d], [0, h, d]], np.float32)
    t = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6],
                  [1, 2, 6], [1, 6, 5], [0, 4, 7], [0, 7, 3]])
    return v - [w / 2, 0, d / 2], t


def _person_png(tmp=None):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (300, 600), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((115, 20, 185, 90), fill=(240, 200, 170, 255))
    d.rectangle((105, 95, 195, 320), fill=(40, 80, 200, 255))
    d.rectangle((60, 100, 100, 300), fill=(240, 200, 170, 255))
    d.rectangle((200, 100, 240, 300), fill=(240, 200, 170, 255))
    d.rectangle((110, 320, 145, 580), fill=(30, 30, 30, 255))
    d.rectangle((155, 320, 190, 580), fill=(30, 30, 30, 255))
    return im


@pytest.fixture()
def fake_pose(monkeypatch):
    from burrow import pose
    monkeypatch.setattr(pose, "have_model", lambda: False)
    monkeypatch.setattr(pose, "fetch", lambda: False)


def test_paint_rig_and_glb(fake_pose):
    from burrow import figure, meshkit, three
    v, t = _box()
    cols = three.paint(v, _person_png())
    assert cols.shape == (8, 3) and cols.max() <= 1
    sk = three.rig(v, three._pose_points_default())
    assert len(sk["joints"]) == len(three.BONES)
    assert np.allclose(sk["weights"].sum(axis=1), 1, atol=1e-4)
    glb = meshkit.write_glb(v, t, cols, sk, three.animations())
    vv, tt = figure.glb_mesh(glb)
    assert vv.shape == (8, 3) and tt.shape == (12, 3)
    n = int.from_bytes(glb[12:16], "little")
    doc = json.loads(glb[20:20 + n])
    assert doc["skins"][0]["joints"] and [a["name"] for a in doc["animations"]] == ["Wave", "Idle", "Walk"]


def test_print_helper(client):
    from burrow import meshkit
    v, t = _box(20, 30, 10)
    stl = meshkit.stl(v, t[:-1])  # a hole
    r = client.post("/api/3d/print/check?name=box.stl", content=stl).json()
    assert not r["watertight"] and r["problems"]
    r = client.post("/api/3d/print/fix?name=box.stl&height_mm=60&flat_base_mm=0.5", content=stl)
    assert r.status_code == 200
    rep = json.loads(r.headers["X-Print-Report"])
    assert rep["watertight"] and abs(rep["size_mm"][2] - 59.5) < 1
    obj = "v 0 0 0\nv 10 0 0\nv 0 10 0\nv 0 0 10\nf 1 3 2\nf 1 2 4\nf 1 4 3\nf 2 3 4\n"
    r = client.post("/api/3d/print/check?name=t.obj", content=obj.encode()).json()
    assert r["watertight"] and r["volume_cm3"] > 0


def test_material_skybox_and_render():
    from PIL import Image

    from burrow import meshkit, three
    rng = np.random.default_rng(1)
    pic = Image.fromarray((rng.random((256, 256, 3)) * 255).astype(np.uint8))
    maps = three.material_maps(pic, size=256)
    assert set(maps) == {"color", "normal", "height", "roughness", "ao", "metallic"}
    n = np.asarray(maps["normal"])
    assert n[..., 2].mean() > 180  # mostly facing out
    assert three.ball(maps, 128).size == (128, 128)
    pano = Image.new("RGB", (512, 256))
    pano.paste((200, 100, 50), (0, 0, 512, 128))
    faces = three.equirect_to_faces(pano, 64)
    assert set(faces) == {"px", "nx", "py", "ny", "pz", "nz"}
    assert np.asarray(faces["py"]).mean(axis=(0, 1))[0] > 150 and np.asarray(faces["ny"]).mean() < 10
    v, t = _box()
    im = meshkit.render(v, t, None, 45, 20, 128)
    assert im.getbbox() is not None


def test_puppet(client, fake_pose):
    from burrow import config, db, three
    pup = three.puppet(_person_png())
    names = {p["name"] for p in pup["parts"]}
    assert {"head", "torso"} <= names and len(names) >= 6
    fr = three.pose_frame(pup, {"upper_arm_R": -90})
    assert fr.size == (300, 600)
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    flat = _person_png().convert("RGB")
    flat.save(config.GALLERY_DIR / "puppet-test.png")
    iid = db.add_image("puppet-test.png", 300, 600, "test", {})["id"]
    from burrow import cutout
    import pytest as _p
    mp = _p.MonkeyPatch()
    mp.setattr(cutout, "cut", lambda src, height=1024: None)
    try:
        r = client.post("/api/3d/puppet", json={"image_id": iid})
    finally:
        mp.undo()
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert {"rig.json", "preview.html", "wave.gif", "parts/head.png"} <= set(z.namelist())


def test_sprites_and_rig_endpoints(client, fake_pose):
    from burrow import figure, meshkit
    v, t = _box()
    figure.FIG_DIR.mkdir(parents=True, exist_ok=True)
    (figure.FIG_DIR / "box-test.glb").write_bytes(meshkit.write_glb(v, t))
    rec = figure.add("3d", "box-test.glb", "", "", "Box", {})
    r = client.post("/api/3d/sprites", json={"figure_id": rec["id"], "directions": 4, "size": 64, "pixel": 16})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert "sheet.png" in z.namelist() and len([n for n in z.namelist() if n.startswith("frames/")]) == 4
    r = client.post("/api/3d/rig", json={"figure_id": rec["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["kind"] == "rigged"
    assert client.get("/api/3d/options").json()["kits"]["dungeon"]
