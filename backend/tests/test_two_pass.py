"""Two or three people, the way AI comic makers do it (v0.7.23): draw a few scenes with nobody's trained look, keep the
one with everybody in it, work out who is who by their colors, then repaint each person with only their own look."""
import pytest
from fastapi.testclient import TestClient

from conftest import write_safetensors
from test_images import SDXL, SDXL_LORA
from test_poses import nodes, prompts_seen
from test_regions import wait_job

ANN = "adult, woman, pink hair, green eyes, white dress"
BEN = "adult, man, short black hair, amber eyes, navy apron"


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "twopass-janku-test.safetensors", SDXL)
    write_safetensors(config.IMAGE_DIR / "loras" / "ann_burrow.safetensors", SDXL_LORA)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        c.post("/api/images/stop-engine")


def bodies(n):
    """A pretend body finder: n stick figures sized to the picture it is given."""
    import cv2
    import numpy as np
    from burrow import pose

    def detect(data, max_people=6):
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        h, w = img.shape[:2]
        return pose.preset("side", w, h)[:n], [], (w, h)
    return detect


def setup(client):
    from burrow import db
    model = next(m for m in client.get("/api/image-models").json() if "twopass-janku" in m["files"][0])
    lora = next(m for m in db.list_models("lora") if "ann_burrow" in m["files"][0])
    ann = client.post("/api/characters", json={"name": "Ann", "look": ANN}).json()
    db.update_character(ann["id"], {"trained": {"lora_id": lora["id"], "trigger": "ann_burrow", "strength": 0.8}})
    ben = client.post("/api/characters", json={"name": "Ben", "look": BEN}).json()
    p = {"model_id": model["id"], "prompt": "cafe, holding hands", "negative": "", "batch": 1, "seed": 5,
         "width": 1216, "height": 832, "style": "anime", "character_ids": [ann["id"], ben["id"]],
         "loras": [{"id": lora["id"], "strength": 0.8, "enabled": True}]}
    return model, lora, p


def test_look_tags_and_the_short_avoid_list():
    from burrow import images
    assert images._look_tags("adult, woman, (pink hair:1.2), green_eyes, 1girl") == {"pink hair", "green eyes"}
    assert images.auto_negative(["girl", "boy"], False)[:4] == ["solo", "fused bodies", "merged bodies", "extra limbs"]
    assert "out of frame" not in images.auto_negative(["girl", "boy"], False)


def test_scene_first_without_trained_looks(client, monkeypatch):
    from burrow import images as _im
    monkeypatch.setattr(_im, "extra_draws", lambda: True)  # 2026-12-19 redraws are a switch now
    from burrow import db, faces, images
    model, lora, p = setup(client)
    monkeypatch.setattr(faces, "touch_up_boxes", lambda *a, **k: [])
    plan = images.manager.plan(p)
    assert plan["batch"] == images.SCENE_TRIES and plan["tries"] == images.SCENE_TRIES
    assert images.manager.plan({**p, "batch": 2})["tries"] == 0  # several asked for: each one is kept
    job = wait_job(client, client.post("/api/images/jobs", json=p).json()["id"])
    assert job["state"] == "done", job
    wf = prompts_seen()[-1]  # body finder missing here: the first scene is kept, nobody is repainted
    assert nodes(wf, "EmptyLatentImage")[0]["inputs"]["batch_size"] == 4
    assert not nodes(wf, "LoraLoader") and not nodes(wf, "ConditioningSetMask")
    text = " ".join(n["inputs"]["text"] for n in nodes(wf, "CLIPTextEncode"))
    assert "pink hair" in text and "short black hair" in text and "ann_burrow" not in text
    assert "1girl" in text and "1boy" in text
    assert len(job["images"]) == 1
    params = job["images"][0]["params"]
    assert params["two_pass"] and params["scene_tries"] == 4 and len(params["other_tries"]) == 3
    assert all(db.get_image(i)["params"]["superseded"] for i in params["other_tries"])
    db.set_setting("people_two_pass", False)  # the switch: back to one drawing
    try:
        assert images.manager.plan(p)["tries"] == 0
    finally:
        db.set_setting("people_two_pass", True)


