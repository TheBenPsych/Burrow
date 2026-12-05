"""v0.50: matching texture sets, any picture to a texture, hand edits, animated textures, and testing in Minecraft."""
import base64
import io
import json
import sys
import time

import pytest
from fastapi.testclient import TestClient

from test_images import SDXL
from test_v043_gameart import _wait
from test_video import put


@pytest.fixture(scope="module")
def client():
    from burrow import main
    put("checkpoints", "gameart.safetensors", SDXL)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        from burrow import busy
        deadline = time.time() + 60
        while busy.gpu_jobs() and time.time() < deadline:
            time.sleep(0.2)
        c.post("/api/images/stop-engine")


def _mod(name, mid):
    from burrow import coder
    proj = coder.new_project(name)
    root = coder.project_root(proj["id"])
    (root / "src" / "main" / "resources").mkdir(parents=True, exist_ok=True)
    (root / "src" / "main" / "resources" / "fabric.mod.json").write_text(json.dumps({"id": mid}))
    return proj["id"], root


def test_a_whole_set_shares_one_seed_and_one_palette(client):
    from PIL import Image

    from burrow import images
    art = client.post("/api/gameart/set", json={"material": "Ruby", "color": "deep red", "style": "gem",
                                                "parts": ["ore", "gem", "block", "sword", "nope"], "colors": 8}).json()
    assert art["kind"] == "set" and len(art["jobs"]) == 4  # unknown parts are dropped
    assert len({images.manager.jobs[j]["params"]["seed"] for j in art["jobs"]}) == 1
    art = _wait(client, art["id"])
    assert art["state"] == "done", art
    assert set(art["files"]) == {"ore.png", "gem.png", "block.png", "sword.png"}
    colours = set()
    for f in art["files"]:
        im = Image.open(io.BytesIO(client.get(f"/api/gameart/{art['id']}/file/{f}").content)).convert("RGBA")
        assert im.size == (16, 16)
        colours |= {px[:3] for px in im.getdata() if px[3]}
    assert len(colours) <= 8  # one shared palette across the whole set
    pid, root = _mod("Rubies set", "rubies")
    r = client.post(f"/api/gameart/{art['id']}/set-to-project", json={"project_id": pid}).json()
    assert r["count"] == 4
    base = "src/main/resources/assets/rubies/textures/"
    assert set(r["paths"]) == {base + "block/ruby_ore.png", base + "item/ruby.png", base + "block/ruby_block.png",
                               base + "item/ruby_sword.png"}
    assert all((root / p).exists() for p in r["paths"])


