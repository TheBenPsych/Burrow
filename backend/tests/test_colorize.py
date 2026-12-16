"""v0.90.0 Manga Colorizer."""
import io
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from test_images import classes, last_prompt
from test_music import install_kit


def page_png(w=300, h=440, text=True) -> bytes:
    """A black-and-white 'manga page': white paper, a panel border, a speech bubble with lettering, some lines."""
    from PIL import Image, ImageDraw
    im = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(im)
    d.rectangle((8, 8, w - 9, h - 9), outline=0, width=3)
    d.ellipse((40, 30, 200, 120), fill=255, outline=0, width=3)  # bubble
    if text:
        d.rectangle((80, 65, 160, 72), fill=0)  # 'lettering'
    d.line((30, 300, 270, 200), fill=0, width=2)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c
        c.post("/api/images/stop-engine")


def wait(client, jid, t=30):
    end = time.time() + t
    while time.time() < end:
        j = next(j for j in client.get("/api/colorizer/jobs").json() if j["id"] == jid)
        if j["state"] in ("done", "error", "cancelled"):
            return j
        time.sleep(0.1)
    raise AssertionError("job didn't finish")


def test_work_size_keeps_shape():
    from burrow import colorize
    w, h = colorize.work_size(1400, 2000, 0.5)
    assert w % 16 == 0 and h % 16 == 0
    assert abs(w / h - 0.7) < 0.03 and 400_000 < w * h < 600_000
    assert colorize.work_size(300, 440, 1.0)[0] >= 256


def test_colour_words():
    from burrow import colorize
    assert colorize.colour_words("adult, woman, long black hair, yellow eyes, smile, red dress") == \
        "long black hair, yellow eyes, red dress"


def test_merge_keeps_lines_and_text():
    """Lines and lettering stay exactly as dark as drawn; paper takes the model's colour; bubbles stay white."""
    import numpy as np
    from PIL import Image
    from burrow import colorize
    page = Image.open(io.BytesIO(page_png())).convert("RGB")
    model = Image.new("RGB", (150, 220), (200, 60, 60))  # a model result: everything reddish
    out = np.asarray(colorize.merge(page, model, bubbles=True))
    orig = np.asarray(page)
    lines = orig[..., 0] < 50
    assert out[lines].max() <= 60  # every line pixel still dark
    assert out[66:72, 82:158].max() < 60  # the lettering too
    assert tuple(out[350, 150]) != (255, 255, 255) and out[350, 150][0] > out[350, 150][2]  # paper got the red
    assert out[50, 120].min() > 240  # inside the bubble: still white
    plain = np.asarray(colorize.merge(page, model, bubbles=False))
    assert plain[50, 120][2] < 230  # without bubble keeping, the bubble takes the colour


def test_workflow_shape():
    from burrow import colorize
    s = {"files": {"model": "m.gguf", "te": "t.safetensors", "vae": "v.safetensors", "lora": "l.safetensors"},
         "page": "p.png", "ref": "r.png", "prompt": "mngclranm", "w": 512, "h": 768, "steps": 20, "seed": 1,
         "prefix": "x"}
    g = colorize.workflow(s)
    cls = classes(g)
    assert cls.count("ReferenceLatent") == 4  # page and reference, on both sides
    assert "UnetLoaderGGUF" in cls and "LoraLoaderModelOnly" in cls and "Flux2Scheduler" in cls
    assert next(n for n in g.values() if n["class_type"] == "CLIPLoader")["inputs"]["type"] == "flux2"
    assert classes(colorize.workflow({**s, "ref": ""})).count("ReferenceLatent") == 2


def test_pick_size(monkeypatch):
    from burrow import colorize, gpu
    monkeypatch.setattr(gpu, "status", lambda: {"available": True, "total_mb": 24576})
    assert colorize.pick_size() == "big"
    monkeypatch.setattr(gpu, "status", lambda: {"available": True, "total_mb": 8192})
    assert colorize.pick_size() == "small"


