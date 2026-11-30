"""Two or three people in one picture: each person drawn in their own part, so their looks never mix (v0.7.11)."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_safetensors
from test_images import SDXL, SDXL_LORA

ALBEDO = "albedo (overlord), long black hair, yellow eyes, white horns, black wings, white dress"
MAREN = "adult, old woman, silver hair, long braid, grey eyes, scar on cheek, red scarf, blue overalls"


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "regions-janku-test.safetensors", SDXL)
    write_safetensors(config.IMAGE_DIR / "loras" / "maren_burrow.safetensors", SDXL_LORA)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        from burrow import db
        db.set_setting("fix_people", False)  # these tests read the drawing's own workflow (test_poses.py covers it)
        from burrow import db as _db
        _db.set_setting("chat_pick4", False)  # one picture per chat tag, so the drawing is easy to read
        _db.set_setting("people_two_pass", False)  # the older one-drawing way (test_two_pass.py covers the new one)
        yield c
        _db.set_setting("people_two_pass", True)
        c.post("/api/images/stop-engine")


def wait_job(client, jid, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = next(j for j in client.get("/api/images/jobs").json() if j["id"] == jid)
        if job["state"] in ("done", "error", "cancelled"):
            return job
        time.sleep(0.2)
    raise AssertionError(f"job stuck: {job}")


def last_workflow():
    from burrow import config
    return json.loads((config.COMFY_WORK_DIR / "last_prompt.json").read_text())


def texts(wf):
    return [n["inputs"]["text"] for n in wf.values() if n["class_type"] == "CLIPTextEncode"]


def test_split_people_lines():
    from burrow import pictures
    scene, extras = pictures.split_people(
        "2girls, kitchen table, tea, upper body Maren: holding teacup, wary smile Albedo: calm stare, (red eyes:1.2)",
        ["Maren", "Albedo"])
    assert scene == "2girls, kitchen table, tea, upper body"
    assert extras == {"Maren": "holding teacup, wary smile", "Albedo": "calm stare, (red eyes:1.2)"}
    # first names work, and a description without lines stays whole
    assert pictures.split_people("2girls, cafe; mika: waving", ["Mika Sato", "Daichi"])[1] == {"Mika Sato": "waving"}
    assert pictures.split_people("2girls, cafe, (smile:1.1)", ["Mika", "Daichi"]) == ("2girls, cafe, (smile:1.1)", {})


def test_spans_cover_the_picture_and_faces_find_their_person():
    from burrow import families, images
    spans = families.region_spans(2, 1216)
    assert spans[0][0] == 0 and spans[-1][0] + spans[-1][1] == 1216 and spans[0][1] > 608  # a soft overlap
    assert all(x % 8 == 0 and w % 8 == 0 for x, w in families.region_spans(3, 1216))
    # as many faces as people: matched left to right even if someone leans over the middle
    assert images.face_owners([[700, 100, 200, 200], [500, 90, 180, 180]], 1216, 2) == [1, 0]
    # an extra face: each goes to the part its middle is in
    assert images.face_owners([[100, 0, 100, 100], [900, 0, 100, 100], [1000, 0, 100, 100]], 1216, 2) == [0, 1, 1]


def test_two_people_each_get_their_own_part_and_lora(client, monkeypatch):
    from burrow import db, faces, images, pictures
    model = next(m for m in client.get("/api/image-models").json() if "regions-janku" in m["files"][0])
    lora = next(m for m in db.list_models("lora") if "maren_burrow" in m["files"][0])
    maren = client.post("/api/characters", json={"name": "Maren", "look": MAREN}).json()
    db.update_character(maren["id"], {"trained": {"lora_id": lora["id"], "trigger": "maren_burrow", "strength": 0.8}})
    conv = client.post("/api/conversations", json={}).json()
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {
        "picture_model": model["id"], "picture_looks": {"Albedo": ALBEDO}}})
    conv = db.get_conversation(conv["id"])

    # the chat model wrote both looks into one list, plus a line per person
    p = pictures.job_params(conv, "2girls, sitting, kitchen table, tea, silver hair, scar on cheek, white horns "
                                  "Maren: holding teacup, wary smile Albedo: calm stare", "Maren, Albedo")
    assert (p["width"], p["height"]) == (1216, 832)  # two people: wide
    assert [r["name"] for r in p["regions"]] == ["Maren", "Albedo"]
    assert p["regions"][0]["character_id"] == maren["id"] and p["regions"][1]["look"] == ALBEDO
    assert p["regions"][1]["extra"] == "calm stare"
    assert any(lo["id"] == lora["id"] for lo in p["loras"])  # Maren's trained look comes along...

    seen = []
    monkeypatch.setattr(faces, "touch_up_boxes", lambda path, size=None, small=faces.SMALL, limit=2: (
        seen.append((small, limit)) or [[800, 100, 200, 200], [200, 120, 200, 200]]))
    msg = db.add_message(conv["id"], "assistant", "<picture who=\"Maren, Albedo\">2girls, sitting, kitchen table, tea, "
                         "silver hair, scar on cheek, white horns\nMaren: holding teacup\nAlbedo: calm stare</picture>")
    pic = client.post(f"/api/conversations/{conv['id']}/messages/{msg['id']}/draw", json={"index": 0}).json()
    deadline = time.time() + 30
    while pictures.get(pic["id"])["state"] in pictures.PENDING and time.time() < deadline:
        time.sleep(0.2)
    pic = pictures.get(pic["id"])
    assert pic["state"] == "done", pic
    assert seen == [(faces.GROUP_SMALL, 3)]  # every face that isn't a close-up, up to one per person (+1)
    image = db.get_image(pic["image_ids"][0])
    assert image["params"]["people_split"] == ["Maren", "Albedo"] and image["params"]["faces_fixed"] == 2
    assert "regions" not in image["params"]

    # the touch-up: Albedo's face (right) is redrawn with only her words and without Maren's LoRA
    wf = last_workflow()
    ks = [n for n in wf.values() if n["class_type"] == "KSampler"]
    assert len(ks) == 2
    for k in ks:
        pos = wf[k["inputs"]["positive"][0]]["inputs"]["text"]
        lora_used = wf[k["inputs"]["model"][0]]["class_type"] == "LoraLoader"
        if "white horns" in pos:
            assert "scar on cheek" not in pos and "silver hair" not in pos and not lora_used
        else:
            assert "scar on cheek" in pos and "maren_burrow" in pos and "white horns" not in pos and lora_used

    # the first drawing: the scene is shared, each look only in its own masked part, the LoRA only in Maren's part
    first = db.get_image(image["params"]["before_touchup"])
    assert first["params"]["superseded"]
    assert "scar on cheek" not in first["prompt"] and "white horns" not in first["prompt"]
    assert "2girls" in first["prompt"] and "kitchen table" in first["prompt"]


def test_the_first_drawing_workflow(client):
    """Build the first drawing's workflow directly and check its shape."""
    from burrow import families
    wf = families.build_workflow({
        "family": "sdxl", "loader": "checkpoint", "model_file": "regions-janku-test.safetensors", "text_encoders": [],
        "vae_file": None, "loras": [], "prompt": "masterpiece, 2girls, kitchen", "negative": "child",
        "width": 1216, "height": 832, "batch": 1, "seed": 5, "steps": 28, "cfg": 5, "sampler": "euler_ancestral",
        "scheduler": "normal", "clip_skip": 2, "regions": [
            {"name": "Maren", "prompt": "maren_burrow, scar on cheek, kitchen", "x": 0, "w": 656,
             "loras": [{"file": "maren_burrow.safetensors", "strength": 0.8}]},
            {"name": "Albedo", "prompt": "white horns, kitchen", "x": 560, "w": 656, "loras": []}],
        "prefix": "burrow/x"})
    kinds = [n["class_type"] for n in wf.values()]
    assert kinds.count("ConditioningSetMask") == 3 and kinds.count("ConditioningCombine") == 2
    assert kinds.count("MaskComposite") == 2 and kinds.count("SetLatentNoiseMask") == 1
    ks = [n for n in wf.values() if n["class_type"] == "KSampler"]
    assert len(ks) == 2  # the whole picture, then Maren's part again with her LoRA
    first, again = ks
    assert wf[first["inputs"]["model"][0]]["class_type"] == "CheckpointLoaderSimple"
    lora = wf[again["inputs"]["model"][0]]
    assert lora["class_type"] == "LoraLoader" and lora["inputs"]["lora_name"] == "maren_burrow.safetensors"
    assert again["inputs"]["denoise"] == families.REGION_DENOISE and again["inputs"]["latent_image"][0] in wf
    assert "white horns" not in wf[again["inputs"]["positive"][0]]["inputs"]["text"]
    # Albedo's part mask starts at her x and fades towards Maren
    piece = next(n for n in wf.values() if n["class_type"] == "MaskComposite" and n["inputs"]["x"] == 560)
    feather = wf[piece["inputs"]["source"][0]]["inputs"]
    assert feather["left"] > 0 and feather["right"] == 0
    # the clip-skip setting is kept on the LoRA branch too
    assert kinds.count("CLIPSetLastLayer") == 2


