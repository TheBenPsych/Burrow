"""Privacy and security: front-door checks, headers, secrets kept out of backups and reports, safe downloads."""

import hashlib
import io
import json
import sqlite3
import struct
import zipfile
import zlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_rebinding_hosts_are_refused(client):
    from burrow import guard
    for ok in ("localhost:7700", "127.0.0.1:7700", "[::1]:7700", "192.168.1.20:7700", "bens-pc:7700", "bens-pc.local",
               "testserver", "host.docker.internal:7700", "::1"):
        assert guard.host_ok(ok), ok
    for bad in ("evil.example:7700", "attacker.com", "127.0.0.1.nip.io:7700", "localhost.evil.com"):
        assert not guard.host_ok(bad), bad
    r = client.get("/api/characters", headers={"Host": "evil.example:7700"})
    assert r.status_code == 421 and r.json()["code"] == "bad_host"
    assert client.get("/api/characters", headers={"Host": "localhost:7700"}).status_code == 200


def test_other_websites_cant_reach_the_api(client):
    r = client.get("/api/characters", headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403 and r.json()["code"] == "foreign"
    assert client.get("/api/characters", headers={"Sec-Fetch-Site": "same-site"}).status_code == 403
    assert client.get("/api/characters", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200
    assert client.get("/api/characters", headers={"Sec-Fetch-Site": "none"}).status_code == 200
    # a page on another site posting to Burrow (Origin check, kept from before)
    r = client.put("/api/lock/blur", json={"blur": True}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403


def test_safety_headers_and_no_api_map(client):
    r = client.get("/api/health")
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "connect-src 'self'" in r.headers["content-security-policy"]
    assert "frame-src 'self' blob: data:" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"
    assert "server" not in {k.lower() for k in r.headers} or "uvicorn" not in r.headers.get("server", "")
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert "openapi" not in client.get(path).text.lower()


def test_engines_inherit_no_telemetry():
    import os

    from burrow import config
    for k in ("HF_HUB_DISABLE_TELEMETRY", "DO_NOT_TRACK", "WANDB_MODE", "GRADIO_ANALYTICS_ENABLED"):
        assert os.environ.get(k) == config.NO_TELEMETRY[k]


def test_image_engine_runs_offline_without_metadata():
    from burrow import comfy
    src = open(comfy.__file__).read()
    for flag in ("--offline", "--disable-metadata", "--disable-all-custom-nodes"):
        assert flag in src


def _png(text: str = "") -> bytes:
    from burrow import pngmeta

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    idat = chunk(b"IDAT", zlib.compress(b"\0\0\0\0"))
    extra = pngmeta.text_chunk("prompt", text) if text else b""
    return pngmeta.SIG + ihdr + extra + idat + chunk(b"IEND", b"")


def test_png_text_is_stripped_on_download(client):
    from burrow import config, db, pngmeta
    data = _png('{"secret prompt": 1}')
    assert pngmeta.has_text(data) and b"secret prompt" in data
    clean = pngmeta.strip(data)
    assert b"secret prompt" not in clean and clean == _png()
    assert pngmeta.strip(b"not a png") == b"not a png"
    name = "sec-test.png"
    (config.GALLERY_DIR / name).write_bytes(data)
    im = db.add_image(name, 1, 1, "x", {})
    iid = im["id"] if isinstance(im, dict) else im
    r = client.get(f"/api/images/{iid}/file")
    assert r.status_code == 200 and b"secret prompt" not in r.content and r.content.startswith(pngmeta.SIG)
    r = client.post("/api/images/zip", json={"ids": [iid]})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert b"secret prompt" not in z.read(z.namelist()[0])


def test_backup_leaves_out_tokens_and_pin(client):
    from burrow import backup, db
    db.set_setting("hf_token", "hf_supersecrettoken123")
    db.set_setting("civitai_token", "0123456789abcdef0123456789abcdef")
    try:
        r = client.get("/api/backup?pictures=false&trained=false")
        assert r.status_code == 200
        z = zipfile.ZipFile(io.BytesIO(r.content))
        raw = z.read("burrow.db")
        assert b"hf_supersecrettoken123" not in raw and b"0123456789abcdef0123456789abcdef" not in raw
        assert "hf_token" in backup.KEEP_LOCAL and "civitai_token" in backup.KEEP_LOCAL
    finally:
        db.set_setting("hf_token", "")
        db.set_setting("civitai_token", "")


def test_report_hides_windows_user_names_and_keys():
    from burrow import diag
    text = diag.scrub(r"C:\Users\Ben\OneDrive\x.png /mnt/c/Users/ben/x key=abc Bearer abc.def "
                      "0123456789abcdef0123456789abcdef someone@example.com")
    for leak in ("Ben", "ben/", "abc.def", "0123456789abcdef0123456789abcdef", "someone@example.com", "key=abc"):
        assert leak not in text, leak


def test_download_paths_and_formats_are_checked(client):
    bad = [
        {"repo": "../etc", "key": "x", "files": ["x.gguf"]},
        {"repo": "a/b", "key": "x", "files": ["../../x.gguf"]},
        {"repo": "a/b", "key": "x", "files": ["model.bin"]},        # pickle-style formats are never downloaded
        {"repo": "a/b", "key": "x", "files": ["dir\\x.gguf"]},
        {"repo": "a/b/c", "key": "x", "files": ["x.gguf"]},
    ]
    for body in bad:
        assert client.post("/api/downloads", json=body).status_code == 400, body
    r = client.post("/api/image-downloads", json={"source": "hf", "repo": "a/b", "path": "x.ckpt"})
    assert r.status_code == 400
    r = client.post("/api/image-downloads", json={"source": "hf", "repo": "a/b", "path": "sub/../../x.safetensors"})
    assert r.status_code == 400


def test_downloads_are_checked_against_the_listed_fingerprint(tmp_path):
    from burrow import downloads
    f = tmp_path / "m.gguf"
    f.write_bytes(b"hello")
    good = hashlib.sha256(b"hello").hexdigest()
    assert downloads.hash_ok(f, good) and not downloads.hash_ok(f, "0" * 64)
    job = {"kind": "llm", "files": ["a.gguf", "b.gguf", "c.gguf"],
           "oids": {"a.gguf": good, "b.gguf": "oid-not-a-sha", "c.gguf": good.upper()}}
    assert downloads.expected_hashes(job) == [good, "", good]
    img = {"kind": "image", "items": [{"dest": "x"}], "oids": {}, "meta": {"sha256": good.upper()}}
    assert downloads.expected_hashes(img) == [good]


def test_online_checks_setting(client, monkeypatch):
    from burrow import hf, main, updater

    async def no_network(*a, **k):
        raise AssertionError("went online")
    monkeypatch.setattr(updater, "check", no_network)
    monkeypatch.setattr(hf, "repo_tree", no_network)
    assert client.get("/api/settings").json()["online_checks"] == "updates"
    assert client.get("/api/models/updates?auto=true").json() == {}  # default: model checks only when you press
    assert client.get("/api/image-models/updates?auto=true").json() == {}
    assert client.put("/api/settings", json={"online_checks": "nope"}).status_code == 422
    assert client.put("/api/settings", json={"online_checks": "off"}).json()["online_checks"] == "off"
    r = client.get("/api/update?auto=true").json()
    assert r["skipped"] is True and r["available"] is False
    client.put("/api/settings", json={"online_checks": "updates"})
    assert main.online_checks() == "updates"


def test_hub_searches_go_without_the_token(monkeypatch):
    import asyncio

    import httpx

    from burrow import db, hf
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req.headers.get("authorization"))
        return httpx.Response(200, json=[])
    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    db.set_setting("hf_token", "hf_abcdefghijklmnop")
    try:
        asyncio.run(hf._get_json("/api/models", {"search": "x"}))
    finally:
        db.set_setting("hf_token", "")
    assert seen == [None]


def test_cloud_backup_folders_are_flagged():
    from burrow import backupfolder
    assert backupfolder.cloud_synced(r"C:\Users\Ben\OneDrive\Burrow")
    assert backupfolder.cloud_synced(r"C:\Users\Ben\OneDrive - Personal\Burrow")
    assert not backupfolder.cloud_synced(r"D:\Burrow backups")
    assert not backupfolder.cloud_synced(r"E:\Megan stuff")
