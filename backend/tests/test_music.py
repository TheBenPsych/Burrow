"""v0.39.0 story music and sound effects through the fake ComfyUI."""
import time

import pytest
from fastapi.testclient import TestClient

from conftest import write_safetensors
from test_images import classes, last_prompt


def install_kit(kit):
    """Put a kit's files where Burrow looks and remember them, as a finished download would."""
    from burrow import config, db
    for k, f in kit.files.items():
        path = config.kind_dir(f["kind"]) / f["file"]
        write_safetensors(path, {"some.weight": None})
        db.upsert_model({"id": kit.model_id(k), "kind": f["kind"], "repo": f["repo"], "name": f["label"],
                         "files": [f["file"]], "size_bytes": path.stat().st_size, "file_oids": {},
                         "meta": {"kit": kit.key}})


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c
        c.post("/api/images/stop-engine")


def wait(client, jid, timeout=40):
    deadline = time.time() + timeout
    while time.time() < deadline:
        j = next((x for x in client.get("/api/music/jobs").json() if x["id"] == jid), None)
        if j and j["state"] in ("done", "error", "cancelled"):
            return j
        time.sleep(0.1)
    raise AssertionError(f"music job stuck: {j}")


def test_parse_ai_answers():
    from burrow import music
    f = music.parse_fields("TITLE: Ember Road\nSTYLE: folk, acoustic guitar, female vocal\nBPM: 96 bpm\nKEY: f# min\n"
                           "LYRICS:\n[Verse]\nWalking the ember road\n\n[Chorus]\nHome, home")
    assert f["TITLE"] == "Ember Road" and f["STYLE"].startswith("folk")
    assert f["LYRICS"].startswith("[Verse]") and "[Chorus]" in f["LYRICS"]
    assert music._int(f["BPM"], 60, 180, 100) == 96 and music._key(f["KEY"]) == "F# minor"
    assert music._key("") == "C major" and music._key("Bb major") == "Bb major"


def test_not_installed(client, monkeypatch):
    from burrow import downloads
    st = client.get("/api/music/status").json()["kits"]
    assert not st["music"]["ready"] and not st["sfx"]["ready"] and "MIT" in st["music"]["licence"]
    r = client.post("/api/music/make", json={"kind": "music", "tags": "jazz", "ai_writes": False})
    assert r.status_code == 409 and "isn't installed" in r.json()["detail"]
    seen = []
    monkeypatch.setattr(downloads.manager, "start_image", lambda **kw: seen.append(kw) or kw)
    client.post("/api/music/install/sfx")
    assert len(seen) == 2 and all(s["meta"]["kit"] == "sfx" for s in seen)
    assert {s["kind_hint"] for s in seen} == {"checkpoint", "text_encoder"}


def test_song_and_sound_effect(client):
    from burrow import music
    install_kit(music.SONG)
    install_kit(music.SFX)
    names = {m["files"][0] for m in client.get("/api/image-models").json()}
    assert not names & {"ace_step_1.5_turbo_aio.safetensors", "stable_audio_3_medium.safetensors"}
    c = client.post("/api/conversations", json={}).json()

    j = client.post("/api/music/make", json={"kind": "music", "tags": "orchestral, strings, epic", "ai_writes": False,
                                             "seconds": 45, "seed": 5, "conversation_id": c["id"]}).json()
    j = wait(client, j["id"])
    assert j["state"] == "done", j
    p = last_prompt()
    cs = set(classes(p))
    assert {"TextEncodeAceStepAudio1.5", "EmptyAceStep1.5LatentAudio", "VAEDecodeAudio", "SaveAudioMP3"} <= cs
    enc = next(n for n in p.values() if n["class_type"] == "TextEncodeAceStepAudio1.5")["inputs"]
    assert enc["lyrics"] == "[Instrumental]" and enc["duration"] == 45.0 and enc["seed"] == 5
    track = j["result"]
    r = client.get(f"/api/music/tracks/{track['id']}/file")
    assert r.status_code == 200 and r.content.startswith(b"ID3")
    assert music.story_track(c["id"])["id"] == track["id"]

    j = wait(client, client.post("/api/music/make", json={"kind": "sfx", "prompt": "wooden door creaks open slowly",
                                                         "ai_writes": False, "seconds": 4}).json()["id"])
    assert j["state"] == "done", j
    p = last_prompt()
    loader = next(n for n in p.values() if n["class_type"] == "CLIPLoader")["inputs"]
    assert loader["type"] == "stable_audio"
    assert next(n for n in p.values() if n["class_type"] == "EmptyLatentAudio")["inputs"]["seconds"] == 4.0
    tracks = client.get("/api/music/tracks?kind=sfx").json()
    assert tracks[0]["title"].startswith("wooden door")
    assert client.delete(f"/api/music/tracks/{tracks[0]['id']}").json()["ok"]


def test_novel_plays_story_music(client):
    from burrow import music
    c = client.post("/api/conversations", json={}).json()
    music.AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    (music.AUDIO_DIR / "song1.mp3").write_bytes(b"ID3song")
    music.add_track("music", "Theme", "folk", "[Instrumental]", 30, "song1.mp3", c["id"], {})
    data = {"chapters": [{"conv": c["id"], "title": "One", "start": "n0"}]}
    music.add_to_novel(data)
    assert data["music"][c["id"]].startswith("data:audio/mpeg;base64,")


def test_ai_plan_for_a_song(client, monkeypatch):
    from burrow import music

    async def fake_ask(system, prompt, max_tokens=900):
        assert "Length: 60 seconds" in prompt
        return "TITLE: Rain\nSTYLE: lo-fi, piano, male vocal\nBPM: 80\nKEY: A minor\nLYRICS:\n[Verse]\nRain on glass"
    monkeypatch.setattr(music, "_ask", fake_ask)
    import asyncio
    plan = asyncio.run(music.plan_song("a sad rainy song", 60))
    assert plan["tags"].startswith("lo-fi") and plan["lyrics"].startswith("[Verse]") and plan["keyscale"] == "A minor"
    plan = asyncio.run(music.plan_song("a sad rainy song", 60, instrumental=True))
    assert plan["lyrics"] == "[Instrumental]"
