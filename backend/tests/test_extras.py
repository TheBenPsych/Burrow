"""v1.1.0 Models page → Tool models: every other kind of model in one list."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_lists_every_kind(client):
    r = client.get("/api/models/extras").json()
    ids = {i["id"] for i in r["items"]}
    groups = {g["id"] for g in r["groups"]}
    assert {"video", "sound", "edit", "3d", "helpers"} <= groups
    for want in ("kit:music", "kit:sfx", "kit:talk", "kit:colorizer", "kit:figure", "kit:trellis2", "kit:scan3d",
                 "kit:fastpan2", "voice:tts", "voice:stt", "voice:feeling", "editor:qwen", "editor:ideogram",
                 "auto:tagger", "auto:cutout"):
        assert want in ids, want
    assert any(i.startswith("video:") for i in ids)
    for i in r["items"]:
        assert i["group"] in groups and i["label"] and i["page"]
        assert isinstance(i["size_mb"], int) and i["fit"]


def test_installed_kit_shows_ready(client, monkeypatch):
    from burrow import music
    # pretend its files are there (real files would make later tests think sound effects are installed)
    monkeypatch.setattr(music.SFX, "find", lambda fk: {"id": "x", "files": ["x"], "kind": "checkpoint"})
    sfx = next(i for i in client.get("/api/models/extras").json()["items"] if i["id"] == "kit:sfx")
    assert sfx["ready"] and sfx["missing_mb"] == 0


def test_install_routes(client, monkeypatch):
    from burrow import music
    called = []
    monkeypatch.setattr(music.SONG, "install", lambda: called.append("music") or [])
    assert client.post("/api/models/extras/kit:music/install").json()["ok"]
    assert called == ["music"]
    assert client.post("/api/models/extras/auto:tagger/install").status_code == 400
    assert client.post("/api/models/extras/nope:x/install").status_code == 404
