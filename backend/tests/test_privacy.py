"""Batch 5: backup and restore, PIN lock and blur, phone access, Copy for Claude."""

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c
        # never leave a PIN behind for other test modules
        from burrow import db
        for k in ("pin_hash", "pin_salt"):
            db.set_setting(k, "")
        db.set_setting("pin_sessions", {})
        db.set_setting("phone_access", False)


def test_pin_lock_flow(client):
    from burrow import lock
    assert client.get("/api/lock/status").json() == {"pin_set": False, "unlocked": True, "blur": False, "wait_s": 0}
    assert client.put("/api/lock/pin", json={"pin": "12a"}).status_code == 400
    r = client.put("/api/lock/pin", json={"pin": "4821"})
    assert r.status_code == 200 and r.json()["pin_set"] is True
    assert client.get("/api/characters").status_code == 200  # this browser got a session cookie
    other = TestClient(client.app)  # another device: no cookie
    r = other.get("/api/characters")
    assert r.status_code == 401 and r.json()["code"] == "locked"
    assert other.get("/api/health").status_code == 200
    assert other.get("/api/lock/status").json()["unlocked"] is False
    assert other.post("/api/lock/unlock", json={"pin": "0000"}).status_code == 403
    assert other.post("/api/lock/unlock", json={"pin": "4821"}).status_code == 200
    assert other.get("/api/characters").status_code == 200
    # lock now signs only that device out
    other.post("/api/lock/lock")
    assert other.get("/api/characters").status_code == 401
    assert client.get("/api/characters").status_code == 200
    # wrong guesses slow down
    lock._fails.update(count=0, until=0.0)
    for _ in range(lock.FREE_TRIES):
        other.post("/api/lock/unlock", json={"pin": "9999"})
    assert other.post("/api/lock/unlock", json={"pin": "4821"}).status_code == 429
    lock._fails.update(count=0, until=0.0)
    # changing or removing needs the current PIN
    assert client.put("/api/lock/pin", json={"pin": "", "current": "1111"}).status_code == 403
    assert client.put("/api/lock/pin", json={"pin": "", "current": "4821"}).json()["pin_set"] is False
    assert other.get("/api/characters").status_code == 200


def test_blur_setting(client):
    assert client.put("/api/lock/blur", json={"blur": True}).json() == {"blur": True}
    assert client.get("/api/lock/status").json()["blur"] is True
    client.put("/api/lock/blur", json={"blur": False})


def test_phone_access_needs_pin_and_docker(client):
    r = client.put("/api/phone", json={"on": True})
    assert r.status_code == 400 and "PIN" in r.json()["detail"]
    client.put("/api/lock/pin", json={"pin": "2468"})
    r = client.put("/api/phone", json={"on": True})
    assert r.status_code == 400 and "Docker" in r.json()["detail"]  # tests don't run in Burrow's Docker setup
    st = client.get("/api/phone").json()
    assert st["available"] is False and st["on"] is False and st["pin_set"] is True
    client.put("/api/lock/pin", json={"pin": "", "current": "2468"})


def test_phone_access_blocks_removing_pin(client):
    from burrow import db
    client.put("/api/lock/pin", json={"pin": "1357"})
    db.set_setting("phone_access", True)
    r = client.put("/api/lock/pin", json={"pin": "", "current": "1357"})
    assert r.status_code == 400 and "phone" in r.json()["detail"]
    db.set_setting("phone_access", False)
    client.put("/api/lock/pin", json={"pin": "", "current": "1357"})


def test_backup_and_restore_round_trip(client):
    from burrow import config, db
    ch = client.post("/api/characters", json={"name": "Backup Bea", "system_prompt": "x"}).json()
    pic = config.GALLERY_DIR / "backup-test.png"
    pic.parent.mkdir(parents=True, exist_ok=True)
    pic.write_bytes(b"\x89PNG fake")
    db.upsert_model({"id": "here__only", "kind": "llm", "repo": "here", "name": "Here only", "files": ["h.gguf"],
                     "size_bytes": 1})
    est = client.get("/api/backup/estimate").json()
    assert est["with_pictures"]["pictures"] >= 1
    r = client.get("/api/backup")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    data = r.content
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        assert "manifest.json" in names and "burrow.db" in names and "images/backup-test.png" in names
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["version"] == config.VERSION and any(m["id"] == "here__only" for m in manifest["models"])
    # change things after the backup
    client.delete(f"/api/characters/{ch['id']}")
    pic.unlink()
    db.delete_model("here__only")
    db.upsert_model({"id": "new__model", "kind": "llm", "repo": "new", "name": "New", "files": ["n.gguf"],
                     "size_bytes": 1})
    client.put("/api/lock/pin", json={"pin": "8642"})
    r = client.post("/api/restore", content=data, headers={"content-type": "application/zip"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["pictures_added"] >= 1 and "Here only" in out["missing_models"]
    assert any(c["name"] == "Backup Bea" for c in client.get("/api/characters").json())
    assert pic.read_bytes() == b"\x89PNG fake"
    ids = {m["id"] for m in db.list_models()}
    assert "new__model" in ids and "here__only" not in ids  # the installed list belongs to this PC
    assert client.get("/api/lock/status").json()["pin_set"] is True  # the PIN set after the backup is kept
    assert (config.DATA_DIR / "backups" / out["saved_before"]).exists()
    client.put("/api/lock/pin", json={"pin": "", "current": "8642"})
    db.delete_model("new__model")


def test_restore_refuses_bad_files(client):
    assert client.post("/api/restore", content=b"not a zip").status_code == 400
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.json", "{}")
        z.writestr("burrow.db", "x")
        z.writestr("../evil.txt", "x")
    r = client.post("/api/restore", content=buf.getvalue())
    assert r.status_code == 400 and "unexpected" in r.json()["detail"]


def test_copy_for_claude_report_hides_secrets(client):
    from burrow import db
    db.set_setting("hf_token", "hf_SECRETSECRET123")
    r = client.post("/api/diagnostics", json={"error": "Load failed token=abc123 with hf_SECRETSECRET123",
                                              "where": "Models", "client_errors": ["12:00 Can't reach Burrow"]})
    text = r.json()["text"]
    assert "Burrow problem report" in text and "Version:" in text and "Page: Models" in text
    assert "SECRET" not in text and "abc123" not in text
    assert "Can't reach Burrow" in text and "## Chat engine log" in text
    db.set_setting("hf_token", "")
