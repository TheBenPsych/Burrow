"""v0.50: a linked folder that stays up to date with sources that open at the right spot, audiobooks with chapters,
a saved listening spot and a voice per person, and a whole story shared as one file."""
import io
import os
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_linked_folder_stays_up_to_date_and_opens_at_the_spot(client, tmp_path):
    from burrow import folder
    pid = client.post("/api/projects", json={"name": "Notes"}).json()["id"]
    (tmp_path / "plan.md").write_text("# Plan\n\nIntro words about the garden.\n\n" + "Filler line.\n\n" * 200 +
                                      "The secret ruby mine is under the old mill by the river.\n\n" + "More filler.\n\n" * 50)
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.md").write_text("skip me")
    (tmp_path / "pic.png").write_bytes(b"\x89PNG")
    assert client.put(f"/api/projects/{pid}/folder/link", json={"path": "relative/path"}).status_code == 400
    r = client.put(f"/api/projects/{pid}/folder/link", json={"path": str(tmp_path)}).json()
    assert r["added"] == 1 and r["removed"] == 0
    got = client.get(f"/api/projects/{pid}/folder").json()
    assert got["linked"] == str(tmp_path) and [f["path"] for f in got["files"]] == ["plan.md"]
    # nothing changed: nothing read again
    assert client.post(f"/api/projects/{pid}/folder/sync").json()["changed"] == 0
    # a new file, a changed file and a deleted file
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "cast.txt").write_text("Mara is the miner.")
    p = tmp_path / "plan.md"
    p.write_text(p.read_text() + "\n\nNew ending.")
    os.utime(p, (time.time() + 5, time.time() + 5))
    r = client.post(f"/api/projects/{pid}/folder/sync").json()
    assert r["added"] == 1 and r["changed"] == 1
    (tmp_path / "sub" / "cast.txt").unlink()
    assert client.post(f"/api/projects/{pid}/folder/sync").json()["removed"] == 1
    # the chat looks for changes by itself before it searches (once it's been a while)
    (tmp_path / "late.txt").write_text("A late note about dragons.")
    folder._last_sync[pid] = 0
    import asyncio
    assert asyncio.run(folder.maybe_sync(pid))["added"] == 1
    assert asyncio.run(folder.maybe_sync(pid)) is None  # just looked
    # open a source at the part the answer used (by name only, as the AI often writes it)
    o = client.get(f"/api/projects/{pid}/folder/open", params={"path": "plan.md", "near": "The ruby mine is under the mill (from plan.md)"}).json()
    assert o["path"] == "plan.md" and o["on_disk"] and "ruby mine" in o["text"][o["start"]:o["end"]]
    assert o["start"] > 1000
    assert client.get(f"/api/projects/{pid}/folder/open", params={"path": "nope.md"}).status_code == 404
    assert client.post(f"/api/projects/{pid}/folder/unlink").json()["ok"]
    assert client.get(f"/api/projects/{pid}/folder").json()["linked"] == ""


def test_speakers_and_chapters():
    from burrow import voice_plus as v
    segs = v.speakers_in('Rain fell. "Come here," Mara said. Tom shook his head. "No." "Why?" asked Mara.', ["Mara", "Tom"])
    assert ("Mara", "Come here,") in segs and ("Tom", "No.") in segs and ("Mara", "Why?") in segs
    assert v.speakers_in('"Hello," someone said.', ["Mara"]) == [(None, "Hello,"), (None, "someone said.")] or \
        all(w is None for w, _ in v.speakers_in('"Hello," someone said.', ["Mara"]))
    ch = v._split_chapters("Chapter 1\n\nOne.\n\nChapter 2: Home\n\nTwo.")
    assert [c[0] for c in ch] == ["Chapter 1", "Chapter 2: Home"]
    assert v._split_chapters("Just one text.")[0][0] == ""


