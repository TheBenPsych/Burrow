import io
import json
import re
import time

from fastapi.testclient import TestClient


def _png(path, color=(200, 80, 80)):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 96), color).save(path)


def test_lines_and_speakers():
    from burrow import novel
    lines = novel.split_lines('**Mara** looked up.\n\n"Run," Mara said. "Now!"\n\n<choices>\n- a\n</choices>\n---\n'
                              + "Word. " * 120)
    assert lines[0] == "Mara looked up." and lines[1].startswith('"Run," Mara said.')
    assert all(len(x) <= novel.LINE_MAX for x in lines) and not any("choices" in x for x in lines)
    names = ["Mara", "Tom"]
    assert novel.speaker('"Run," Mara said.', names) == "Mara"
    assert novel.speaker('Tom grinned. "Hello, Mara."', names) == "Tom"  # Mara is spoken to, inside the quotes
    assert novel.speaker("The wind howled.", names) == ""


def test_novel_export_with_choices_pictures_and_sprites(monkeypatch):
    from burrow import config, cutout, db, main, novel, pictures
    monkeypatch.setattr(cutout, "cut", lambda im, height=900: b"\x89PNGfake")
    with TestClient(main.app) as client:
        g = config.GALLERY_DIR
        _png(g / "nv_bg.png")
        _png(g / "nv_face.png", (90, 90, 200))
        bg = db.add_image("nv_bg.png", 64, 96, "castle", {})
        face = db.add_image("nv_face.png", 64, 96, "mara", {})
        ch = db.create_character({"name": "Mara", "description": "", "system_prompt": ""})
        db.update_character(ch["id"], {"portrait": face["id"]})
        c = client.post("/api/conversations", json={"character_id": ch["id"]}).json()
        cid = c["id"]
        db.add_message(cid, "user", "Escape the castle.")
        a1 = db.add_message(cid, "assistant", 'The gate creaks. <picture who="Mara">castle gate</picture>\n\n"Quick," Mara whispers.')
        db.add_message(cid, "user", "Hide in the mill.")
        a2 = db.add_message(cid, "assistant", "They hide in the old mill.")
        # a picture on the first reply
        p = pictures._add(cid, a1["id"], 0, "castle gate", "Mara")
        pictures._update(p["id"], state="done", image_ids=[bg["id"]])
        # the second step was tried another way before
        db.archive_tail(cid, a2["id"] if False else db.list_messages(cid)[2]["id"])
        db.add_message(cid, "user", "Run to the river.")
        db.add_message(cid, "assistant", "They run to the river.")

        data, extras = novel.story_data("conversations", cid)
        first = data["nodes"][data["start"]]
        assert {"bg": "i0"} in first["lines"]
        quick = next(ln for ln in first["lines"] if ln.get("text", "").startswith('"Quick,"'))
        assert quick["who"] == "Mara"
        labels = [ch["label"] for ch in first["choices"]]
        assert labels == ["Run to the river.", "Hide in the mill."]
        assert "Mara" in data["cast"]

        job = client.post(f"/api/novel/conversations/{cid}", json={"voices": False}).json()
        for _ in range(100):
            job = client.get(f"/api/novel/jobs/{job['id']}").json()
            if job["state"] != "running":
                break
            time.sleep(0.05)
        assert job["state"] == "done", job
        r = client.get(f"/api/novel/jobs/{job['id']}/file")
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
        page = r.text
        assert "<title>" in page and "{{DATA}}" not in page
        blob = re.search(r"const DATA = (.*?);\r?\n\(function", page, re.S).group(1)
        d = json.loads(blob)
        assert d["images"]["i0"].startswith("data:image/jpeg;base64,")
        sprite = d["cast"]["Mara"]["sprite"]
        assert d["images"][sprite].startswith("data:image/png;base64,") and d["cast"]["Mara"]["framed"] is False


def test_empty_story_refused():
    from burrow import main
    with TestClient(main.app) as client:
        c = client.post("/api/conversations", json={}).json()
        assert client.post(f"/api/novel/conversations/{c['id']}", json={}).status_code == 409
