"""Start a character from a picture: the WD tagger (faked here), picking look tags, and the API around it."""
import base64

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

NAMES = ["1girl", "solo", "long_hair", "very_long_hair", "black_hair", "yellow_eyes", "smile", "white_background",
         "white_dress", "dress", "horns", "nipples", "looking_at_viewer", "^_^", "albedo_(overlord)", "general"]
CATS = [0] * 14 + [4, 9]


class FakeInput:
    name = "input"
    shape = ["batch", 448, 448, 3]


class FakeSession:
    seen = None

    def get_inputs(self):
        return [FakeInput()]

    def run(self, _out, feed):
        FakeSession.seen = feed["input"]
        p = np.array([[0.99, 0.98, 0.9, 0.8, 0.95, 0.9, 0.7, 0.9, 0.85, 0.86, 0.9, 0.6, 0.9, 0.1, 0.97, 0.9]],
                     dtype=np.float32)
        return [p]


@pytest.fixture()
def fake_tagger(monkeypatch):
    from burrow import tagger
    tagger.TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    tagger.MODEL_FILE.write_bytes(b"x" * 1_000_001)
    tagger.TAGS_FILE.write_text("tag_id,name,category,count\n" +
                                "".join(f"{i},{n},{c},10\n" for i, (n, c) in enumerate(zip(NAMES, CATS))))
    tagger._names = None
    monkeypatch.setattr(tagger, "_session", FakeSession())
    yield tagger
    tagger.MODEL_FILE.unlink(missing_ok=True)
    tagger.TAGS_FILE.unlink(missing_ok=True)
    tagger._names = None
    tagger._session = None


def png(w=300, h=200, alpha=False):
    img = np.zeros((h, w, 4 if alpha else 3), dtype=np.uint8)
    img[:, :, 0] = 200
    ok, buf = cv2.imencode(".png", img)
    return buf.tobytes()


def test_prepare_pads_to_a_white_square():
    from burrow import tagger
    x = tagger.prepare(png(300, 150), 448)
    assert x.shape == (1, 448, 448, 3) and x.dtype == np.float32
    assert x[0, 5, 224].tolist() == [255, 255, 255]     # padding above the wide picture is white
    assert x[0, 224, 224, 0] == 200                       # the picture itself, still BGR
    clear = tagger.prepare(png(64, 64, alpha=True), 448)  # fully see-through becomes white
    assert clear[0, 100, 100].tolist() == [255, 255, 255]
    with pytest.raises(ValueError):
        tagger.prepare(b"not a picture", 448)


def test_look_keeps_who_they_are_and_drops_one_picture_things():
    from burrow import tagger
    g = [(t, 0.9) for t in ("1girl", "solo", "long hair", "very long hair", "smile", "white dress", "dress",
                            "yellow eyes", "black hair", "simple background", "holding sword", "nipples",
                            "light brown hair", "armor", "sweater", "cropped jacket", "sweatdrop", "upper body", "large breasts", "breasts", ":d")]
    r = tagger.build_look(g, [("albedo (overlord)", 0.95)])
    look = [t.strip() for t in r["look"].split(",")]
    assert look[:3] == ["adult", "albedo (overlord)", "woman"]
    assert r["name"] == "Albedo" and r["known_tag"] == "albedo (overlord)"
    for t in ("very long hair", "black hair", "light brown hair", "yellow eyes", "white dress", "armor", "large breasts",
              "sweater", "cropped jacket"):
        assert t in look
    for t in ("long hair", "dress", "breasts", "smile", "simple background", "holding sword", "nipples", "upper body",
              ":d", "solo", "1girl", "sweatdrop"):
        assert t not in look
    assert {"smile", "nipples", "holding sword"} <= set(r["dropped"]) and "solo" not in r["dropped"]
    assert look.index("black hair") < look.index("yellow eyes") < look.index("large breasts") < look.index("white dress")
    assert tagger.build_look([("1boy", 0.9), ("short hair", 0.9)], [])["look"] == "adult, man, short hair"


def test_describe_picture_api(fake_tagger):
    from burrow import config, db, main
    with TestClient(main.app) as c:
        data = "data:image/png;base64," + base64.b64encode(png()).decode()
        r = c.post("/api/characters/describe-picture", json={"data": data})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["look"].startswith("adult, albedo (overlord), woman")
        assert "very long hair" in out["look"] and "smile" not in out["look"] and "nipples" in out["dropped"]
        assert "^_^" not in out["look"]  # under the threshold
        assert FakeSession.seen.shape == (1, 448, 448, 3)
        img = db.get_image(out["image_id"])
        assert img and img["params"]["uploaded"] and (config.GALLERY_DIR / img["file"]).exists()
        # read it again from the gallery: nothing new is saved
        again = c.post("/api/characters/describe-picture", json={"image_id": out["image_id"]}).json()
        assert again["image_id"] == out["image_id"] and again["look"] == out["look"]
        assert c.post("/api/characters/describe-picture", json={"data": base64.b64encode(b"nope").decode()}).status_code == 400
        assert c.post("/api/characters/describe-picture", json={}).status_code == 400
        # the picture becomes the portrait of the new character
        ch = c.post("/api/characters", json={"name": "Albedo", "look": out["look"]}).json()
        assert c.put(f"/api/characters/{ch['id']}/portrait", json={"image_id": out["image_id"]}).json()["portrait"] == out["image_id"]


def test_not_downloaded_yet_starts_the_download(monkeypatch):
    from burrow import main, tagger
    started = []
    monkeypatch.setattr(tagger, "fetch_in_background", lambda: started.append(1))
    with TestClient(main.app) as c:
        assert c.get("/api/tagger").json()["ready"] is False
        r = c.post("/api/characters/describe-picture", json={"data": base64.b64encode(png()).decode()})
        assert r.status_code == 409 and "downloading" in r.json()["detail"]
        assert started


def test_low_ram_refuses_instead_of_loading(fake_tagger, monkeypatch):
    from burrow import main
    monkeypatch.setattr(fake_tagger, "_session", None)
    monkeypatch.setattr(fake_tagger.warm, "ram_ok", lambda extra=0: False)
    with TestClient(main.app) as c:
        r = c.post("/api/characters/describe-picture", json={"data": base64.b64encode(png()).decode()})
        assert r.status_code == 503 and "memory" in r.json()["detail"]
