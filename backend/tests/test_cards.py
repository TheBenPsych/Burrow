import base64
import json
import struct
import zlib

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Cards-GGUF" / "cards-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def _png_with(chunks: dict[str, str]) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    ihdr = struct.pack(">IIBBBBB", 2, 3, 8, 2, 0, 0, 0)
    out = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
    for k, v in chunks.items():
        out += chunk(b"tEXt", k.encode() + b"\0" + v.encode())
    return out + chunk(b"IDAT", zlib.compress(b"\0" * 20)) + chunk(b"IEND", b"")


V2 = {"spec": "chara_card_v2", "spec_version": "2.0", "data": {
    "name": "Seraphina", "description": "{{char}} is a forest guardian with pink hair.",
    "personality": "kind, protective", "scenario": "{{user}} wakes in her glade.",
    "first_mes": "You're awake, {{user}}.", "mes_example": "<START>\n{{char}}: Rest now.",
    "creator_notes": "A gentle healer.", "system_prompt": "", "post_history_instructions": "",
    "character_book": {"entries": [{"keys": ["glade", "forest"], "content": "The glade is warded.", "enabled": True}]}}}


def test_import_png_card_keeps_art_and_lore(client):
    png = _png_with({"chara": base64.b64encode(json.dumps(V2).encode()).decode()})
    r = client.post("/api/characters/import", json={"filename": "sera.png", "data": base64.b64encode(png).decode()})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["name"] == "Seraphina" and c["greeting"] == "You're awake, the user."
    assert "Seraphina is a forest guardian" in c["system_prompt"] and "# Personality\nkind" in c["system_prompt"]
    assert c["description"] == "A gentle healer."
    assert c["lore"] == [{"title": "glade, forest", "keys": ["glade", "forest"], "content": "The glade is warded."}]
    assert c["portrait"]
    assert client.get(f"/api/characters/{c['id']}/portrait").content == png


def test_import_json_v1_and_bad_file(client):
    v1 = {"name": "Rex", "description": "A dog.", "first_mes": "Woof."}
    r = client.post("/api/characters/import", json={"data": base64.b64encode(json.dumps(v1).encode()).decode()})
    assert r.json()["name"] == "Rex" and r.json()["portrait"] == ""
    bad = client.post("/api/characters/import", json={"data": base64.b64encode(b"hello").decode()})
    assert bad.status_code == 400 and "no character card" in bad.json()["detail"]
    nocard = client.post("/api/characters/import", json={"data": base64.b64encode(_png_with({})).decode()})
    assert nocard.status_code == 400


def test_parse_card_reply_handles_fences_and_braces():
    from burrow.cards import parse_card_reply
    c = parse_card_reply('Here: {"name": "A {b}", "look": "red hair", "greeting": "hi"} done')
    assert c["name"] == "A {b}" and c["look"] == "adult, red hair" and c["avatar"] == "🙂"
    with pytest.raises(Exception):
        parse_card_reply("no json here")


def test_generate_needs_model_then_works(client):
    from burrow import db
    client.post("/api/models/unload")
    db.set_setting("last_model", None)  # never loaded a chat model: nothing to bring back
    r = client.post("/api/characters/generate", json={"idea": "a grumpy elf blacksmith"})
    assert r.status_code == 409 and r.json()["code"] == "not_loaded"
    mid = next(m["id"] for m in client.get("/api/models").json() if "Cards" in m["repo"])
    r = client.post(f"/api/models/{mid}/load", json={"ctx": 4096}); assert r.status_code == 200, r.text
    card = client.post("/api/characters/generate", json={"idea": "a grumpy elf blacksmith"}).json()
    assert card["name"] == "Brakka" and card["look"].startswith("adult, elf")
    client.post("/api/models/unload")
    # Used one before: the helper brings it back by itself instead of saying "load a chat model first".
    card = client.post("/api/characters/generate", json={"idea": "a grumpy elf blacksmith"})
    assert card.status_code == 200 and client.get("/api/system").json()["llm"]["model_id"] == mid
    client.post("/api/models/unload")


def test_lock_look_and_lora_reuse(client):
    from burrow import cards, db
    lora = {"id": "lora__x", "kind": "lora", "repo": "x", "name": "Daichi", "files": ["d.safetensors"], "size_bytes": 1}
    db.upsert_model(lora)
    img = db.add_image("nope.png", 64, 64, "p", {"model_id": "ckpt__y", "style": "anime", "seed": 42, "width": 832,
                                                "height": 1216, "user_negative": "bad hands",
                                                "loras": [{"id": "lora__x", "name": "Daichi", "strength": 0.6}]})
    ch = client.post("/api/characters", json={"name": "Daichi", "look": "adult, man"}).json()
    locked = client.post(f"/api/characters/{ch['id']}/lock-look", json={"image_id": img["id"]}).json()
    r = locked["look_recipe"]
    assert r["seed"] == 42 and r["negative"] == "bad hands" and r["loras"] == [{"id": "lora__x", "strength": 0.6}]
    assert locked["portrait"] == img["id"]
    # editing the character keeps the locked look
    client.put(f"/api/characters/{ch['id']}", json={"name": "Daichi", "look": "adult, man, glasses"})
    assert db.get_character(ch["id"])["look_recipe"]["seed"] == 42
    job = cards.apply_locked_looks({"character_ids": [ch["id"]], "loras": []})
    assert job["loras"] == [{"id": "lora__x", "strength": 0.6, "enabled": True}]
    assert cards.apply_locked_looks({"character_ids": [ch["id"]], "loras": [{"id": "lora__x", "strength": 1}]})["loras"] == [
        {"id": "lora__x", "strength": 1}]
    db.upsert_model({"id": "ckpt__y", "kind": "checkpoint", "repo": "y", "name": "Y", "files": ["y.safetensors"], "size_bytes": 1})
    p = cards.picture_params(db.get_character(ch["id"]), cards.PictureIn())
    assert p["seed"] == 42 and p["width"] == 832 and p["style"] == "anime" and p["character_ids"] == [ch["id"]]
    assert cards.picture_params(db.get_character(ch["id"]), cards.PictureIn(prompt="cooking"))["seed"] == -1
    assert client.delete(f"/api/characters/{ch['id']}/lock-look").json()["look_recipe"] == {}


def test_director_note_goes_last(client):
    from burrow import context, db
    conv = client.post("/api/conversations", json={}).json()
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"director_note": "Bring in a storm."}})
    sys = context.compose_system(db.get_conversation(conv["id"]), None)
    assert sys.rstrip().endswith("Bring in a storm.") and "Director's note" in sys