def test_best_scene_who_is_who_and_each_person_repainted(client, monkeypatch):
    from burrow import images as _im
    monkeypatch.setattr(_im, "extra_draws", lambda: True)  # 2026-12-19 redraws are a switch now
    from burrow import faces, images, pose
    model, lora, p = setup(client)
    monkeypatch.setattr(faces, "touch_up_boxes", lambda *a, **k: [])
    monkeypatch.setattr(pose, "have_model", lambda: True)
    monkeypatch.setattr(pose, "detect", bodies(2))
    counts = iter([1, 3, 2, 2])

    async def count(self, outputs, want, index=0):
        return next(counts)
    monkeypatch.setattr(images.ImageJobs, "_count_people", count)
    # the tagger sees Ann's colors on the RIGHT body: she is repainted there, even though she was named first
    monkeypatch.setattr(images, "_look_seen", lambda img, b: [{"short black hair": 0.9, "amber eyes": 0.8},
                                                              {"pink hair": 0.9, "green eyes": 0.8}])
    seen = {}
    real_fix = images.ImageJobs._fix_people

    async def fix(self, job, settings, src, n, masks, front, given=False):
        import numpy as np
        seen["centers"] = [float(np.where(m > 0.25)[1].mean()) for m in masks]
        seen["given"] = given
        return await real_fix(self, job, settings, src, n, masks, front, given)
    monkeypatch.setattr(images.ImageJobs, "_fix_people", fix)
    job = wait_job(client, client.post("/api/images/jobs", json=p).json()["id"])
    assert job["state"] == "done", job
    assert job["people_counts"] == [1, 3, 2, 2] and job["people_found"] == 2
    assert job["images"][0]["params"]["batch_index"] == 2  # the first scene with exactly two people
    assert job["who_is_who"] == "colors" and seen["given"]
    assert seen["centers"][0] > seen["centers"][1]  # Ann's body is the right one
    assert job["images"][0]["params"]["people_fixed"] == 2
    wf = prompts_seen()[-1]  # the repaint: Ann's trained look only on Ann
    ks = nodes(wf, "KSampler")
    assert len(ks) == 2
    for k in ks:
        pos = wf[k["inputs"]["positive"][0]]["inputs"]["text"]
        used = wf[k["inputs"]["model"][0]]["class_type"] == "LoraLoader"
        if "pink hair" in pos:
            assert used and "ann_burrow" in pos and "short black hair" not in pos
        else:
            assert not used and "short black hair" in pos and "pink hair" not in pos


def test_someone_missing_means_no_repaint(client, monkeypatch):
    from burrow import faces, images, pose
    model, lora, p = setup(client)
    monkeypatch.setattr(faces, "touch_up_boxes", lambda *a, **k: [])
    monkeypatch.setattr(pose, "have_model", lambda: True)
    monkeypatch.setattr(pose, "detect", bodies(1))
    job = wait_job(client, client.post("/api/images/jobs", json={**p, "batch": 2}).json()["id"])
    assert job["state"] == "done", job
    assert len(job["images"]) == 2 and all("people_fixed" not in im["params"] for im in job["images"])


def test_faces_told_apart_by_colors_when_bodies_overlap(client, monkeypatch):
    from burrow import faces, images, pose
    model, lora, p = setup(client)
    monkeypatch.setattr(pose, "have_model", lambda: True)
    monkeypatch.setattr(pose, "detect", bodies(1))  # the two bodies overlap: only one found
    monkeypatch.setattr(faces, "touch_up_boxes", lambda *a, **k: [[8, 8, 16, 16], [40, 8, 16, 16]])
    # Ann's colors are around the right face
    monkeypatch.setattr(images, "_look_scores", lambda img, areas, people: [[0.0, 0.9], [0.7, 0.1]])
    job = wait_job(client, client.post("/api/images/jobs", json=p).json()["id"])
    assert job["state"] == "done", job
    wf = prompts_seen()[-1]
    assert len(nodes(wf, "KSampler")) == 2
    for k in nodes(wf, "KSampler"):
        crop = wf[wf[wf[k["inputs"]["latent_image"][0]]["inputs"]["pixels"][0]]["inputs"]["image"][0]]
        pos = wf[k["inputs"]["positive"][0]]["inputs"]["text"]
        if crop["inputs"]["x"] == 40:
            assert "pink hair" in pos
        else:
            assert "short black hair" in pos


def test_quick_test_skips_the_touch_ups(client, monkeypatch):
    from burrow import db, faces, images, pose
    model, lora, p = setup(client)
    called = []
    monkeypatch.setattr(faces, "touch_up_boxes", lambda *a, **k: called.append(1) or [])
    monkeypatch.setattr(pose, "have_model", lambda: True)
    monkeypatch.setattr(pose, "detect", bodies(2))
    db.set_setting("quick_test", True)
    try:
        assert images.manager.plan(p)["tries"] == 0 and images.manager.plan(p)["batch"] == 1
        job = wait_job(client, client.post("/api/images/jobs", json=p).json()["id"])
        assert job["state"] == "done", job
        assert not called and "who_is_who" not in job
        params = job["images"][0]["params"]
        assert params["quick"] and "people_fixed" not in params and "other_tries" not in params
        wf = prompts_seen()[-1]
        assert nodes(wf, "EmptyLatentImage")[0]["inputs"]["batch_size"] == 1 and not nodes(wf, "LoraLoader")
    finally:
        db.set_setting("quick_test", False)


