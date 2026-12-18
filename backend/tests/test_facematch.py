"""v0.93.0 batch 18 ideas 1-3: face match score, LoRA strength per character and model, look bank."""
import time

import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def test_scores_map_each_matcher_to_one_scale():
    from burrow import facematch
    thr = facematch.CCIP_THRESHOLD
    assert facematch.anime_score(0.0, thr) == 100
    assert facematch.anime_score(thr, thr) == 70  # the model's own "same character" line
    assert facematch.anime_score(3 * thr, thr) == 0
    assert facematch.anime_score(thr / 2, thr) > facematch.PASS > facematch.anime_score(thr * 1.2, thr)
    assert facematch.real_score(1.0) == 100
    assert facematch.real_score(facematch.SFACE_THRESHOLD) == 70
    assert facematch.real_score(-0.2) == 0
    assert facematch.real_score(0.6) > facematch.real_score(0.4)


def test_head_crop_grows_around_the_face_and_stays_inside():
    import numpy as np

    from burrow import facematch
    img = np.zeros((400, 300, 3), dtype=np.uint8)
    crop = facematch.head_crop(img, (100, 100, 50, 60, 0.9))
    assert crop.shape[0] > 60 and crop.shape[1] > 50
    edge = facematch.head_crop(img, (270, 380, 30, 20, 0.9))
    assert edge.size and edge.shape[0] <= 400 and edge.shape[1] <= 300


def test_ccip_input_is_channels_first_and_normalised():
    import numpy as np

    from burrow import facematch
    x = facematch.ccip_input(np.full((50, 70, 3), 255, dtype=np.uint8), 64)
    assert x.shape == (3, 64, 64) and x.dtype == np.float32
    assert abs(float(x[0, 0, 0]) - (1 - facematch.MEAN[0]) / facematch.STD[0]) < 1e-4


def test_no_matcher_means_not_scored(tmp_path, monkeypatch):
    from burrow import db, facematch
    monkeypatch.setattr(facematch, "have", lambda kind: False)
    c = db.create_character({"name": "Nobody Yet", "description": ""})
    pic = tmp_path / "x.png"
    pic.write_bytes(b"not a picture")
    assert facematch.score(pic, c, "anime") is None


def test_strength_pick_prefers_face_then_the_lighter_touch():
    from burrow import looktune
    assert looktune.pick([]) is None
    # 0.9 has the best face; 1.05 is about as good but stiffer
    assert looktune.pick([(0.6, 70, 1.0), (0.75, 82, 1.0), (0.9, 90, 1.0), (1.05, 91, 1.0)]) == 0.9
    # the strongest matches the face but stops following the request (stiff)
    assert looktune.pick([(0.75, 84, 1.0), (1.05, 92, 0.3)]) == 0.75


def test_tuned_strength_is_used_unless_set_by_hand(monkeypatch):
    from burrow import db, lineage, training
    db.upsert_model({"id": "tl__look", "kind": "lora", "repo": "local", "name": "Look", "files": ["look.safetensors"],
                     "size_bytes": 1, "meta": {"family": "sdxl"}})
    monkeypatch.setattr(lineage, "fit", lambda lo, m: "exact")
    c = db.create_character({"name": "Tuned Tia", "description": ""})
    t = {"lora_id": "tl__look", "trigger": "tia", "strength": 0.8, "by_model": {"tl__look|m1": 0.95}}
    db.update_character(c["id"], {"trained": t})
    c = db.get_character(c["id"])
    assert training.trained_lora(c, "m1")["strength"] == 0.95
    assert training.trained_lora(c, "m2")["strength"] == 0.8
    db.update_character(c["id"], {"trained": {**t, "manual": True}})
    assert training.trained_lora(db.get_character(c["id"]), "m1")["strength"] == 0.8


