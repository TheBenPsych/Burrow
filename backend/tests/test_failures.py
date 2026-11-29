"""Things that go wrong on real PCs: flaky internet, full disks, expired links, crashed engines, broken updates."""

import errno
import os
import shutil
import subprocess
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Test-GGUF" / "test-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch):
    from burrow import downloads
    monkeypatch.setattr(downloads, "backoff", lambda attempt: 0)


def wait_job(client, jid, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        j = next(x for x in client.get("/api/downloads").json() if x["id"] == jid)
        if j["state"] not in ("queued", "downloading"):
            return j
        time.sleep(0.05)
    raise AssertionError("download never finished")


def start_dl(client, repo, fname, size):
    return client.post("/api/downloads", json={"repo": repo, "key": fname[:-5], "files": [fname],
                                               "size_bytes": size}).json()


# ---------------- downloads ----------------

def test_single_download_resumes_after_cut(client, monkeypatch):
    """A connection that drops half way must not leave a broken model behind: Burrow carries on from where it stopped."""
    from burrow import config, hf
    payload = os.urandom(5000)
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        rng = req.headers.get("range")
        calls.append(rng)
        assert req.headers.get("accept-encoding") == "identity"
        if rng == "bytes=0-0":
            return httpx.Response(200, content=payload)  # no byte ranges for the probe → single download
        if not rng:  # first try: cut short after 2000 bytes
            return httpx.Response(200, content=payload[:2000], headers={"Content-Length": str(len(payload))})
        s = int(rng.removeprefix("bytes=").rstrip("-"))
        return httpx.Response(206, content=payload[s:], headers={"Content-Range": f"bytes {s}-{len(payload) - 1}/{len(payload)}"})

    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    job = start_dl(client, "acme/Cut-GGUF", "cut-Q4_K_M.gguf", len(payload))
    j = wait_job(client, job["id"])
    assert j["state"] == "done", j
    assert (config.LLM_DIR / "acme__Cut-GGUF" / "cut-Q4_K_M.gguf").read_bytes() == payload
    assert "bytes=2000-" in calls
    client.delete(f"/api/models/{job['model_id']}")


def test_cut_download_never_counts_as_installed(client, monkeypatch):
    from burrow import config, hf
    payload = os.urandom(3000)

    def handler(req: httpx.Request) -> httpx.Response:
        if req.headers.get("range") == "bytes=0-0":
            return httpx.Response(200, content=payload)
        return httpx.Response(200, content=payload[:100], headers={"Content-Length": str(len(payload))})

    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    job = start_dl(client, "acme/Bad-GGUF", "bad-Q4_K_M.gguf", len(payload))
    j = wait_job(client, job["id"])
    assert j["state"] == "error" and "cut short" in j["error"]
    assert not (config.LLM_DIR / "acme__Bad-GGUF" / "bad-Q4_K_M.gguf").exists()
    assert not any(m["id"] == job["model_id"] for m in client.get("/api/models").json())
    client.delete(f"/api/downloads/{job['id']}")


def test_missing_file_is_not_retried(client, monkeypatch):
    from burrow import hf
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(404)

    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    job = start_dl(client, "acme/Gone-GGUF", "gone-Q4_K_M.gguf", 10)
    j = wait_job(client, job["id"])
    assert j["state"] == "error" and "404" in j["error"]
    assert len(calls) == 1


def test_parallel_pieces_survive_busy_server_and_try_again(client, monkeypatch):
    from burrow import config, downloads, hf
    payload = os.urandom(8000)
    fails = {"busy": 3, "dead": True}

    def handler(req: httpx.Request) -> httpx.Response:
        s, e = req.headers["range"].removeprefix("bytes=").split("-")
        s, e = int(s), min(int(e), len(payload) - 1)
        if s == 2048 and e > 0 and fails["busy"]:
            fails["busy"] -= 1
            return httpx.Response(503)
        if s == 4096 and fails["dead"]:
            raise httpx.ConnectError("connection lost")
        return httpx.Response(206, content=payload[s:e + 1], headers={"Content-Range": f"bytes {s}-{e}/{len(payload)}"})

    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(downloads, "SEGMENT", 1024)
    monkeypatch.setattr(downloads, "PARALLEL_MIN", 2048)
    job = start_dl(client, "acme/Piece-GGUF", "piece-Q4_K_M.gguf", len(payload))
    j = wait_job(client, job["id"])
    # the busy piece was retried and made it; the piece whose connection kept dropping stopped the download
    assert j["state"] == "error" and "Try again" in j["error"], j
    assert fails["busy"] == 0
    part = config.LLM_DIR / "acme__Piece-GGUF" / "piece-Q4_K_M.gguf.part"
    assert part.exists() and part.with_name(part.name + ".json").exists()

    fails["dead"] = False  # internet is back
    assert client.post(f"/api/downloads/{job['id']}/retry").json()["state"] in ("queued", "downloading", "done")
    j = wait_job(client, job["id"])
    assert j["state"] == "done", j
    assert (config.LLM_DIR / "acme__Piece-GGUF" / "piece-Q4_K_M.gguf").read_bytes() == payload
    client.delete(f"/api/models/{job['model_id']}")


def test_expired_civitai_link_gets_refreshed(client, monkeypatch):
    from burrow import civitai, config, db, downloads
    payload = os.urandom(6000)
    issued = {"n": 0}
    served = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "storage.test":
            sig = req.url.params["sig"]
            assert "authorization" not in req.headers  # the API key never goes to storage
            s, e = req.headers["range"].removeprefix("bytes=").split("-")
            s, e = int(s), min(int(e), len(payload) - 1)
            if e > 0:
                served["n"] += 1
                if sig == "1" and served["n"] > 2:
                    return httpx.Response(403)  # the first link expired
            return httpx.Response(206, content=payload[s:e + 1],
                                  headers={"Content-Range": f"bytes {s}-{e}/{len(payload)}"})
        if req.url.path == "/api/download/models/77":
            issued["n"] += 1
            return httpx.Response(307, headers={"Location": f"https://storage.test/file.safetensors?sig={issued['n']}"})
        return httpx.Response(404)

    monkeypatch.setattr(civitai, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(downloads, "SEGMENT", 1024)
    monkeypatch.setattr(downloads, "PARALLEL_MIN", 2048)
    monkeypatch.setattr(downloads, "CONNECTIONS", 1)
    monkeypatch.setattr(downloads, "settle_image", lambda job: len(payload))

    async def go():
        return downloads.manager.start_image(
            model_id="civitai_77", source="civitai", repo="civitai/77", name="Test LoRA",
            items=[{"url": "/api/download/models/77", "dest": "civitai_77/file.safetensors"}],
            size_bytes=len(payload), meta={})

    job = client.portal.call(go)
    j = wait_job(client, job["id"])
    assert j["state"] == "done", j
    assert issued["n"] == 2  # asked Civitai for one fresh link
    assert (downloads.INCOMING_DIR / "civitai_77" / "file.safetensors").read_bytes() == payload
    shutil.rmtree(downloads.INCOMING_DIR / "civitai_77")
    downloads.manager.clear("civitai_77")
    assert db.get_model("civitai_77") is None and config.IMAGE_DIR.exists()


def test_disk_full_gives_a_clear_message(client, monkeypatch):
    from burrow import downloads, hf
    payload = os.urandom(3000)
    monkeypatch.setattr(hf, "transport", httpx.MockTransport(lambda req: httpx.Response(200, content=payload)))
    real_open = open

    def full_open(path, mode="r", *a, **kw):
        if str(path).endswith(".part") and ("w" in mode or "a" in mode):
            raise OSError(errno.ENOSPC, "No space left on device")
        return real_open(path, mode, *a, **kw)

    monkeypatch.setattr(downloads, "open", full_open, raising=False)
    job = start_dl(client, "acme/Full-GGUF", "full-Q4_K_M.gguf", len(payload))
    j = wait_job(client, job["id"])
    assert j["state"] == "error" and "disk is full" in j["error"]


def test_space_check_counts_waiting_downloads(client, monkeypatch):
    from burrow import downloads, hf
    GB = 1024 ** 3
    monkeypatch.setattr(downloads.shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(100 * GB, 50 * GB, 50 * GB))
    m = downloads.manager
    m.jobs["fake-waiting"] = {"id": "fake-waiting", "model_id": "fake-waiting", "state": "queued", "total": 30 * GB,
                              "downloaded": 0, "created_at": 0}
    try:
        m._check_space(10 * GB)  # 50 free - 30 waiting = 20 → fits
        with pytest.raises(hf.HubError, match="already waiting"):
            m._check_space(19 * GB)
    finally:
        m.jobs.pop("fake-waiting")


def test_half_downloaded_split_model_is_not_listed(client):
    from burrow import config
    d = config.LLM_DIR / "acme__Split-GGUF"
    write_gguf(d / "split-Q4_K_M-00001-of-00002.gguf")
    (d / "split-Q4_K_M-00002-of-00002.gguf.part").write_bytes(b"x")
    client.post("/api/models/scan")
    assert not any(m["repo"] == "acme/Split-GGUF" for m in client.get("/api/models").json())
    write_gguf(d / "split-Q4_K_M-00002-of-00002.gguf")
    client.post("/api/models/scan")
    m = next(m for m in client.get("/api/models").json() if m["repo"] == "acme/Split-GGUF")
    assert len(m["files"]) == 2
    client.delete(f"/api/models/{m['id']}")
