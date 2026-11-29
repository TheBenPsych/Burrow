"""Settings → Storage → Clean up: the size breakdown, safe clearing and careful item-by-item deleting."""

import json
import os
import time

import httpx
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


@pytest.fixture()
def fake_docker(monkeypatch):
    """A pretend Docker: the running Burrow, the version before the last update, someone else's image, build cache."""
    from burrow import cleanup
    calls: list[str] = []
    state = {"previous": True, "cache": True}

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(f"{req.method} {req.url.path}?{req.url.query.decode()}")
        if req.url.path == "/containers/burrow/json":
            return httpx.Response(200, json={"Image": "sha256:current"})
        if req.url.path == "/system/df":
            imgs = [
                {"Id": "sha256:current", "Labels": {"burrow.app": "1"}, "Size": 30 * 10**9, "SharedSize": 0,
                 "Containers": 1, "RepoTags": ["burrow-app:local"]},
                {"Id": "sha256:other", "Labels": {}, "Size": 5 * 10**9, "SharedSize": 0, "Containers": 0,
                 "RepoTags": ["someone/else:latest"]},
            ]
            if state["previous"]:
                imgs.append({"Id": "sha256:prev", "Labels": {"burrow.app": "1"}, "Size": 30 * 10**9,
                             "SharedSize": 26 * 10**9, "Containers": 0, "RepoTags": ["burrow-app:previous"]})
            cache = [{"ID": "a", "Size": 7 * 10**9, "InUse": False}, {"ID": "b", "Size": 10**9, "InUse": True}]
            return httpx.Response(200, json={"Images": imgs, "BuildCache": cache if state["cache"] else []})
        if req.method == "DELETE" and req.url.path == "/images/sha256:prev":
            state["previous"] = False
            return httpx.Response(200, json=[{"Untagged": "burrow-app:previous"}])
        if req.url.path == "/build/prune":
            state["cache"] = False
            return httpx.Response(200, json={"SpaceReclaimed": 7 * 10**9})
        return httpx.Response(404, json={"message": "no"})

    monkeypatch.setattr(cleanup, "docker_transport", httpx.MockTransport(handler))
    return calls


def _pic(name: str, params: dict | None = None) -> dict:
    from burrow import config, db
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    (config.GALLERY_DIR / name).write_bytes(b"\x89PNG " + b"x" * 1000)
    return db.add_image(name, 64, 64, f"cleanup test {name}", params or {"seed": 1})


def test_breakdown_counts_docker_and_never_counts_other_peoples_images(client, fake_docker, tmp_path, monkeypatch):
    monkeypatch.setenv("BURROW_CACHE_DIRS", str(tmp_path / "cache"))
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "kernel.bin").write_bytes(b"k" * 5000)
    r = client.get("/api/storage/breakdown").json()
    safe = {s["key"]: s for s in r["safe"]}
    assert safe["build_cache"]["bytes"] == 7 * 10**9  # in-use cache isn't counted
    assert safe["old_versions"]["bytes"] == 4 * 10**9  # only the part not shared with the running version
    assert safe["caches"]["bytes"] == 5000
    groups = {g["key"]: g for g in r["groups"]}
    assert groups["app"]["bytes"] == 30 * 10**9
    assert r["total_bytes"] >= 30 * 10**9 + 11 * 10**9
    assert r["docker"]["available"] is True


def test_clean_safe_clears_leftovers_only(client, fake_docker, tmp_path, monkeypatch):
    from burrow import config
    monkeypatch.setenv("BURROW_CACHE_DIRS", str(tmp_path / "cache2"))
    (tmp_path / "cache2").mkdir()
    (tmp_path / "cache2" / "c.bin").write_bytes(b"c" * 100)
    temp = config.COMFY_WORK_DIR / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    (temp / "scratch.png").write_bytes(b"t" * 300)
    out = config.COMFY_WORK_DIR / "output"
    out.mkdir(parents=True, exist_ok=True)
    fresh, old = out / "fresh.png", out / "old.png"
    fresh.write_bytes(b"f")
    old.write_bytes(b"o" * 50)
    os.utime(old, (time.time() - 7200, time.time() - 7200))
    part = config.LLM_DIR / "gone__Model" / "model.gguf.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"p" * 200)
    keep = _pic("cleanup-keep.png")

    assert client.post("/api/storage/clean-safe", json={"keys": ["explode"]}).status_code == 400
    r = client.post("/api/storage/clean-safe", json={"keys": list(
        ["build_cache", "old_versions", "leftovers", "engine_temp", "caches"])}).json()
    assert r["problems"] == []
    assert r["freed"]["build_cache"] == 7 * 10**9 and r["freed"]["old_versions"] == 4 * 10**9
    assert r["freed"]["caches"] == 100 and r["freed"]["leftovers"] >= 200
    assert not part.exists() and not (temp / "scratch.png").exists() and not old.exists()
    assert fresh.exists()  # might belong to a picture that's being saved
    assert not any("sha256:other" in c for c in fake_docker)  # someone else's image is left alone
    assert (config.GALLERY_DIR / keep["file"]).exists()  # your pictures are never touched
    again = {s["key"]: s["bytes"] for s in client.get("/api/storage/breakdown").json()["safe"]}
    assert again["build_cache"] == 0 and again["old_versions"] == 0
    client.post("/api/storage/clean-yours", json={"image_ids": [keep["id"]], "confirm": "delete"})