def test_picked_characters_on_the_images_page_are_split_too(client):
    from burrow import db
    model = next(m for m in client.get("/api/image-models").json() if "regions-janku" in m["files"][0])
    a = client.post("/api/characters", json={"name": "Rin", "look": "adult, young woman, short red hair, green eyes"}).json()
    b = client.post("/api/characters", json={"name": "Kai", "look": "adult, young man, long blue hair, eyepatch"}).json()
    job = wait_job(client, client.post("/api/images/jobs", json={
        "model_id": model["id"], "prompt": "1girl, 1boy, park bench", "style": "anime", "width": 1216, "height": 832,
        "character_ids": [a["id"], b["id"]]}).json()["id"])
    assert job["state"] == "done", job
    image = job["images"][0]
    assert image["params"]["people_split"] == ["Rin", "Kai"]
    assert "eyepatch" not in db.get_image(image["id"])["prompt"]
    t = texts(last_workflow())
    assert any("short red hair" in x and "eyepatch" not in x for x in t)
    assert any("eyepatch" in x and "short red hair" not in x for x in t)

    # switched off: one prompt for everyone, as before
    db.set_setting("split_people", False)
    try:
        job = wait_job(client, client.post("/api/images/jobs", json={
            "model_id": model["id"], "prompt": "1girl, 1boy, park bench", "character_ids": [a["id"], b["id"]]}).json()["id"])
        assert job["images"][0]["params"]["people_split"] == []
        assert "eyepatch" in job["images"][0]["prompt"] and "short red hair" in job["images"][0]["prompt"]
    finally:
        db.set_setting("split_people", True)


