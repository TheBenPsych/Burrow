"""Comic page maker (v0.36.0): a story's pictures as comic pages with captions, as a PDF."""
import io
import time

from fastapi.testclient import TestClient


def _picture(w, h, colour="red"):
    from PIL import Image
    from burrow import config, db
    name = f"comic-{time.time_ns()}.png"
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (w // 8, h // 8), colour).save(config.GALLERY_DIR / name)
    return db.add_image(name, w, h, "test", {})


def test_captions_and_layout():
    from burrow import comic
    assert comic._sentences("**Rain** fell. The door opened slowly and *she* stepped in. Later...", want=40) == \
        "Rain fell. The door opened slowly and she stepped in."
    tall = {"width": 832, "height": 1216}
    wide = {"width": 1216, "height": 832}
    rows = comic._rows([tall, tall, wide, tall], 1000)
    assert [len(r) for r in rows] == [2, 2]
    pages = comic.layout([dict(tall, caption="") for _ in range(9)], "a4", 0, "Title")
    pw, ph = comic.PAGES["a4"]
    for n, page in enumerate(pages):
        for it in page:
            assert it["x"] >= comic.MARGIN - 1 and it["x"] + it["w"] <= pw - comic.MARGIN + 1
            assert it["y"] + it["h"] <= ph - comic.MARGIN + 2
        if n == 0:
            assert min(it["y"] for it in page) >= comic.MARGIN + comic.TITLE_H - 1
    assert sum(len(p) for p in pages) == 9 and len(pages) >= 2
    assert all(len(p) <= 2 for p in comic.layout([dict(tall) for _ in range(5)], "a4", 2))


def test_panels_from_a_story_chat_and_pdf():
    from burrow import db, main, pictures
    with TestClient(main.app) as client:
        c = client.post("/api/conversations", json={"title": "Night Road"}).json()
        a, b = _picture(832, 1216), _picture(1216, 832, "blue")
        m = db.add_message(c["id"], "assistant",
                           'The car stopped. <picture>1girl, car</picture>\n\nShe got out and looked at the dark '
                           'road ahead. Nothing moved.\n\n<picture>road, night</picture>\n\nThen a light.')
        for idx, im in enumerate((a, b)):
            pic = pictures._add(c["id"], m["id"], idx, "x", "")
            pictures._update(pic["id"], state="done", image_ids=[im["id"]])
        got = client.get(f"/api/comic/conversations/{c['id']}").json()
        assert got["title"] == "Night Road"
        assert [p["image_id"] for p in got["panels"]] == [a["id"], b["id"]]
        assert got["panels"][0]["caption"].startswith("She got out and looked")
        assert got["panels"][1]["caption"] == "Then a light."

        body = {"title": "Night Road", "panels": [{"image_id": p["image_id"], "caption": p["caption"]}
                                                    for p in got["panels"]]}
        r = client.post("/api/comic/render", json={**body, "format": "png"})
        assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.headers["x-pages"] == "1"
        r = client.post("/api/comic/render", json={**body, "page": "phone", "dark": True})
        assert r.status_code == 200 and r.content[:5] == b"%PDF-"
        assert 'filename="Night Road.pdf"' in r.headers["content-disposition"]
        from PIL import Image
        assert Image.open(io.BytesIO(client.post("/api/comic/render", json={**body, "format": "png"}).content)).size[0] > 100
        assert client.post("/api/comic/render", json={"panels": [{"image_id": "gone"}]}).status_code == 400
        assert client.get("/api/comic/conversations/nope").status_code == 404
