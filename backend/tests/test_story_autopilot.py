"""v0.47.0 Stories and pictures on autopilot."""

import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def _answer(item, text):
    from burrow import inbox
    return asyncio.run(inbox.answer(item["id"], text))


def test_character_card_offer_with_undo(client):
    from burrow import db, storypilot
    conv = db.create_conversation("Sea story", None, "")
    conv = db.update_conversation(conv["id"], {"settings": {"picture_looks": {"Mira Vale": "1girl, red hair, green eyes"}}})
    items = storypilot.offer_cards(conv)
    assert [i["title"] for i in items] == ["Make a character card for Mira Vale?"]
    assert storypilot.offer_cards(conv) == []  # offered once
    done = _answer(items[0], "Make the card")
    assert "Made the card" in done["note"]
    mira = next(c for c in db.list_characters() if c["name"] == "Mira Vale")
    assert mira["look"] == "1girl, red hair, green eyes"
    act = next(x for x in client.get("/api/auto/log").json()["items"] if "Mira Vale" in x["text"])
    client.post(f"/api/auto/log/{act['id']}/undo")
    assert not db.get_character(mira["id"])


def test_lore_book_fills_itself(client, monkeypatch):
    from burrow import db, storypilot
    p = db.create_project({"name": "Isles"})
    conv = db.create_conversation("Chapter 1", None, "", "", p["id"])
    db.add_message(conv["id"], "assistant", "They sailed to Saltreach, the city of glass bells.")

    async def ask(system, user, max_tokens=400):
        assert "Saltreach" in user
        return '[{"title": "Saltreach", "content": "A city of glass bells.", "keys": "Saltreach, glass city"}]'
    monkeypatch.setattr(storypilot, "_ask", ask)
    added = asyncio.run(storypilot.fill_lore(db.get_conversation(conv["id"])))
    assert [n["title"] for n in added] == ["Saltreach"] and added[0]["keys"] == "Saltreach, glass city"
    assert asyncio.run(storypilot.fill_lore(db.get_conversation(conv["id"]))) == []  # already known
    act = next(x for x in client.get("/api/auto/log").json()["items"] if "Saltreach" in x["text"])
    client.post(f"/api/auto/log/{act['id']}/undo")
    assert not db.get_project(p["id"])["notes"]


def test_chapter_title_from_recap(monkeypatch):
    from burrow import db, storypilot

    async def ask(system, user, max_tokens=400):
        return '{"title": "The Glass Bells", "scene": "a ship at dawn below a city of glass"}'
    monkeypatch.setattr(storypilot, "_ask", ask)
    covers = []
    monkeypatch.setattr(storypilot, "start_cover", lambda conv, scene: covers.append(scene) or {"job_id": "x"})
    p = db.create_project({"name": "Isles 2"})
    old = db.create_conversation("Chapter 1", None, "", "", p["id"])
    new = db.create_conversation("Chapter 2", None, "", "", p["id"])
    out = asyncio.run(storypilot.chapter_extras(old, new, "They reached the city.", 2, False))
    assert out["title"] == "Chapter 2: The Glass Bells" and db.get_conversation(new["id"])["title"] == out["title"]
    assert covers == ["a ship at dawn below a city of glass"]
    new2 = db.create_conversation("My own title", None, "", "", p["id"])
    assert "title" not in asyncio.run(storypilot.chapter_extras(old, new2, "Recap.", 3, True))


def test_keep_writing_waits_for_you_to_be_away(client, monkeypatch):
    from burrow import autopilot, db, goals
    monkeypatch.setattr(autopilot, "away", lambda: False)
    conv = db.create_conversation("Story", None, "")
    db.add_message(conv["id"], "assistant", "The door creaked open.")
    r = client.put(f"/api/conversations/{conv['id']}/keep-writing", json={"on": True, "scenes": 2}).json()
    g = goals.get(r["goal"]["id"])
    assert g["when_away"] and "door creaked" in g["goal"] and "2 more scenes" in g["goal"]
    assert client.put(f"/api/conversations/{conv['id']}/keep-writing", json={"on": False}).json() == {"on": False}
    assert goals.get(g["id"])["state"] == "stopped"


