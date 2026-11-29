"""Stage 4: the chat model draws pictures in any chat (Pictures switch, <picture> tags, Draw this)."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf, write_safetensors
from test_images import SDXL


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "janku-illustrious-test.safetensors", SDXL)
    write_gguf(config.LLM_DIR / "someone__Chat-GGUF" / "chat-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        chat = next(m for m in c.get("/api/models").json() if m["repo"] == "someone/Chat-GGUF")
        assert c.post(f"/api/models/{chat['id']}/load", json={"ctx": 8192}).json()["state"] == "ready"
        yield c
        c.post("/api/models/unload")
        c.post("/api/images/stop-engine")


def events(r):
    return [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]


def wait_pics(client, cid, n, timeout=40):
    deadline = time.time() + timeout
    while time.time() < deadline:
        out = client.get(f"/api/conversations/{cid}/pictures").json()
        items = out["items"]
        if len(items) >= n and all(p["state"] not in ("queued", "preparing", "running") for p in items):
            return out
        time.sleep(0.2)
    raise AssertionError(f"pictures stuck: {out}")


def test_parse_tags():
    from burrow import pictures
    t = 'Hi\n<picture who="Mika, Daichi" shape=wide>2 people,  cafe\n counter</picture> x <picture>a &amp; b</picture>'
    assert pictures.parse(t) == [{"prompt": "2 people, cafe counter", "who": "Mika, Daichi", "shape": "wide"},
                                 {"prompt": "a & b", "who": "", "shape": ""}]
    assert pictures.parse("<think><picture>no</picture></think>none") == []
    assert pictures.strip_tags(t).startswith("Hi")


def test_plain_chat_draws_pictures(client):
    mika = client.post("/api/characters", json={"name": "Mika", "look": "young woman, long wavy pink hair, green eyes"}).json()
    conv = client.post("/api/conversations", json={}).json()  # a basic chat: no project, no character
    info = client.get(f"/api/conversations/{conv['id']}/pictures").json()
    assert info["on"] and info["model"]["name"]  # on by default once an image model is installed

    # the model is told it can draw (and how), in a normal chat
    from burrow import context as ctxm, db
    system = ctxm.compose_system(db.get_conversation(conv["id"]), None)
    assert "image generator is connected" in system and "<picture who=" in system and "Danbooru" in system

    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Show me Mika at the cafe"})
    ev = events(r)
    assert ev[-1]["type"] == "done", ev
    pics = next(e for e in ev if e["type"] == "pictures")["items"]
    assert len(pics) == 2 and pics[0]["prompt"].startswith("smiling")
    out = wait_pics(client, conv["id"], 2)
    a, b = out["items"]
    assert a["state"] == "done" and a["image_ids"] and a["message_id"] == ev[-1]["message"]["id"], a
    assert (a["idx"], b["idx"]) == (0, 1)
    from burrow import db as dbm
    params = dbm.get_image(a["image_ids"][0])["params"]
    assert params["character_ids"] == [mika["id"]]  # Mika's saved look is used
    assert params["style"] == "anime" and params["width"] == 832  # Illustrious-type model: anime preset, tall
    assert "pink hair" in dbm.get_image(a["image_ids"][0])["prompt"]
    assert dbm.get_image(b["image_ids"][0])["params"]["width"] == 1216  # shape="wide"

    # Redo makes a new one from the same prompt
    old = a["image_ids"][0]
    client.post(f"/api/pictures/{a['id']}/redo")
    a2 = wait_pics(client, conv["id"], 2)["items"][0]
    assert a2["state"] == "done" and a2["image_ids"][0] != old

    # the book-page export shows the pictures; Markdown leaves the tags out
    book = client.get(f"/api/conversations/{conv['id']}/export?format=html").text
    assert f'/api/images/{a2["image_ids"][0]}/file' in book and "&lt;picture" not in book
    md = client.get(f"/api/conversations/{conv['id']}/export?format=md").text
    assert "<picture" not in md and "Here she is." in md

    # switched off: the model isn't told, and tags aren't drawn
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"pictures": False}})
    assert "<picture" not in ctxm.compose_system(db.get_conversation(conv["id"]), None)
    client.delete(f"/api/characters/{mika['id']}")


def test_draw_this_on_any_reply(client):
    conv = client.post("/api/conversations", json={}).json()
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"pictures": False}})
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "tell me a story"})
    msg = events(r)[-1]["message"]
    assert client.get(f"/api/conversations/{conv['id']}/pictures").json()["items"] == []
    pic = client.post(f"/api/conversations/{conv['id']}/messages/{msg['id']}/draw", json={}).json()
    assert pic["prompt"] == "waving, sunny park" and pic["idx"] >= 100
    out = wait_pics(client, conv["id"], 1)
    assert out["items"][0]["state"] == "done"
    # deleting the message hides its pictures
    client.delete(f"/api/conversations/{conv['id']}/messages/{msg['id']}")
    assert client.get(f"/api/conversations/{conv['id']}/pictures").json()["items"] == []


def test_no_image_model_explains(client, monkeypatch):
    from burrow import pictures
    monkeypatch.setattr(pictures, "image_models", lambda: [])
    conv = client.post("/api/conversations", json={}).json()
    from burrow import context as ctxm, db
    assert "<picture" not in ctxm.compose_system(db.get_conversation(conv["id"]), None)
    r = client.post(f"/api/conversations/{conv['id']}/messages/x/draw", json={})
    assert r.status_code == 404


def test_picture_never_unloads_chat_mid_reply(client, monkeypatch):
    """A picture that needs the chat model's VRAM waits until the reply being written is finished."""
    import asyncio
    from burrow import gpu, llm
    from burrow.vram import swapper
    monkeypatch.setattr(gpu, "status", lambda *_a, **_k: {"available": True, "total_mb": 24000, "used_mb": 19000,
                                                         "free_mb": 5000})
    monkeypatch.setattr(llm.manager, "est_mb", 18 * 1024)
    seen = []

    async def fake_unload():
        seen.append(llm.manager.active)
        return {}
    monkeypatch.setattr(llm.manager, "unload", fake_unload)

    async def run():
        llm.manager.active += 1  # a reply is streaming
        task = asyncio.create_task(swapper.make_room_for_image(9000, 6000, "JANKU"))
        await asyncio.sleep(0.6)
        assert not task.done() and not seen  # still waiting, chat model untouched
        llm.manager.active -= 1
        return await asyncio.wait_for(task, 5)
    out = asyncio.run(run())
    assert seen == [0] and out["swapped"]
    swapper.swapped_out = None
    swapper.done()