def test_falls_back_to_one_prompt_if_the_engine_refuses(client, monkeypatch):
    from burrow import comfy, images
    model = next(m for m in client.get("/api/image-models").json() if "regions-janku" in m["files"][0])
    a = client.post("/api/characters", json={"name": "Ivy", "look": "adult, young woman, green hair"}).json()
    b = client.post("/api/characters", json={"name": "Lou", "look": "adult, young woman, pink hair"}).json()
    real = comfy.manager.run
    calls = []

    async def picky(workflow, *a, **k):
        calls.append(workflow)
        if any(n["class_type"] == "ConditioningSetMask" for n in workflow.values()):
            raise comfy.ComfyError("Prompt outputs failed validation: ConditioningSetMask")
        return await real(workflow, *a, **k)
    monkeypatch.setattr(comfy.manager, "run", picky)
    monkeypatch.setattr(images.faces, "touch_up_boxes", lambda *a, **k: [])
    job = wait_job(client, client.post("/api/images/jobs", json={
        "model_id": model["id"], "prompt": "2girls, beach", "character_ids": [a["id"], b["id"]]}).json()["id"])
    assert job["state"] == "done" and len(calls) == 2, job
    assert job["images"][0]["params"]["people_split"] == []


def test_people_count_comes_from_who_is_in_it():
    from burrow import images
    assert images.gender_of("adult futanari woman, long black hair") == "girl"
    assert images.gender_of("adult teenage boy, bob cut black hair") == "boy"
    assert images.gender_of("adult, mature female, old woman, scar on cheek") == "girl"
    assert images.gender_of("albedo (overlord), long black hair, white dress") == "girl"
    assert images.gender_of("tall, red hair") == ""
    assert images.count_tags(["girl", "boy"]) == "1girl, 1boy"
    assert images.count_tags(["girl", "girl", ""]) == "2girls, 1other"


