"""Two-person pictures: the optional pose guide, one in front of the other, and "fix each person" (v0.7.19)."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import write_safetensors
from test_images import SDXL
from test_regions import wait_job

ANN = "adult, woman, pink hair, green eyes, white dress"
BEN = "adult, man, short black hair, amber eyes, navy apron"
CONTROLNET = {"controlnet_down_blocks.0.weight": None, "controlnet_cond_embedding.conv_in.weight": None}


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "poses-janku-test.safetensors", SDXL)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        c.post("/api/images/stop-engine")


def prompts_seen():
    """Every workflow the fake engine ran in this module, oldest first."""
    from burrow import config
    return [json.loads((config.COMFY_WORK_DIR / "last_prompt.json").read_text())]


def nodes(wf, cls):
    return [n for n in wf.values() if n["class_type"] == cls]


def setup_pair(client):
    from burrow import db
    model = next(m for m in client.get("/api/image-models").json() if "poses-janku" in m["files"][0])
    ids = [client.post("/api/characters", json={"name": n, "look": lk}).json()["id"] for n, lk in (("Ann", ANN), ("Ben", BEN))]
    return model, {"model_id": model["id"], "prompt": "cafe, smiling", "negative": "", "batch": 1, "seed": 5,
                   "width": 1216, "height": 832, "loras": [], "style": "anime", "character_ids": ids}


def test_presets_draw_and_make_body_shapes():
    import cv2
    import numpy as np
    from burrow import pose
    for key, pr in pose.PRESETS.items():
        people = pose.preset(key, 1216, 832)
        assert len(people) == pr["people"] and all(len(p) == 18 for p in people)
        img = cv2.imdecode(np.frombuffer(pose.draw(people, 1216, 832), np.uint8), 1)
        assert img.shape == (832, 1216, 3) and img.any()
        masks = pose.silhouettes(people, 1216, 832, 0 if pr["layout"] == "front_back" else -1)
        assert len(masks) == len(people) and all(m.max() > 0.9 for m in masks)
    # one behind the other: the front person keeps all of their body, the one behind gets what's left
    f, b = pose.silhouettes(pose.preset("behind", 1216, 832), 1216, 832, 0)
    assert float((f * b).sum()) < 0.05 * float(f.sum())
    # a pose read from a tall picture fits inside a wide one
    fitted = pose.from_shares([[[0.5, 0.0]] + [None] * 17, [[0.5, 1.0]] + [None] * 17], 0.5, 1216, 832)
    assert 0 < fitted[0][0][0] < 1216 and fitted[1][0][1] == pytest.approx(832)


def test_match_pairs_found_bodies_with_people():
    import numpy as np
    from burrow import pose
    left, right = np.zeros((10, 20)), np.zeros((10, 20))
    left[:, :10], right[:, 10:] = 1, 1
    assert pose.match([right, left], [left, right]) == [1, 0]
    assert pose.match([left], [left, right]) is None


def test_pose_guide_needs_its_download_first(client):
    model, p = setup_pair(client)
    r = client.post("/api/images/jobs", json={**p, "pose": {"preset": "hug"}})
    assert r.status_code == 409 and r.json()["code"] == "missing_helpers"
    assert r.json()["details"]["helpers"] == ["openpose_noob"]  # a JANKU / Illustrious model gets the NoobAI pose guide


def test_pose_guide_front_and_back_and_fixing_each_person(client):
    from burrow import config, db, families
    write_safetensors(config.IMAGE_DIR / "controlnet" / families.HELPERS["openpose_noob"]["file"], CONTROLNET)
    client.post("/api/image-models/scan")
    model, p = setup_pair(client)
    plain = client.get("/api/image-models").json()
    assert any(m["kind"] == "controlnet" for m in plain)

    db.set_setting("fix_people", False)
    before = set((config.COMFY_WORK_DIR / "input").glob("burrow_*.png"))
    job = wait_job(client, client.post("/api/images/jobs", json={**p, "pose": {"preset": "behind"}, "layout": "front1",
                                                                  "pose_strength": 0.7}).json()["id"])
    assert job["state"] == "done", job
    wf = prompts_seen()[-1]
    guide = nodes(wf, "ControlNetApplyAdvanced")
    assert len(guide) == 1 and guide[0]["inputs"]["strength"] == 0.7
    assert nodes(wf, "ControlNetLoader")[0]["inputs"]["control_net_name"] == "noob_openpose.safetensors"
    assert len(nodes(wf, "LoadImageMask")) == 2  # each person's body-shaped part
    saved = job["images"][0]["params"]
    assert saved["pose"] == "behind" and saved["layout"] == "front1" and "control" not in saved
    assert "hug from behind" in saved["prompt"]  # the pose says what it is, too
    # the pose and mask pictures made for the job are cleaned up
    assert set((config.COMFY_WORK_DIR / "input").glob("burrow_*.png")) == before

    # front and back without a pose
    job = wait_job(client, client.post("/api/images/jobs", json={**p, "layout": "front0"}).json()["id"])
    wf = prompts_seen()[-1]
    assert job["state"] == "done" and not nodes(wf, "ControlNetApplyAdvanced") and len(nodes(wf, "LoadImageMask")) == 2

    # fix each person: a second pass repaints each body with only that person's words, the one in front last
    db.set_setting("fix_people", True)
    db.set_setting("face_fix", False)
    job = wait_job(client, client.post("/api/images/jobs", json={**p, "layout": "front0"}).json()["id"])
    assert job["state"] == "done", job
    img = job["images"][0]
    assert img["params"]["people_fixed"] == 2 and img["params"]["before_touchup"]
    wf = prompts_seen()[-1]
    ks = nodes(wf, "KSampler")
    assert len(ks) == 2 and all(k["inputs"]["denoise"] == families.FIX_DENOISE for k in ks)
    words = [wf[k["inputs"]["positive"][0]]["inputs"]["text"] for k in ks]
    assert "navy apron" in words[0] and "pink hair" not in words[0]  # Ben behind first
    assert "pink hair" in words[1] and "navy apron" not in words[1]  # Ann in front, drawn over him
    db.set_setting("face_fix", True)


def test_pose_list_and_reader_status(client):
    r = client.get("/api/poses?w=1216&h=832").json()
    assert {p["key"] for p in r["presets"]} >= {"side", "hug", "behind", "row3"}
    assert r["reader"]["ready"] is False
    res = client.post("/api/poses/read", json={"image": "burrow_0123456789abcdef.png"})
    assert res.status_code == 404


def test_pose_reader_decoding():
    """The DWPose number crunching, with made-up model outputs (the real files aren't downloaded in tests)."""
    import numpy as np
    from burrow import pose
    sx, sy = np.zeros((1, 133, 576)), np.zeros((1, 133, 768))
    for c in range(17):  # every body point at the middle of the 288 x 384 crop
        sx[0, c, 288], sy[0, c, 384] = 0.9, 0.9
    sx[0, 3, 288] = 0.1  # the left ear isn't sure
    center, scale = np.array([500.0, 400.0]), np.array([300.0, 400.0])
    pts = pose.decode_simcc(sx, sy, center, scale, (288, 384))
    assert len(pts) == 18 and pts[0] == pytest.approx((500.0, 400.0))
    assert pts[1] == pytest.approx((500.0, 400.0))  # the neck: between the shoulders
    assert pts[17] is None
    # YOLOX: one confident person (already decoded boxes) plus a doubtful one
    out = np.zeros((2, 85), np.float32)
    out[0, :6] = [320, 320, 100, 300, 0.9, 0.95]
    out[1, :6] = [100, 100, 50, 50, 0.9, 0.1]
    boxes = pose.decode_yolox(out[None], 0.5)
    assert len(boxes) == 1 and boxes[0][:4] == pytest.approx([540, 340, 740, 940])


def test_chat_pictures_front_back_pose_words_redo_menu_and_choosing(client):
    import time
    from burrow import db, pictures
    model, _ = setup_pair(client)
    conv = client.post("/api/conversations", json={}).json()
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {
        "picture_model": model["id"], "picture_looks": {"Cleo": ANN, "Dan": BEN}}})
    conv = db.get_conversation(conv["id"])

    # "from behind": one in front of the other (the first named in front) instead of side by side
    p = pictures.job_params(conv, "1girl, 1boy, hugging from behind, park", "Cleo, Dan")
    assert p["layout"] == "front0" and "pose" not in p  # the pose guide in chat is off until switched on
    assert pictures.pose_for("hugging from behind, park", 2) == "behind"
    assert pictures.pose_for("sitting on a bench", 2) == "sitting" and pictures.pose_for("lying in bed", 2) == ""
    db.set_setting("chat_pose", True)  # on, and the pose guide is installed (previous test): it's used
    p = pictures.job_params(conv, "1girl, 1boy, hugging, park", "Cleo, Dan")
    assert p["pose"] == {"preset": "hug"}
    db.set_setting("chat_pose", False)
    # the Redo menu: four to choose from, the other person in front, or swapped sides
    p = pictures.job_params(conv, "1girl, 1boy, park", "Cleo, Dan", opts={"batch": 4, "swap": True, "layout": "front1"})
    assert p["batch"] == 4 and p["layout"] == "front1" and [r["name"] for r in p["regions"]] == ["Dan", "Cleo"]

    db.set_setting("fix_people", False)
    msg = db.add_message(conv["id"], "assistant", '<picture who="Cleo, Dan">1girl, 1boy, park</picture>')
    pic = client.post(f"/api/conversations/{conv['id']}/messages/{msg['id']}/draw", json={"index": 0}).json()
    pic = client.post(f"/api/pictures/{pic['id']}/redo", json={"batch": 3}).json()
    deadline = time.time() + 30
    while pictures.get(pic["id"])["state"] in pictures.PENDING and time.time() < deadline:
        time.sleep(0.2)
    pic = pictures.get(pic["id"])
    assert pic["state"] == "done" and len(pic["image_ids"]) == 3
    chosen = client.post(f"/api/pictures/{pic['id']}/choose", json={"image_id": pic["image_ids"][2]}).json()
    assert chosen["image_ids"][0] == pic["image_ids"][2] and len(chosen["image_ids"]) == 3
    assert client.post(f"/api/pictures/{pic['id']}/choose", json={"image_id": "nope"}).status_code == 400
    db.set_setting("fix_people", True)


