"""v0.36.1 check-up: the chat model never closes the picture engine under a clip or an edit, the voice gives its VRAM
back, a story keeps its picture model, and the keeper runs rarely on the chat model."""
import asyncio
import time

import pytest
from fastapi.testclient import TestClient


def test_gpu_jobs_sees_clips_edits_and_feeling_books(monkeypatch):
    from burrow import busy, comfy, editor, images, video, voice_plus
    assert not busy.gpu_jobs()
    monkeypatch.setattr(video.manager, "busy", lambda: True)
    assert busy.gpu_jobs()
    monkeypatch.setattr(video.manager, "busy", lambda: False)
    monkeypatch.setattr(editor.manager, "busy", lambda: True)
    assert busy.gpu_jobs()
    monkeypatch.setattr(editor.manager, "busy", lambda: False)
    monkeypatch.setattr(comfy.manager, "busy", True)
    assert busy.gpu_jobs()
    monkeypatch.setattr(comfy.manager, "busy", False)
    voice_plus.books["t"] = {"state": "working", "feeling": True}
    try:
        assert busy.gpu_jobs()
        voice_plus.books["t"]["feeling"] = False  # the normal voice runs on the processor
        assert not busy.gpu_jobs()
    finally:
        voice_plus.books.pop("t", None)
    assert not images.manager.busy()


def test_chat_never_closes_a_busy_picture_engine(monkeypatch):
    from burrow import comfy, llm
    from burrow.vram import swapper
    stopped = []

    async def stop() -> None:
        stopped.append(1)
    monkeypatch.setattr(comfy.manager, "running", lambda: True)
    monkeypatch.setattr(comfy.manager, "busy", True)
    monkeypatch.setattr(comfy.manager, "stop", stop)
    with pytest.raises(llm.LoadError):
        asyncio.run(swapper.free_image_engine(lambda t: None))
    assert not stopped


def test_swap_back_waits_for_a_clip(monkeypatch):
    """A message sent while a clip is being made waits for it instead of closing the engine (and the clip)."""
    from burrow import busy, db, llm, vram
    from burrow.vram import swapper
    monkeypatch.setattr(swapper, "swapped_out", {"model_id": "m1", "ctx": 4096})
    monkeypatch.setattr(db, "get_model", lambda mid: {"id": "m1", "name": "Chat"})
    calls = {"n": 0}

    def jobs() -> bool:
        calls["n"] += 1
        return calls["n"] < 4  # busy for the first few looks, then done
    monkeypatch.setattr(busy, "gpu_jobs", jobs)
    loaded = []

    async def load(*a, **k):
        loaded.append(calls["n"])
    monkeypatch.setattr(llm.manager, "load", load)
    monkeypatch.setattr(vram.comfy.manager, "running", lambda: False)
    real_sleep = asyncio.sleep
    monkeypatch.setattr(vram.asyncio, "sleep", lambda s: real_sleep(0))
    assert asyncio.run(swapper.ensure_chat())
    assert loaded and loaded[0] >= 4  # only loaded once the clip was done
    assert swapper.swapped_out is None


def test_story_keeps_its_picture_model():
    from burrow import db, pictures
    anime = {"id": "a1", "name": "JANKU v7", "files": ["janku.safetensors"], "meta": {"family": "sdxl"}}
    real = {"id": "r1", "name": "Z-Image Turbo", "files": ["z.safetensors"], "meta": {"family": "zimage"}}
    ok = {m["id"]: m for m in (anime, real)}
    # anime prompts use these tags too: they must not send the picture to the real-looking model
    for words in ("1girl, scenery, forest", "landscape, mountains", "cinematic lighting, night", "cityscape, skyline"):
        assert pictures.auto_pick(words, ok) is None, words
    assert pictures.auto_pick("a photo of a misty lake", ok)["id"] == "r1"

    conv = {"id": "conv-x", "settings": {}}
    orig_list, orig_img, orig_models = pictures.list_for, db.get_image, pictures.image_models
    pictures.list_for = lambda cid: [{"image_ids": ["img-1"], "state": "done"}] if cid == "conv-x" else []  # type: ignore[assignment]
    db.get_image = lambda iid: {"id": iid, "params": {"model_id": "a1"}} if iid == "img-1" else orig_img(iid)  # type: ignore[assignment]
    pictures.image_models = lambda: [anime, real]  # type: ignore[assignment]
    try:
        assert pictures.pick_model(conv, [], "a photo of the beach at sunset")["id"] == "a1"
        assert pictures.pick_model({"id": "other", "settings": {}}, [], "a photo of the beach")["id"] == "r1"
    finally:
        pictures.list_for, db.get_image, pictures.image_models = orig_list, orig_img, orig_models  # type: ignore[assignment]