def test_best_first_moves_broken_drawings_last(monkeypatch, tmp_path):
    from burrow import storypilot, tagger
    monkeypatch.setattr(tagger, "have_model", lambda: True)
    bad = {"a.png": {"bad hands": 0.9}, "b.png": {}, "c.png": {"extra fingers": 0.8}, "d.png": {}}
    monkeypatch.setattr(storypilot, "flaws", lambda src: bad[src.name])

    class Mgr:
        _cancel: set = set()

        def _cancelled(self, job):
            return False
    outs = [{"filename": n} for n in bad]
    job = {"id": "j", "look_scores": [1.0, 0.9, 0.8, 0.7]}
    got = asyncio.run(storypilot.best_first(Mgr(), job, {"prompt": "x"}, {"seed": 1}, outs, lambda e: None))
    assert [o["filename"] for o in got] == ["b.png", "d.png", "a.png", "c.png"]
    assert job["look_scores"] == [0.9, 0.7, 1.0, 0.8]


def test_picture_taste_is_offered_then_used(monkeypatch):
    from burrow import db, storypilot
    db.set_setting("sp_taste", {})
    db.set_setting("picture_taste_on", {})
    item = None
    for i in range(storypilot.TASTE_AT):
        liked = i % 3 != 0
        prompt = "watercolor, soft light, castle" if liked else "neon, glitch, castle"
        item = storypilot.note_picture({"prompt": prompt, "params": {}}, liked) or item
    assert item and "watercolor" in item["body"] and "neon" in item["body"]
    _answer(item, "Use it")
    p = storypilot.apply_taste({"prompt": "a dragon", "negative": ""})
    assert "watercolor" in p["prompt"] and "neon" in p["negative"]
    assert storypilot.apply_taste({"prompt": "x", "init_image": "a.png"}) == {"prompt": "x", "init_image": "a.png"}
    db.set_setting("picture_taste_on", {})


def test_writing_taste_becomes_a_style(monkeypatch):
    from burrow import styles, storypilot

    async def ask(system, user, max_tokens=400):
        return "- Short sentences.\n- Present tense, first person.\n- Little dialogue."
    monkeypatch.setattr(storypilot, "_ask", ask)
    item = asyncio.run(storypilot.offer_style("word " * 2000))
    assert "Present tense" in item["body"]
    _answer(item, "Save it")
    mine = [s for s in styles.custom() if s["name"] == "My writing"]
    assert mine and "Short sentences" in mine[0]["text"]


def test_lora_test_keeps_the_best_strength(client):
    from burrow import db, images, storypilot
    db.upsert_model({"id": "lo-1", "kind": "lora", "repo": "x/y", "name": "Look add-on", "files": ["l.safetensors"],
                     "size_bytes": 5, "file_oids": {}})
    c = db.create_character({"name": "Tess", "avatar": "🙂", "description": "", "system_prompt": "", "greeting": ""})
    db.update_character(c["id"], {"look_recipe": {"model_id": "m", "loras": [{"id": "lo-1", "strength": 1.0}]}})
    jobs = {"j1": 0.6, "j2": 0.8, "j3": 1.0}
    for jid in jobs:
        images.manager.jobs[jid] = {"id": jid, "state": "done", "images": [{"id": f"im-{jid}", "file": f"{jid}.png"}]}
    storypilot._finish_test({"character_id": c["id"], "lora_id": "lo-1", "jobs": jobs})
    r = db.get_character(c["id"])["look_recipe"]
    assert r["loras"] == [{"id": "lo-1", "strength": 0.8}]
    for jid in jobs:
        images.manager.jobs.pop(jid)
    db.delete_character(c["id"])
    db.delete_model("lo-1")


def test_settings_switches(client):
    r = client.put("/api/storypilot", json={"auto_lore": False}).json()
    assert next(s for s in r["settings"] if s["key"] == "auto_lore")["on"] is False
    client.put("/api/storypilot", json={"auto_lore": True})