def test_text_censor_words_and_hair_check(client):
    from burrow import db, images
    model, lora, p = setup(client)
    plan = images.manager.plan(p)
    m = db.get_model(model["id"])
    _, neg, _, _ = images.manager._prompts(dict(p), plan, m, split=False, scene=True)
    assert "speech bubble" in neg and "bar censor" not in neg
    _, neg, _, _ = images.manager._prompts({**p, "prompt": "manga panels, cafe"}, plan, m, split=False, scene=True)
    assert "speech bubble" not in neg
    _, neg, _, _ = images.manager._prompts({**p, "prompt": "bed, nude"}, plan, m, split=False, scene=True)
    assert "bar censor" in neg
    ann = {"look": "adult, woman, long pink hair, twintails, green eyes"}
    assert images._hair_fits({"long pink hair": 0.8, "twintails": 0.6}, ann)
    assert not images._hair_fits({"short hair": 0.9}, ann)
    assert images._hair_fits({}, ann)  # can't tell: normal repaint


def test_wrong_hair_is_repainted_harder(client, monkeypatch):
    from burrow import faces, images, pose
    model, lora, p = setup(client)
    monkeypatch.setattr(faces, "touch_up_boxes", lambda *a, **k: [])
    monkeypatch.setattr(pose, "have_model", lambda: True)
    monkeypatch.setattr(pose, "detect", bodies(2))
    # left body: Ann's colours but Ben's short black hair; right body: Ben
    monkeypatch.setattr(images, "_look_seen", lambda img, b: [{"green eyes": 0.9, "white dress": 0.9, "1girl": 0.9,
                                                               "short black hair": 0.8},
                                                              {"amber eyes": 0.9, "navy apron": 0.8, "1boy": 0.9,
                                                               "short black hair": 0.8}])
    job = wait_job(client, client.post("/api/images/jobs", json={**p, "batch": 2}).json()["id"])
    assert job["state"] == "done", job
    assert job["strong_people"] == [0]
    wf = prompts_seen()[-1]
    strengths = sorted(k["inputs"]["denoise"] for k in nodes(wf, "KSampler"))
    assert strengths == [0.5, images.STRONG_DENOISE]


def test_scene_clothing_wins_over_the_saved_outfit_and_names_leave_the_lines(client):
    from burrow import db, images
    model, lora, p = setup(client)
    ids = p["character_ids"]
    q = {**p, "prompt": "1girl 1boy, fully nude, bedroom", "character_ids": [],
         "regions": [{"name": "Ann", "character_id": ids[0], "extra": "hands on Ben's shoulders"},
                     {"name": "Ben", "character_id": ids[1], "extra": "smiling at Ann"}]}
    plan = images.manager.plan(q)
    m = db.get_model(model["id"])
    _, _, regions, _ = images.manager._prompts(dict(q), plan, m, force_split=True)
    assert "white dress" not in regions[0]["prompt"] and "navy apron" not in regions[1]["prompt"]
    assert "pink hair" in regions[0]["prompt"] and "partner's shoulders" in regions[0]["prompt"]
    assert "Ben" not in regions[0]["prompt"] and "smiling at partner" in regions[1]["prompt"]
    prompt, neg, _, _ = images.manager._prompts(dict(q), plan, m, split=False, scene=True)
    assert "white dress" not in prompt and "navy apron" not in prompt and "fully nude" in prompt
    assert images._no_names("kissing Mika Sato, Mika smiles", ["Mika Sato"]) == "kissing partner, partner smiles"


def test_chat_pictures_come_in_fours_unless_switched_off_or_quick():
    from burrow import db, pictures
    try:
        db.set_setting("chat_pick4", True)
        db.set_setting("quick_test", False)
        assert pictures.chat_batch() == 4
        db.set_setting("quick_test", True)
        assert pictures.chat_batch() == 1
        db.set_setting("quick_test", False)
        db.set_setting("chat_pick4", False)
        assert pictures.chat_batch() == 1
    finally:
        db.set_setting("chat_pick4", True)
        db.set_setting("quick_test", False)


def test_pictures_that_match_no_clothes_come_first(monkeypatch, tmp_path):
    from burrow import config, images, tagger
    out = config.COMFY_WORK_DIR / "output"
    out.mkdir(parents=True, exist_ok=True)
    for i in range(3):
        (out / f"undress-{i}.png").write_bytes(bytes([i]))
    seen = {0: [("dress", 0.9)], 1: [("completely_nude", 0.8)], 2: [("nude", 0.4)]}
    monkeypatch.setattr(tagger, "have_model", lambda: True)
    monkeypatch.setattr(tagger, "raw_tags", lambda data: (seen[data[0]], []))
    outputs = [{"filename": f"undress-{i}.png", "subfolder": ""} for i in range(3)]
    assert images._undressed_scores(outputs, {"prompt": "bed, fully nude"}) == [0.0, 0.8, 0.4]
    assert images._undressed_scores(outputs, {"prompt": "bed, white dress"}) == [0.0, 0.0, 0.0]
