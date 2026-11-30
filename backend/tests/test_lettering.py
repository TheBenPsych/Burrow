"""Speech bubble lettering: empty bubbles asked for on comic pages, bubbles found, words fitted and saved."""
import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def _comic(name: str) -> dict:
    """A grey page with one round bubble (with scribbles in it) at (250, 220)."""
    from burrow import config, db
    img = np.full((800, 600, 3), 120, np.uint8)
    cv2.ellipse(img, (250, 220), (170, 110), 0, 0, 360, (255, 255, 255), -1)
    cv2.ellipse(img, (250, 220), (170, 110), 0, 0, 360, (0, 0, 0), 4)
    cv2.putText(img, "zxqw blrg", (150, 230), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (0, 0, 0), 3)
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(config.GALLERY_DIR / name), img)
    return db.add_image(name, 600, 800, "manga page", {"seed": 3, "user_prompt": "manga page"})


def test_blank_bubbles_only_for_comic_pages():
    from burrow import db, lettering
    db.set_setting("blank_bubbles", True)
    assert lettering.blank_bubbles({"prompt": "1girl, cafe"}, "1girl, cafe", "") == ("1girl, cafe", "")
    pr, neg = lettering.blank_bubbles({"prompt": "manga, 1girl"}, "manga, 1girl", "lowres")
    assert pr == "manga, 1girl, blank speech bubble" and neg == "lowres, text, english text"
    # asked for in one person's own words counts too
    assert lettering.wants_bubbles({"prompt": "cafe", "regions": [{"extra": "speech bubble"}]})
    # already there: not added twice; text asked for: text stays allowed
    pr, neg = lettering.blank_bubbles({"prompt": "x"}, "comic, empty speech bubble, english text", "")
    assert pr.count("speech bubble") == 1 and neg == ""
    db.set_setting("blank_bubbles", False)
    assert lettering.blank_bubbles({"prompt": "manga"}, "manga", "") == ("manga", "")
    db.set_setting("blank_bubbles", True)


def test_find_and_fit(tmp_path):
    from burrow import config, lettering
    im = _comic("letter-find.png")
    path = config.GALLERY_DIR / im["file"]
    found = lettering.find_bubbles(path)
    assert len(found) == 1 and abs(found[0]["cy"] - 220) < 25 and found[0]["w"] > 300
    img = cv2.imread(str(path))
    mask, drawn = lettering.bubble_at(img, 250, 220)
    assert not drawn
    f = lettering.fit(mask, "I can't believe you actually came back for me!")
    assert f and len(f["lines"]) >= 2 and f["size"] >= 14
    # every line sits inside the bubble
    for _, mid, top in f["lines"]:
        assert mask[top + f["line_h"] // 2, mid]
    m2, drawn = lettering.bubble_at(img, 160, 222)  # clicked right on a scribble: still that bubble
    assert not drawn and abs(int(m2.sum()) - int(mask.sum())) < 0.05 * mask.sum()
    _, drawn = lettering.bubble_at(img, 300, 650)  # nothing there: Burrow draws one
    assert drawn


def test_render_wipes_scribbles_and_writes():
    from burrow import config, lettering
    im = _comic("letter-render.png")
    path = config.GALLERY_DIR / im["file"]
    before = cv2.imread(str(path))
    empty = np.array(lettering.render(path, [{"x": 250, "y": 220, "text": " "}]))  # no words: nothing changes
    assert (empty[..., ::-1] == before).all()
    out = cv2.cvtColor(np.array(lettering.render(path, [{"x": 250, "y": 220, "text": "Hi"}])), cv2.COLOR_RGB2BGR)
    # the scribble's spot on the left of the bubble is wiped white; the middle has dark letters
    assert out[222, 160].min() > 200 and before[222, 160].min() < 100
    assert out[200:240, 220:280].min() < 60


def test_save_keeps_original_and_redoes_copy(client):
    from burrow import config, db
    im = _comic("letter-save.png")
    orig_bytes = (config.GALLERY_DIR / im["file"]).read_bytes()
    r = client.get(f"/api/images/{im['id']}/bubbles").json()
    assert r["base_id"] == im["id"] and len(r["bubbles"]) == 1 and not r["lettered"]
    prev = client.post(f"/api/images/{im['id']}/letter/preview", json={"letters": [{"x": 250, "y": 220, "text": "Hey"}]})
    assert prev.status_code == 200 and prev.headers["content-type"] == "image/jpeg"
    assert client.post(f"/api/images/{im['id']}/letter", json={"letters": []}).status_code == 400
    copy = client.post(f"/api/images/{im['id']}/letter", json={"letters": [{"x": 250, "y": 220, "text": "Hey"}]}).json()
    assert copy["id"] != im["id"] and copy["params"]["lettered_from"] == im["id"]
    assert copy["params"]["letters"][0]["text"] == "Hey"
    assert (config.GALLERY_DIR / im["file"]).read_bytes() == orig_bytes  # the original is untouched
    # opening the copy gives the original's bubbles and the words so far; saving again replaces the copy
    r = client.get(f"/api/images/{copy['id']}/bubbles").json()
    assert r["base_id"] == im["id"] and r["lettered"] and r["letters"][0]["text"] == "Hey"
    old_file = copy["file"]
    again = client.post(f"/api/images/{copy['id']}/letter",
                        json={"letters": [{"x": 250, "y": 220, "text": "Hello there", "font": "shout", "caps": True}]}).json()
    assert again["id"] != copy["id"] and again["params"]["lettered_from"] == im["id"]
    assert not (config.GALLERY_DIR / old_file).exists() and db.get_image(copy["id"]) is None
    assert again["params"]["letters"][0]["font"] == "shout"


def test_settings_switch(client):
    assert client.get("/api/settings").json()["blank_bubbles"] is True
    client.put("/api/settings", json={"blank_bubbles": False})
    assert client.get("/api/settings").json()["blank_bubbles"] is False
    client.put("/api/settings", json={"blank_bubbles": True})


def test_chat_picture_shows_the_lettered_one(client):
    from burrow import pictures
    im = _comic("letter-chat.png")
    conv = client.post("/api/conversations", json={}).json()
    pic = pictures._add(conv["id"], "m-letter", 0, "manga page", "")
    pictures._update(pic["id"], image_ids=[im["id"]], state="done")
    copy = client.post(f"/api/images/{im['id']}/letter",
                       json={"letters": [{"x": 250, "y": 220, "text": "Yo"}], "chat_picture": pic["id"]}).json()
    assert pictures.get(pic["id"])["image_ids"] == [copy["id"], im["id"]]  # the original stays as a choice
    again = client.post(f"/api/images/{copy['id']}/letter", json={"letters": [{"x": 250, "y": 220, "text": "Yo!"}]}).json()
    assert pictures.get(pic["id"])["image_ids"] == [again["id"], im["id"]]