def test_setting_strength_by_hand_then_back_to_auto(client):
    from burrow import db
    db.upsert_model({"id": "tl__look2", "kind": "lora", "repo": "local", "name": "Look 2",
                     "files": ["look2.safetensors"], "size_bytes": 1, "meta": {"family": "sdxl"}})
    c = db.create_character({"name": "Hand Set", "description": ""})
    db.update_character(c["id"], {"trained": {"lora_id": "tl__look2", "trigger": "hs", "strength": 0.8,
                                              "by_model": {"tl__look2|m1": 0.7}}})
    r = client.put(f"/api/characters/{c['id']}/trained", json={"strength": 1.0}).json()
    assert r["trained"]["manual"] is True and r["trained"]["strength"] == 1.0
    r = client.put(f"/api/characters/{c['id']}/trained", json={"auto": True}).json()
    assert r["trained"]["manual"] is False and r["tuned"] == []
    assert "bank" in r


def test_tuning_starts_once_for_a_new_model(monkeypatch):
    from burrow import db, facematch, lineage, looktune
    db.upsert_model({"id": "tl__look3", "kind": "lora", "repo": "local", "name": "Look 3",
                     "files": ["look3.safetensors"], "size_bytes": 1, "meta": {"family": "sdxl"}})
    monkeypatch.setattr(lineage, "fit", lambda lo, m: "exact")
    monkeypatch.setattr(facematch, "have", lambda kind: True)
    monkeypatch.setattr(facematch, "kind_for", lambda c, *a: "anime")
    monkeypatch.setattr(facematch, "references", lambda c, kind: [object()])
    c = db.create_character({"name": "New Model Nia", "description": ""})
    db.update_character(c["id"], {"trained": {"lora_id": "tl__look3", "trigger": "nia", "strength": 0.8}})
    job = {"id": "j1", "state": "done", "params": {"character_ids": [c["id"]], "model_id": "mx",
                                                    "loras": [{"id": "tl__look3", "strength": 0.8}]}}
    w = looktune.wanted(job)
    assert w and w[2] == "mx"
    db.set_setting(looktune.KEY, {looktune.key("tl__look3", "mx"): time.time()})  # tried just now
    assert looktune.wanted(job) is None
    db.set_setting(looktune.KEY, {})
    assert looktune.wanted({**job, "params": {**job["params"], "scratch": True}}) is None
    assert looktune.wanted({**job, "params": {**job["params"], "loras": []}}) is None


def test_look_bank_keeps_good_varied_pictures_and_offers_once(monkeypatch):
    from burrow import db, inbox, lookbank
    monkeypatch.setattr(lookbank, "FULL", 4)
    monkeypatch.setattr(lookbank, "FIRST", 4)  # v1.1.2 a first look is offered at FIRST (15)
    c = db.create_character({"name": "Bank Bea", "description": ""})

    def pic(prompt: str, **extra):
        return db.add_image(f"bank-{time.time_ns()}.png", 64, 64, prompt, {"user_prompt": prompt, **extra})
    assert not lookbank.add(c["id"], pic("a"), 60)  # not a good match
    assert not lookbank.add(c["id"], pic("a", superseded=True), 95)  # a first drawing that got replaced
    for _ in range(lookbank.PER_PROMPT):
        assert lookbank.add(c["id"], pic("same pose"), 90)
    assert not lookbank.add(c["id"], pic("same pose"), 99)  # enough of that one already
    before = inbox.open_count()
    assert lookbank.add(c["id"], pic("on a beach"), 88)
    assert lookbank.count(c["id"]) == 4
    assert inbox.open_count() == before + 1  # the bank is full: one offer
    assert lookbank.add(c["id"], pic("in the rain"), 92)
    assert inbox.open_count() == before + 1  # not again this month
    gone = lookbank.best(c["id"], 1)[0]
    db.delete_image(gone)
    assert gone not in lookbank.best(c["id"], 10)  # deleted pictures drop out


def test_face_match_line_on_a_chat_picture():
    from burrow import db, pictures
    c = db.create_character({"name": "Line Lu", "description": ""})
    im = db.add_image("fm.png", 64, 64, "x", {"face_match": {"character_id": c["id"], "score": 61, "missed": True}})
    v = pictures.face_match_view(im)
    assert v == {"character_id": c["id"], "name": "Line Lu", "score": 61, "missed": True, "trained": False}
    assert pictures.face_match_view(db.add_image("fm2.png", 64, 64, "x", {})) is None
