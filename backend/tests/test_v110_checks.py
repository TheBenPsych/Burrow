"""v1.1.0 (batch 27, release 1): picture test bank, the chat model checks its pictures, AI judge in the chat check."""
import asyncio
import time
from pathlib import Path


def test_scene_answer_is_read():
    from burrow import scenecheck
    assert scenecheck.parse('{"matches": true, "people": 1, "missing": []}') == {"matches": True, "missing": [], "people": 1}
    got = scenecheck.parse('<think>hm</think>Sure: {"matches": false, "people": 2, "missing": ["the red umbrella"]}')
    assert got == {"matches": False, "missing": ["the red umbrella"], "people": 2}
    assert scenecheck.parse('{"matches": true, "missing": ["a dog"]}')["matches"] is False  # missing wins
    assert scenecheck.parse("no idea") is None
    assert scenecheck.parse('{"people": 1}') is None


def _chat_picture(prompt="a dog on a beach"):
    from burrow import config, db, pictures
    conv = db.create_conversation("Scene test", None, "")
    msg = db.add_message(conv["id"], "assistant", "Here it is")
    pic = pictures._add(conv["id"], msg["id"], 0, prompt, "")
    f = config.GALLERY_DIR / f"scene-{pic['id']}.png"
    f.parent.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    Image.new("RGB", (64, 64), "white").save(f)
    img = db.add_image(f.name, 64, 64, prompt, {})
    pictures._update(pic["id"], job_id="job-" + pic["id"])
    return conv, pic, img


def test_chat_pictures_wait_for_the_check_and_redraw_once(monkeypatch):
    from burrow import images as _im
    monkeypatch.setattr(_im, "extra_draws", lambda: True)  # 2026-12-19 redraws are a switch now
    from burrow import db, helpful, llm, pictures, scenecheck
    scenecheck._pending.clear()
    conv, pic, img = _chat_picture()
    monkeypatch.setattr(scenecheck, "_kick", lambda: None)
    scenecheck.on_picture_job({"id": "job-" + pic["id"], "state": "done", "params": {}, "images": [img]})
    assert scenecheck.pending() == 1
    item = scenecheck._pending.pop(0)
    assert item["want"] == "a dog on a beach" and item["path"].endswith(img["file"])
    monkeypatch.setattr(llm, "vision_file", lambda m: Path("mmproj.gguf"))
    assert not scenecheck.wants_reader({"id": "x"})  # nothing waiting
    scenecheck._pending.append(item)
    assert scenecheck.wants_reader({"id": "x"})
    scenecheck._pending.clear()

    async def wrong(path, want):
        return {"matches": False, "missing": ["the dog"], "people": 0}

    started, notes = [], []
    monkeypatch.setattr(scenecheck, "look", wrong)
    monkeypatch.setattr(pictures, "_start", lambda p, c, *a, **k: started.append(p["prompt"]) or p)
    monkeypatch.setattr(helpful, "note_now", lambda cid, text, opts=None, kind="note": notes.append((text, opts)))
    asyncio.run(scenecheck.check_one(item))
    assert started == ["a dog on a beach, clearly showing the dog"]
    assert "drawing it once more" in notes[-1][0]
    asyncio.run(scenecheck.check_one(item))  # never redrawn twice: a button instead
    assert len(started) == 1 and notes[-1][1][0]["label"] == "Draw it again"
    db.set_setting("scene_check", False)
    try:
        scenecheck.on_picture_job({"id": "job-" + pic["id"], "state": "done", "params": {}, "images": [img]})
        assert scenecheck.pending() == 0
    finally:
        db.set_setting("scene_check", True)


def test_test_chats_are_not_scene_checked(monkeypatch):
    from burrow import db, scenecheck
    scenecheck._pending.clear()
    conv, pic, img = _chat_picture()
    db.update_conversation(conv["id"], {"settings": {"selfcheck": True}})
    monkeypatch.setattr(scenecheck, "_kick", lambda: None)
    scenecheck.on_picture_job({"id": "job-" + pic["id"], "state": "done", "params": {}, "images": [img]})
    assert scenecheck.pending() == 0


def test_picture_bank_cases_and_grades(monkeypatch):
    from burrow import picturecheck
    cases = picturecheck.bank()
    assert len(cases) >= 20 and len({c["id"] for c in cases}) == len(cases)
    without = picturecheck.cases_for(None)
    assert all(c["cat"] != "your character" for c in without)
    char = {"id": "c1", "name": "Mira"}
    mine = [c for c in picturecheck.cases_for(char) if c["cat"] == "your character"]
    assert mine and all("Mira" in c["prompt"] and c["who"] == "Mira" and c["character_id"] == "c1" for c in mine)
    two = next(c for c in cases if c["id"] == "two-01")
    assert picturecheck.want_of(two).endswith("Exactly 2 people.")
    sign = next(c for c in cases if c.get("text"))
    assert 'The word "' in picturecheck.want_of(sign)
    g = picturecheck.grade(two, {"scene": {"matches": False, "missing": ["red dress"], "people": 1},
                                 "tags": {"score": 0.8, "missing": [], "pass": 0.6}, "face": 55})
    assert g["drawn"]["ok"] and not g["scene"]["ok"] and not g["people"]["ok"] and g["tags"]["ok"] and not g["face"]["ok"]
    assert picturecheck.grade(two, {"error": "no model"}) == {"drawn": {"ok": False, "why": "no model"}}
    res = [{"id": "two-01", "model": "Z-Image", "secs": 40, "step_s": 1.4, "checks": g}]
    text = picturecheck.summary(res, time.time() - 60, "")
    assert "Burrow picture check" in text and "1.40 s per step" in text and "✗ two-01" in text


def test_picture_check_api_refuses_while_chat_check_runs():
    from fastapi.testclient import TestClient

    from burrow import main, selfcheck
    c = TestClient(main.app)
    assert c.get("/api/picturecheck").json()["running"] is False
    selfcheck.state["running"] = True
    try:
        r = c.post("/api/picturecheck/start", json={})
        assert r.status_code == 409
    finally:
        selfcheck.state["running"] = False


def test_ai_judge_reads_and_sums():
    from burrow import selfcheck
    assert selfcheck.parse_judge('{"score": 4, "why": "clear"}') == {"score": 4, "why": "clear"}
    assert selfcheck.parse_judge('<think>x</think>{"score": 9}')["score"] == 5
    assert selfcheck.parse_judge("great answer") is None
    results = [{"id": "a", "judge": {"score": 5, "why": "good"}}, {"id": "b", "judge": {"score": 2, "why": "too long"}},
               {"id": "c", "judge": None}]
    lines = selfcheck.judge_lines(results)
    assert lines[0] == "## AI judge: 3.5/5 average over 2 replies" and "- b 2/5: too long" in lines


def test_ai_judge_asks_the_chat_model(monkeypatch):
    from burrow import llm, selfcheck
    seen = {}

    async def fake(messages, params):
        seen["text"] = messages[0]["content"]
        yield {"type": "token", "text": '{"score": 3, "why": "missed the price"}'}

    monkeypatch.setattr(llm.manager, "chat_stream", fake)
    case = {"say": "How much is a PS6?", "good": "gives a price with a source"}
    got = asyncio.run(selfcheck.judge(case, {"turns": [{"reply": "About $599.", "error": ""}]}))
    assert got == {"score": 3, "why": "missed the price"}
    assert "How much is a PS6?" in seen["text"] and "A good answer: gives a price" in seen["text"]
    assert asyncio.run(selfcheck.judge(case, {"turns": [{"reply": "", "error": "timeout"}]})) is None