def test_group_avoid_words_and_someone_elses_trained_look(client):
    from burrow import config, db, images
    write_safetensors(config.IMAGE_DIR / "loras" / "zed_burrow.safetensors",
                      {"lora_unet_down_blocks_0_attn.lora_down.weight": None, "lora_te2_text_model_x.lora_up.weight": None})
    client.post("/api/image-models/scan")
    lora = next(m for m in db.list_models("lora") if "zed_burrow" in m["files"][0])
    zed = client.post("/api/characters", json={"name": "Zed", "look": "adult, man, green hair"}).json()
    db.update_character(zed["id"], {"trained": {"lora_id": lora["id"], "trigger": "zed_burrow", "strength": 0.8}})
    model, p = setup_pair(client)
    p = {**p, "loras": [{"id": lora["id"], "strength": 0.8, "enabled": True}]}  # Zed's look ticked, Zed not picked
    prompt, negative, regions, shared = images.manager._prompts(p, images.manager.plan(p), db.get_model(model["id"]))
    assert shared == [] and p["_left_out_loras"] == [lora["name"]]
    assert negative.startswith("solo, fused bodies, merged bodies, extra limbs")
    # Zed picked: his look is only in his part, at full strength
    p2 = {**p, "character_ids": [p["character_ids"][0], zed["id"]]}
    _, _, regions, shared = images.manager._prompts(p2, images.manager.plan(p2), db.get_model(model["id"]))
    assert shared == [] and regions[1]["loras"] == [{"file": "zed_burrow.safetensors", "strength": 0.8}]
    # nobody cut off by the edge, unless that's what was asked for
    assert "out of frame" in negative and "pov" in negative
    _, asked, _, _ = images.manager._prompts({**p2, "prompt": "cafe, pov"}, images.manager.plan(p2), db.get_model(model["id"]))
    assert "pov" not in asked.split(", ") and "cropped" in asked
    db.set_setting("auto_negative", False)
    _, negative, _, _ = images.manager._prompts(p2, images.manager.plan(p2), db.get_model(model["id"]))
    assert "fused" not in negative
    db.set_setting("auto_negative", True)