def test_regenerate_cancels_and_stopped_tags_can_be_drawn(client):
    from burrow import pictures, images
    conv = client.post("/api/conversations", json={}).json()
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"pictures": False}})
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "tell me a story"})
    msg = events(r)[-1]["message"]
    # a reply whose tag was never drawn (Pictures off / stopped): "Draw it" starts exactly that tag
    client.patch(f"/api/conversations/{conv['id']}/messages/{msg['id']}",
                 json={"content": "A storm.\n<picture>storm, lighthouse, night</picture>"})
    pic = client.post(f"/api/conversations/{conv['id']}/messages/{msg['id']}/draw", json={"index": 0}).json()
    assert pic["idx"] == 0 and pic["prompt"] == "storm, lighthouse, night"
    assert client.post(f"/api/conversations/{conv['id']}/messages/{msg['id']}/draw", json={"index": 0}).status_code == 400
    done = wait_pics(client, conv["id"], 1)["items"][0]
    assert done["state"] == "done"
    # deleted from the gallery: the chat says so instead of showing a broken picture
    client.delete(f"/api/images/{done['image_ids'][0]}")
    gone = client.get(f"/api/conversations/{conv['id']}/pictures").json()["items"][0]
    assert gone["state"] == "error" and "deleted" in gone["error"]
    # regenerating puts the old reply (and its pictures) aside; deleting the chat forgets them
    client.post(f"/api/conversations/{conv['id']}/chat", json={"regenerate": True})
    assert client.get(f"/api/conversations/{conv['id']}/pictures").json()["items"] == []
    assert len([p for p in pictures.list_for(conv["id"])]) == 0
    client.delete(f"/api/conversations/{conv['id']}")
    from burrow import db
    with db.tx() as conn:
        assert conn.execute("SELECT COUNT(*) FROM message_pictures WHERE conversation_id = ?", (conv["id"],)).fetchone()[0] == 0
    assert images.manager is not None


def test_only_when_asked(client):
    from burrow import context as ctxm, db
    conv = client.post("/api/conversations", json={}).json()
    assert client.get(f"/api/conversations/{conv['id']}/pictures").json()["own"] is True
    assert "on your own at a big visual moment" in ctxm.compose_system(db.get_conversation(conv["id"]), None)
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"pictures_auto": False}})
    system = ctxm.compose_system(db.get_conversation(conv["id"]), None)
    assert "never add them on your own" in system and "big visual moment" not in system


def test_who_matching(client):
    from burrow import pictures
    a = client.post("/api/characters", json={"name": "Dark Lord Vex", "look": "man, black armor"}).json()
    b = client.post("/api/characters", json={"name": "Mika Tanaka", "look": "woman, pink hair"}).json()
    conv = {"id": "x", "settings": {}}
    assert pictures.resolve_who(conv, "Mika") == [b["id"]]
    assert pictures.resolve_who(conv, "Mika Tanaka and Dark Lord Vex") == [b["id"], a["id"]]
    assert pictures.resolve_who(conv, "Dark Elf") == []
    for c in (a, b):
        client.delete(f"/api/characters/{c['id']}")