def test_without_docker_the_page_still_works(client, monkeypatch):
    from burrow import cleanup, updater
    monkeypatch.setattr(cleanup, "docker_transport", None)
    monkeypatch.setattr(updater, "DOCKER_SOCK", "/nonexistent/docker.sock")
    r = client.get("/api/storage/breakdown").json()
    assert r["docker"]["available"] is False and "Docker" in r["docker"]["note"]
    assert "build_cache" not in {s["key"] for s in r["safe"]}
    r = client.post("/api/storage/clean-safe", json={"keys": ["build_cache"]}).json()
    assert r["problems"]


def test_your_things_need_a_confirm_and_locked_looks_are_kept(client):
    from burrow import config, db
    a = _pic("cleanup-a.png")
    first = _pic("cleanup-b-first.png", {"seed": 2, "superseded": True})
    b = _pic("cleanup-b.png", {"seed": 2, "before_touchup": first["id"]})
    locked = _pic("cleanup-locked.png")
    ch = client.post("/api/characters", json={"name": "Maren", "description": "", "system_prompt": "x"}).json()
    db.update_character(ch["id"], {"portrait": locked["id"], "look_recipe": {"model_id": "m1", "image_id": locked["id"]}})

    yours = client.get("/api/storage/yours").json()
    pics = {p["id"]: p for p in yours["pictures"]}
    assert pics[first["id"]]["hidden"] and pics[locked["id"]]["locked_by"] == "Maren"
    assert pics[a["id"]]["bytes"] > 1000

    ids = [a["id"], b["id"], locked["id"]]
    assert client.post("/api/storage/clean-yours", json={"image_ids": ids}).status_code == 400  # no confirm
    assert db.get_image(a["id"])
    r = client.post("/api/storage/clean-yours", json={"image_ids": ids, "confirm": "delete"}).json()
    assert r["removed"] == 2 and len(r["skipped"]) == 1 and "Maren" in r["skipped"][0]
    assert r["freed_bytes"] == 3 * 1005  # b took its hidden first drawing with it
    assert not db.get_image(a["id"]) and not db.get_image(first["id"])
    assert db.get_image(locked["id"]) and (config.GALLERY_DIR / locked["file"]).exists()
    db.update_character(ch["id"], {"portrait": "", "look_recipe": {}})
    client.post("/api/storage/clean-yours", json={"image_ids": [locked["id"]], "confirm": "delete"})


def test_backup_copies_and_voice_files_are_listed_and_deleted_by_name(client):
    from burrow import backup, voice
    backup.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    copy = backup.BACKUP_DIR / "before-restore-20261129-120000.db"
    copy.write_bytes(b"d" * 400)
    voice.TTS_DIR.mkdir(parents=True, exist_ok=True)
    (voice.TTS_DIR / "kokoro-v1.0.onnx").write_bytes(b"v" * 600)
    files = {f["key"]: f for f in client.get("/api/storage/yours").json()["files"]}
    assert files["backup:" + copy.name]["bytes"] == 400 and files["voice:tts"]["bytes"] == 600
    r = client.post("/api/storage/clean-yours", json={
        "file_keys": ["backup:" + copy.name, "voice:tts", "backup:../burrow.db"], "confirm": "delete"}).json()
    assert r["removed"] == 2 and r["freed_bytes"] == 1000
    assert not copy.exists() and not voice.TTS_DIR.exists()
    from burrow import config
    assert config.DB_PATH.exists()  # a made-up name can't reach anything else


def test_models_list_warns_about_locked_looks(client):
    from burrow import cleanup, db
    from conftest import write_gguf
    from burrow import config
    write_gguf(config.LLM_DIR / "someone__Cleanup-GGUF" / "cleanup-Q4_K_M.gguf")
    from burrow import main
    main.scan_local_models()
    m = next(m for m in client.get("/api/models").json() if "cleanup-Q4" in m["files"][0])
    ch = client.post("/api/characters", json={"name": "Daichi", "description": "", "system_prompt": "x"}).json()
    db.update_character(ch["id"], {"look_recipe": {"model_id": m["id"]}})
    row = next(x for x in cleanup.model_items() if x["id"] == m["id"])
    assert any("Daichi" in w for w in row["warnings"]) and row["group"] == "chat"
    r = client.post("/api/storage/clean-yours", json={"model_ids": [m["id"]], "confirm": "delete"}).json()
    assert r["removed"] == 1 and not db.get_model(m["id"])
    db.update_character(ch["id"], {"look_recipe": {}})