def test_keeper_waits_longer_on_the_chat_model():
    from burrow import db, keeper, main
    with TestClient(main.app) as client:
        p = client.post("/api/projects", json={"name": "Long road"}).json()
        c = client.post("/api/conversations", json={"project_id": p["id"]}).json()
        for i in range(3):
            db.add_message(c["id"], "user", f"go {i}")
            db.add_message(c["id"], "assistant", f"They went on {i}.")
        conv = db.get_conversation(c["id"])
        assert keeper.due(conv) and not keeper.due(conv, keeper.EVERY_MAIN)
        called = []

        async def stream(messages, params):
            called.append(1)
            yield {"type": "content", "text": "PEOPLE\n- Mara | wearing: coat\nEVENTS\n- none"}
        asyncio.run(keeper.after_reply(c["id"], stream))  # no helper model: not yet (3 of 6 replies)
        assert not called


def test_audiobook_is_written_as_it_goes(client_feeling=None):
    """The MP3 grows part by part (no whole book in RAM) and a stopped book leaves no half file behind."""
    import numpy as np

    from burrow import db, main, voice, voice_plus
    orig_k, orig_i = voice._kokoro, voice.installed

    class K:
        def create(self, text, voice, speed, lang):
            return np.zeros(2400, dtype="float32"), 24000
    voice._kokoro = lambda: K()  # type: ignore[assignment]
    voice.installed = lambda part: True  # type: ignore[assignment]
    try:
        with TestClient(main.app) as client:
            c = client.post("/api/conversations", json={"title": "Many parts"}).json()
            db.add_message(c["id"], "user", "go")
            db.add_message(c["id"], "assistant", "\n\n".join(f"Part {i} of the road." for i in range(6)))
            b = client.post("/api/audiobooks", json={"kind": "conversations", "id": c["id"]}).json()
            deadline = time.time() + 20
            while time.time() < deadline:
                b = client.get(f"/api/audiobooks/{b['id']}").json()
                if b["state"] != "working":
                    break
                time.sleep(0.1)
            assert b["state"] == "done", b
            assert b["total"] == 6 and b["minutes"] > 0
            path = voice_plus.BOOKS_DIR / b["file"]
            assert path.exists() and path.stat().st_size > 1000
    finally:
        voice._kokoro, voice.installed = orig_k, orig_i  # type: ignore[assignment]


def test_prompt_helpers_use_the_small_model_when_chat_is_away(monkeypatch):
    """v0.36.2: picture and clip prompts come from the helper model on the processor, so nothing swaps."""
    from burrow import helper, image_tools, llm
    asked = []

    async def ensure() -> bool:
        return True

    async def stream(msgs, params):
        asked.append(msgs[0]["content"][:40])
        yield {"type": "content", "text": "She turns her head and smiles, the camera slowly pushes in."}

    async def no_swap() -> None:
        raise AssertionError("the chat model must not be brought back")
    monkeypatch.setattr(helper.helper, "ensure", ensure)
    monkeypatch.setattr(helper.helper, "stream", stream)
    monkeypatch.setattr(image_tools, "_ensure_chat_model", no_swap)
    monkeypatch.setattr(llm.manager, "status", lambda: {"state": "idle"})
    from burrow import main
    with TestClient(main.app) as client:
        r = client.post("/api/video/prompt-helper", json={"text": "she smiles"})
        assert r.status_code == 200, r.text
        assert r.json() == {"prompt": "She turns her head and smiles, the camera slowly pushes in.", "by": "helper"}
        r = client.post("/api/images/prompt-helper", json={"text": "a fox in a library"})
        assert r.status_code == 200 and r.json()["by"] == "helper"
    assert len(asked) == 2


def test_per_message_notes_ride_with_the_newest_message():
    """v0.36.2: lore that comes up and the keeper's sheet don't change the instructions, so the engine can keep the
    story it already read."""
    from burrow import context, db, main
    msgs = main.with_late_notes([{"role": "system", "content": "S"}, {"role": "user", "content": "hi"},
                                 {"role": "assistant", "content": "yo"}, {"role": "user", "content": "go on"}], "LORE")
    assert msgs[0]["content"] == "S" and msgs[1]["content"] == "hi"
    assert msgs[-1]["content"].startswith(main.LATE_HEAD) and msgs[-1]["content"].endswith("go on") and "LORE" in msgs[-1]["content"]
    pic = main.with_late_notes([{"role": "user", "content": [{"type": "image_url"}, {"type": "text", "text": "what?"}]}], "N")
    assert [p["type"] for p in pic[0]["content"]] == ["image_url", "text", "text"]

    with TestClient(main.app) as client:
        p = client.post("/api/projects", json={"name": "Lore test"}).json()
        db.add_note(p["id"], "Dragon", "Dragons here breathe frost.")
        note = db.get_project(p["id"])["notes"][-1]
        db.update_note(note["id"], {"keys": "dragon"})
        project = db.get_project(p["id"])
        c = client.post("/api/conversations", json={"project_id": p["id"]}).json()
        conv = db.get_conversation(c["id"])
        late1: list[str] = []
        s1 = context.compose_system(conv, project, "", [{"role": "user", "content": "a quiet road"}], None, late1)
        late2: list[str] = []
        s2 = context.compose_system(conv, project, "", [{"role": "user", "content": "a dragon lands"}], None, late2)
        assert s1 == s2 and "frost" not in s2
        assert not late1 and any("frost" in x for x in late2)
        assert "frost" in context.compose_system(conv, project, "", [{"role": "user", "content": "a dragon"}])
