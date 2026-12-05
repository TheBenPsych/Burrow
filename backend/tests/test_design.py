import base64
import io
import zipfile

import numpy as np
import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def _gallery_pic(w=400, h=400):
    from PIL import Image, ImageDraw

    from burrow import config, db
    im = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.ellipse((60, 60, 340, 340), fill=(230, 80, 40))
    d.ellipse((150, 150, 250, 250), fill=(255, 255, 255))  # a hole
    d.rectangle((180, 20, 220, 60), fill=(40, 60, 200))
    name = f"design-test-{w}x{h}.png"
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    im.save(config.GALLERY_DIR / name)
    return db.add_image(name, w, h, "test", {})["id"]


@pytest.fixture()
def no_cutout(monkeypatch):
    from burrow import cutout
    monkeypatch.setattr(cutout, "fetch", lambda: False)


def test_vector_and_logo_pack(client, no_cutout):
    iid = _gallery_pic()
    r = client.post(f"/api/design/{iid}/vector", json={"colors": 4, "detail": 0.7})
    assert r.status_code == 200 and r.text.startswith("<svg")
    assert "#e6" in r.text or "#e7" in r.text or "#e5" in r.text  # the orange
    assert 'fill-rule="evenodd"' in r.text and "#ffffff" not in r.text  # white dropped
    r = client.post(f"/api/design/{iid}/logo-pack", json={})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert "logo.svg" in names and "favicon.ico" in names and "png/logo-512.png" in names


def test_font_from_drawings_and_sheet(client):
    import cv2
    from fontTools.ttLib import TTFont

    def drawn(ch):
        im = np.full((200, 200), 255, np.uint8)
        cv2.putText(im, ch, (40, 144), cv2.FONT_HERSHEY_SIMPLEX, 4, 0, 14)
        ok, buf = cv2.imencode(".png", im)
        return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode()
    r = client.post("/api/design/font/drawn", json={"name": "Test Hand", "glyphs": {c: drawn(c) for c in "ABOab0"}})
    assert r.status_code == 200, r.text
    f = r.json()
    assert f["glyphs"] == 6
    data = client.get(f"/api/design/fonts/{f['id']}.ttf").content
    font = TTFont(io.BytesIO(data))
    assert ord("A") in font.getBestCmap() and ord("O") in font.getBestCmap()
    assert font["glyf"]["uni004F"].numberOfContours == 2  # O has a hole
    assert client.get(f"/api/design/fonts/{f['id']}/preview").content[:4] == b"\x89PNG"
    assert any(x["id"] == f["id"] for x in client.get("/api/design/fonts").json())
    # the printable sheet, "photographed" (rendered), then read back
    pdf = client.get("/api/design/font/template.pdf").content
    assert pdf[:4] == b"%PDF"
    from burrow import design
    W, H = int(210 * 4), int(297 * 4)
    sheet = np.full((H, W), 255, np.uint8)
    for cx, cy in design._marker_centres():
        m = design.SHEET["marker"] * 4
        cv2.rectangle(sheet, (int(cx * 4 - m / 2), int(cy * 4 - m / 2)), (int(cx * 4 + m / 2), int(cy * 4 + m / 2)), 0, -1)
    s = design.SHEET
    for i, ch in enumerate("ABC"):
        x, y = (s["left"] + i * s["cell"]) * 4, (s["top"]) * 4
        cv2.putText(sheet, ch, (int(x + 22), int(y + s["cell"] * 4 * 0.72)), cv2.FONT_HERSHEY_SIMPLEX, 1.6, 0, 5)
    ok, buf = cv2.imencode(".png", sheet)
    r = client.post("/api/design/font/sheet", json={"name": "Sheet", "data": "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode()})
    assert r.status_code == 200, r.text
    assert r.json()["found"] == "ABC"
    assert client.delete(f"/api/design/fonts/{f['id']}").json()["ok"]


def test_intro_stream_kit_and_pack(client, no_cutout):
    import time
    iid = _gallery_pic()
    from burrow import design
    frames = list(design.intro_frames(design.IntroIn(title="Hi", subtitle="sub", style="glitch", seconds=2, shape="square")))
    assert len(frames) == 60 and frames[0].size == (1080, 1080)
    j = client.post("/api/design/intro", json={"title": "Burrow", "image_id": iid, "seconds": 2, "shape": "square"}).json()
    for _ in range(300):
        s = client.get(f"/api/av/jobs/{j['id']}").json()
        if s["state"] != "running":
            break
        time.sleep(0.1)
    assert s["state"] == "done", s
    r = client.post("/api/design/stream-kit", json={"name": "Tester", "image_id": iid, "socials": "@me"})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert {"screens/starting-soon.png", "overlay.png", "webcam-frame.png", "alert-box.png", "panels/about-me.png"} <= set(z.namelist())
    r = client.post("/api/design/pack", json={"image_ids": [iid], "kind": "both", "cut": False})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert {"twitch/01-112.png", "discord/01.png", "stickers/01.png", "stickers-webp/01.webp"} <= set(z.namelist())
    from PIL import Image
    st = Image.open(io.BytesIO(z.read("stickers/01.png")))
    assert st.size == (512, 512)