def _png(im):
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def test_picture_to_texture_edit_undo_and_animate(client):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (300, 300), (240, 240, 240))
    ImageDraw.Draw(im).ellipse((60, 60, 240, 240), fill=(30, 160, 60))
    r = client.post("/api/gameart/from-picture?kind=block&size=16&colors=8&title=Moss", content=_png(im))
    art = r.json()
    assert r.status_code == 200 and art["state"] == "done" and art["files"] == ["try1.png"]
    url = f"/api/gameart/{art['id']}/file/try1.png"
    first = client.get(url).content
    assert Image.open(io.BytesIO(first)).size == (16, 16)
    assert client.post("/api/gameart/from-picture", content=b"not a picture").status_code == 400
    # a cut-out picture keeps its see-through edges as an item
    cut = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    ImageDraw.Draw(cut).rectangle((50, 50, 150, 150), fill=(200, 40, 40, 255))
    item = client.post("/api/gameart/from-picture?kind=item", content=_png(cut)).json()
    pic = Image.open(io.BytesIO(client.get(f"/api/gameart/{item['id']}/file/try1.png").content))
    assert pic.mode == "RGBA" and pic.getpixel((0, 0))[3] == 0

    red = Image.new("RGBA", (16, 16), (255, 0, 0, 255))
    data = "data:image/png;base64," + base64.b64encode(_png(red)).decode()
    assert client.post(f"/api/gameart/{art['id']}/edit/try1.png", json={"png": data}).status_code == 200
    assert Image.open(io.BytesIO(client.get(url).content)).convert("RGBA").getpixel((3, 3)) == (255, 0, 0, 255)
    assert client.post(f"/api/gameart/{art['id']}/edit/../x.png", json={"png": data}).status_code == 404
    assert client.post(f"/api/gameart/{art['id']}/undo-edit/try1.png").status_code == 200
    assert client.get(url).content == first
    assert client.post(f"/api/gameart/{art['id']}/undo-edit/try1.png").status_code == 404

    for effect in ("glow", "shine", "flow", "sparkle"):
        a = client.post(f"/api/gameart/{art['id']}/animate", json={"pick": "try1.png", "effect": effect, "frames": 4}).json()
        assert "animtry1.png" in a["files"] and "animtry1.json" in a["files"]
    strip = Image.open(io.BytesIO(client.get(f"/api/gameart/{art['id']}/file/animtry1.png").content))
    assert strip.size == (16, 64)
    pid, root = _mod("Moss mod", "moss")
    out = client.post(f"/api/gameart/{art['id']}/to-project", json={"project_id": pid, "pick": "animtry1.png", "name": "glow moss"}).json()
    meta = json.loads((root / (out["path"] + ".mcmeta")).read_text())
    assert out["path"].endswith("textures/block/glow_moss.png") and meta["animation"]["frametime"] == 2


def test_java_for_each_minecraft(tmp_path):
    from burrow import mctest
    assert mctest.java_needed("1.21.1") == 21 and mctest.java_needed("1.20.5") == 21
    assert mctest.java_needed("1.20.1") == 17 and mctest.java_needed("1.18.2") == 17
    assert mctest.java_needed("26.1") == 25 and mctest.java_needed("26.3") == 25 and mctest.java_needed("1.21.11") == 21
    (tmp_path / "gradle.properties").write_text("minecraft_version=1.21.4\n")
    assert mctest.mc_version(tmp_path) == "1.21.4"


@pytest.mark.skipif(sys.platform == "win32", reason="the fake gradlew is a shell script")
def test_minecraft_crash_starts_a_fix(client, monkeypatch, tmp_path):
    from burrow import coder, mctest
    pid, root = _mod("Crashy", "crashy")
    assert client.get(f"/api/code/projects/{pid}/mctest").json()["possible"] is False  # no gradlew
    monkeypatch.setenv("BURROW_MCTEST_ANY", "1")
    w = root / "gradlew"
    w.write_text("#!/bin/sh\necho '> Task :runClient'\necho 'Sound engine started'\n"
                 "echo '---- Minecraft Crash Report ----'\necho 'Description: Initializing game'\n"
                 "echo 'java.lang.NullPointerException: oops'\nexit 1\n")
    w.chmod(0o755)

    async def fake_java(want, run):
        return tmp_path
    monkeypatch.setattr(mctest, "get_java", fake_java)
    started = []
    monkeypatch.setattr(coder, "start", lambda t, text: started.append((t["id"], text)))
    monkeypatch.setattr(coder, "busy", lambda: False)
    r = client.post(f"/api/code/projects/{pid}/mctest").json()
    assert r["state"] == "starting"
    deadline = time.time() + 20
    while time.time() < deadline:
        r = client.get(f"/api/code/projects/{pid}/mctest").json()
        if r["state"] not in ("starting", "building", "running"):
            break
        time.sleep(0.1)
    assert r["state"] == "crashed", r
    assert "Sound engine started" in r["tail"] and r["fix_task"] == started[0][0]
    assert "NullPointerException" in started[0][1] and "runClient" in started[0][1]
    client.put("/api/code/mctest/settings", json={"autofix": False})
    try:
        assert client.get(f"/api/code/projects/{pid}/mctest").json()["autofix"] is False
    finally:
        client.put("/api/code/mctest/settings", json={"autofix": True})