def test_auto_negative_by_who_is_in_it():
    from burrow.images import auto_negative
    assert auto_negative(["girl", "boy"], False)[:4] == ["solo", "fused bodies", "merged bodies", "extra limbs"]
    assert "multiple boys" in auto_negative(["girl", "boy"], False) and "1boy" not in auto_negative(["girl", "boy"], False)
    assert "bara" in auto_negative(["girl", "boy"], False, soft=True)  # a girly boy: no big masculine stranger
    assert "1boy" in auto_negative(["girl", "girl"], False) and "multiple girls" not in auto_negative(["girl", "girl"], False)
    assert auto_negative(["girl"], True) == []  # one girl with someone unnamed: a second person is wanted
    assert auto_negative([], False) == []


def test_draws_again_when_someone_is_missing(client, monkeypatch):
    from burrow import db, images, pose
    model, p = setup_pair(client)
    db.set_setting("fix_people", False)
    db.set_setting("face_fix", False)
    db.set_setting("retry_people", True)  # off by default since v0.7.22
    monkeypatch.setattr(pose, "have_model", lambda: True)
    counts = iter([1, 1, 2])

    async def count(self, outputs, want):
        return next(counts)
    monkeypatch.setattr(images.ImageJobs, "_count_people", count)
    job = wait_job(client, client.post("/api/images/jobs", json={**p, "seed": -1}).json()["id"])
    assert job["state"] == "done" and job["people_tries"] == 3 and job["people_found"] == 2
    assert len(job["images"]) == 1 and job["images"][0]["params"]["seed"] == job["seed"]
    # a seed you set is yours: no second try
    counts = iter([1])
    job = wait_job(client, client.post("/api/images/jobs", json={**p, "seed": 5}).json()["id"])
    assert job["state"] == "done" and "people_tries" not in job
    db.set_setting("retry_people", False)
    db.set_setting("fix_people", True)
    db.set_setting("face_fix", True)


def test_add_words_switch_off_uses_only_your_words(client):
    from burrow import db
    model, p = setup_pair(client)
    db.set_setting("fix_people", False)
    db.set_setting("face_fix", False)
    try:
        for adds in (True, False):
            db.set_setting("add_words", adds)
            job = wait_job(client, client.post("/api/images/jobs", json=p).json()["id"])
            assert job["state"] == "done", job
            img = job["images"][0]
            wf = prompts_seen()[-1]
            texts = " | ".join(n["inputs"]["text"] for n in nodes(wf, "CLIPTextEncode"))
            assert ("masterpiece" in img["prompt"]) is adds
            assert ("1girl" in texts) is adds and "pink hair" in texts  # the looks always stay
            assert bool(img["params"]["auto_negative"]) is adds
            assert "loli" in img["params"]["negative"] or "child" in img["params"]["negative"]  # the safety words always stay
    finally:
        db.set_setting("add_words", True)
        db.set_setting("face_fix", True)