def test_audiobook_chapters_voices_and_where_you_stopped(client, monkeypatch):
    import numpy as np

    from burrow import db, voice, voice_plus
    said = []

    class K:
        def create(self, text, voice, speed, lang):
            said.append((voice, text))
            return np.zeros(2400, dtype="float32"), 24000
    monkeypatch.setattr(voice, "_kokoro", lambda: K())
    monkeypatch.setattr(voice, "installed", lambda part: True)
    mara = client.post("/api/characters", json={"name": "Mara"}).json()
    tom = client.post("/api/characters", json={"name": "Tom"}).json()
    pid = client.post("/api/projects", json={"name": "Road", "character_ids": [mara["id"], tom["id"]]}).json()["id"]
    for i, text in enumerate(['"Come on," Mara said.', '"Wait," said Tom.']):
        c = client.post("/api/conversations", json={"title": f"Day {i + 1}", "project_id": pid}).json()
        db.update_conversation(c["id"], {"settings": {"group": [mara["id"], tom["id"]]}})
        db.add_message(c["id"], "user", "go")
        db.add_message(c["id"], "assistant", text)
    b = client.post("/api/audiobooks", json={"kind": "projects", "id": pid, "voices": True}).json()
    deadline = time.time() + 20
    while b["state"] == "working" and time.time() < deadline:
        time.sleep(0.1)
        b = client.get(f"/api/audiobooks/{b['id']}").json()
    assert b["state"] == "done", b
    assert [c["title"] for c in b["chapters"]] == ["Day 1", "Day 2"] and b["chapters"][1]["at"] > 0
    assert set(b["voices"]) == {"Mara", "Tom"} and b["voices"]["Mara"] != b["voices"]["Tom"]
    by = {t: v_ for v_, t in said}
    assert by["Come on,"] == b["voices"]["Mara"] and by["Wait,"] == b["voices"]["Tom"]
    assert client.put(f"/api/audiobooks/{b['id']}/position", json={"seconds": 42.5}).json()["position"] == 42.5
    # after a restart it's still there, with where you stopped
    voice_plus.books.pop(b["id"])
    again = next(x for x in client.get("/api/audiobooks").json() if x["id"] == b["id"])
    assert again["position"] == 42.5 and again["chapters"]
    assert client.delete(f"/api/audiobooks/{b['id']}").json()["ok"]
    assert all(x["id"] != b["id"] for x in client.get("/api/audiobooks").json())


def test_whole_story_in_one_file(client):
    from PIL import Image

    from burrow import config, db, pictures
    hero = client.post("/api/characters", json={"name": "Story Hero", "description": "brave"}).json()
    proj = client.post("/api/projects", json={"name": "Shared tale", "character_ids": [hero["id"]]}).json()
    db.add_note(proj["id"], "The town", "A town by the sea.", True, "town, sea")
    c = client.post("/api/conversations", json={"title": "Chapter one", "project_id": proj["id"], "character_id": hero["id"]}).json()
    db.add_message(c["id"], "user", "Begin")
    m = db.add_message(c["id"], "assistant", 'They set out.\n\n<picture who="Story Hero">walking</picture>\n\nThe end.')
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 48), (10, 120, 200)).save(config.GALLERY_DIR / "storytest.png")
    img = db.add_image("storytest.png", 32, 48, "walking", {})
    rec = pictures._add(c["id"], m["id"], 0, "walking", "Story Hero")
    pictures._update(rec["id"], state="done", image_ids=[img["id"]])
    info = client.get(f"/api/projects/{proj['id']}/storypack").json()
    assert info["chats"] == 1 and info["pictures"] == 1 and info["notes"] == 1 and info["characters"] == ["Story Hero"]
    r = client.get(f"/api/projects/{proj['id']}/storypack/file")
    assert r.status_code == 200 and ".burrowstory" in r.headers["content-disposition"]
    import zipfile
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert {"story.json", "story.md", "characters/c1.burrowchar"} <= set(names) and any(n.startswith("pictures/") for n in names)
    out = client.post("/api/storypack", content=r.content).json()
    assert out["chats"] == 1 and out["characters"] == 1 and out["pictures"] == 1
    np_ = out["project"]
    assert np_["id"] != proj["id"] and np_["name"] == "Shared tale" and np_["notes"][0]["keys"]
    new_hero = db.get_character(np_["character_ids"][0])
    assert new_hero["name"] == "Story Hero (shared)" and new_hero["description"] == "brave"
    conv = db.list_conversations(np_["id"])[0]
    assert conv["character_id"] == new_hero["id"]
    msgs = db.list_messages(conv["id"])
    assert [x["role"] for x in msgs] == ["user", "assistant"]
    pics = pictures.list_for(conv["id"])
    assert pics[0]["state"] == "done" and db.get_image(pics[0]["image_ids"][0])["width"] == 32
    assert client.post("/api/storypack", content=b"nope").status_code == 400
    # one chat works too
    assert client.get(f"/api/conversations/{c['id']}/storypack/file").status_code == 200