def test_chapter_end_to_end(client):
    from PIL import Image
    from burrow import colorize, config
    st = client.get("/api/colorizer/status").json()
    assert set(st["kits"]) == {"big", "small"} and st["kits"]["big"]["ready"] is False
    book = client.post("/api/colorizer/books", json={"title": "Test chapter"}).json()
    bid = book["id"]
    # not installed yet: a clear message
    client.post(f"/api/colorizer/books/{bid}/pages?name=p1.png", content=page_png())
    r = client.post(f"/api/colorizer/books/{bid}/color", json={"which": "first"})
    assert r.status_code == 409 and "Get it" in r.json()["detail"]
    install_kit(colorize.KIT_BIG)
    install_kit(colorize.KIT_SMALL)
    # a chapter as a .cbz, pages in natural order (page 2 before page 10)
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w") as z:
        z.writestr("ch1/page10.png", page_png(text=False))
        z.writestr("ch1/page2.png", page_png())
        z.writestr("__MACOSX/._page2.png", b"junk")
        z.writestr("notes.txt", b"hi")
    r = client.post(f"/api/colorizer/books/{bid}/pages?name=ch1.cbz", content=zb.getvalue()).json()
    assert r["added"] == 2
    names = [p["name"] for p in r["book"]["pages"]]
    assert names == ["p1.png", "page2.png", "page10.png"]
    assert client.post(f"/api/colorizer/books/{bid}/pages?name=x.png", content=b"not a picture").status_code == 400
    # a colour reference
    ref = io.BytesIO()
    Image.new("RGB", (100, 200), (30, 90, 200)).save(ref, "PNG")
    b = client.post(f"/api/colorizer/books/{bid}/refs", content=ref.getvalue()).json()
    assert len(b["refs"]) == 1
    # page 1 first
    job = client.post(f"/api/colorizer/books/{bid}/color", json={"which": "first"}).json()
    assert wait(client, job["id"])["state"] == "done", job
    p = last_prompt()
    assert classes(p).count("ReferenceLatent") == 4
    assert any("mngclranm" in n["inputs"].get("text", "") for n in p.values())
    b = client.get(f"/api/colorizer/books/{bid}").json()
    assert b["done"] == 1 and b["pages"][0]["state"] == "done"
    after = client.get(f"/api/colorizer/books/{bid}/pages/{b['pages'][0]['n']}?which=after")
    assert after.status_code == 200
    assert Image.open(io.BytesIO(after.content)).size == (300, 440)  # full size, never cropped
    # the rest
    job = client.post(f"/api/colorizer/books/{bid}/color", json={"which": "rest"}).json()
    assert job["params"]["pages"] == [b["pages"][1]["n"], b["pages"][2]["n"]]
    assert wait(client, job["id"])["state"] == "done"
    b = client.get(f"/api/colorizer/books/{bid}").json()
    assert b["done"] == 3
    assert client.post(f"/api/colorizer/books/{bid}/color", json={"which": "rest"}).status_code == 400
    # downloads
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/colorizer/books/{bid}/download?fmt=cbz").content))
    assert z.namelist() == ["001.png", "002.png", "003.png"]
    pdf = client.get(f"/api/colorizer/books/{bid}/download?fmt=pdf")
    assert pdf.content[:4] == b"%PDF"
    # a page left "working" by a closed Burrow counts as not done
    book = colorize.load(bid)
    book["pages"][2]["state"] = "working"
    colorize.save(book)
    assert client.get(f"/api/colorizer/books/{bid}").json()["pages"][2]["state"] == "todo"
    assert client.delete(f"/api/colorizer/books/{bid}").json()["ok"]
    assert not (config.DATA_DIR / "colorizer" / bid).exists()


def test_bad_book_id(client):
    assert client.get("/api/colorizer/books/../../etc").status_code == 404
    assert client.get("/api/colorizer/books/zzzzzzzzzzzz").status_code == 404