def test_uncensored_pair_gets_a_real_count_and_one_person_per_part(client, monkeypatch):
    from burrow import db, faces, families
    model = next(m for m in client.get("/api/image-models").json() if "regions-janku" in m["files"][0])
    yuna = client.post("/api/characters", json={"name": "Yuna", "look": "adult futanari woman, long black hair"}).json()
    em = client.post("/api/characters", json={"name": "Em", "look": "adult, young man, bob cut black hair"}).json()
    monkeypatch.setattr(faces, "touch_up_boxes", lambda *a, **k: [])
    job = wait_job(client, client.post("/api/images/jobs", json={
        "model_id": model["id"], "prompt": "2people, fully naked, having sex, bed, intimate", "style": "anime",
        "width": 1216, "height": 832, "character_ids": [yuna["id"], em["id"]]}).json()["id"])
    assert job["state"] == "done", job
    prompt = db.get_image(job["images"][0]["id"])["prompt"]
    assert "1girl, 1boy" in prompt and "2people" not in prompt
    wf = last_workflow()
    t = texts(wf)
    assert any(x.count("1girl") == 1 and "futanari" in x and "1boy" not in x for x in t)  # Yuna's part: just her
    assert any("1boy" in x and "bob cut" in x and "1girl" not in x for x in t)
    # touching: the two parts overlap a lot more than side by side
    piece = next(n for n in wf.values() if n["class_type"] == "MaskComposite" and n["inputs"]["x"] > 0)
    assert piece["inputs"]["x"] < 1216 // 2 - 100
    assert families.region_spans(2, 1216, close=True)[1][0] < families.region_spans(2, 1216)[1][0]


def test_one_person_is_solo_unless_someone_else_is_in_it(client, monkeypatch):
    from burrow import db, faces
    model = next(m for m in client.get("/api/image-models").json() if "regions-janku" in m["files"][0])
    ann = client.post("/api/characters", json={
        "name": "Ann", "look": "masterpiece, best quality, adult, young woman, green eyes"}).json()
    monkeypatch.setattr(faces, "touch_up_boxes", lambda *a, **k: [])

    def draw(prompt):
        job = wait_job(client, client.post("/api/images/jobs", json={
            "model_id": model["id"], "prompt": prompt, "style": "anime", "character_ids": [ann["id"]]}).json()["id"])
        return db.get_image(job["images"][0]["id"])["prompt"]
    p = draw("nude, lying on bed")
    assert "1girl, solo" in p and p.count("masterpiece") == 1  # the look's own quality tags aren't repeated
    assert "solo" not in draw("having sex, bed")
    assert "1girl" not in draw("2girls, beach").replace("2girls", "")


def test_weighted_looks_counts_with_spaces_and_names(client, monkeypatch):
    from burrow import db, faces, images
    assert images.gender_of("(adult teenage boy:1.3), small chest, bob cut black hair") == "boy"
    assert images.soft_boy("(adult teenage boy:1.3), bob cut black hair, white blouse with frills, big butt")
    assert not images.soft_boy("adult, young man, short hair, muscular")
    assert images.split_counts("1girl 1boy, sex") == "1girl, 1boy, sex"
    assert images.fill_genders(["girl", ""], ["1girl", "1boy"]) == ["girl", "boy"]
    model = next(m for m in client.get("/api/image-models").json() if "regions-janku" in m["files"][0])
    yuna = client.post("/api/characters", json={"name": "Yuna", "look": "(adult futanari woman:1.3), long black hair"}).json()
    em = client.post("/api/characters", json={"name": "Em", "look": "(adult teenage boy:1.3), bob cut black hair, "
                                                                    "white blouse with frills, big butt"}).json()
    monkeypatch.setattr(faces, "touch_up_boxes", lambda *a, **k: [])
    job = wait_job(client, client.post("/api/images/jobs", json={
        "model_id": model["id"], "prompt": "2people, 1girl 1boy, yuna, em, sex, bed", "people": "2people, 1girl, 1boy",
        "style": "anime", "width": 1216, "height": 832, "character_ids": [yuna["id"], em["id"]]}).json()["id"])
    prompt = db.get_image(job["images"][0]["id"])["prompt"]
    assert prompt.count("1girl") == 1 and prompt.count("1boy") == 1 and "1other" not in prompt
    assert "2people" not in prompt and "yuna" not in prompt and ", em," not in prompt and "otoko no ko" in prompt
    t = texts(last_workflow())
    assert any("1boy" in x and "otoko no ko" in x and "futanari" not in x for x in t)


def test_adult_style_age_words_portrait_words_and_flat_counts(client, monkeypatch):
    from burrow import db, faces, families
    assert families.grown_up("(adult teenage boy:1.3), teen, canteen") == "(young adult boy:1.3), young adult, canteen"
    p, _ = families.compose_prompt("anime", "teenager, park", "", ["teen girl, red hair"])
    assert "teen" not in p.replace("canteen", "") and "young adult girl" in p
    model = next(m for m in client.get("/api/image-models").json() if "regions-janku" in m["files"][0])
    a = client.post("/api/characters", json={"name": "Nia", "look": "adult, young woman, red hair, standing, bedroom, soft lighting"}).json()
    b = client.post("/api/characters", json={"name": "Tom", "look": "adult, young man, blue hair"}).json()
    monkeypatch.setattr(faces, "touch_up_boxes", lambda *a, **k: [])

    def draw(prompt):
        return wait_job(client, client.post("/api/images/jobs", json={
            "model_id": model["id"], "prompt": prompt, "style": "anime", "character_ids": [a["id"], b["id"]]}).json()["id"])
    draw("2people, beach, sunset")
    assert not any("bedroom" in x or "standing" in x for x in texts(last_workflow()))  # her portrait's room stays out
    db.set_setting("split_people", False)
    try:
        prompt = draw("2people, beach, sunset")["images"][0]["prompt"]
        assert "2people" not in prompt and "1girl, 1boy" in prompt
    finally:
        db.set_setting("split_people", True)


def test_a_deleted_character_still_picked_is_left_out(client):
    """v0.7.18: the Images page kept a deleted character picked; the picture failed with "list index out of range"."""
    from burrow import db, images
    model = next(m for m in client.get("/api/image-models").json() if "regions-janku" in m["files"][0])
    ids = ["0123456789abcdef"] + [client.post("/api/characters", json={"name": n, "look": lk}).json()["id"]
                                  for n, lk in (("Ann", "adult, woman, pink hair"), ("Ben", "adult, man, black hair"))]
    p = {"model_id": model["id"], "prompt": "cafe, sitting", "negative": "", "batch": 1, "seed": 1, "width": 1216,
         "height": 832, "loras": [], "style": "anime", "character_ids": ids, "people": "1girl, 1boy"}
    _, _, regions, _ = images.manager._prompts(p, images.manager.plan(p), db.get_model(model["id"]))
    assert [r["name"] for r in regions] == ["Ann", "Ben"]
    job = wait_job(client, client.post("/api/images/jobs", json=p).json()["id"])
    assert job["state"] == "done", job
