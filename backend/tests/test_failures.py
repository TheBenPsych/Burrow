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

from conftest import write_gguf, docker_only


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
    payload = b"GGUF" + os.urandom(5000 - 4)  # real header: random bytes can look like a program to the safety check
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
    payload = b"GGUF" + os.urandom(3000 - 4)  # real header: random bytes can look like a program to the safety check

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
    payload = b"GGUF" + os.urandom(8000 - 4)  # real header: random bytes can look like a program to the safety check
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
    payload = b"GGUF" + os.urandom(6000 - 4)  # real header: random bytes can look like a program to the safety check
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
    payload = b"GGUF" + os.urandom(3000 - 4)  # real header: random bytes can look like a program to the safety check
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


# ---------------- the updater's helper script (run for real with pretend docker / wget / unzip) ----------------

FAKE_DOCKER = r"""#!/bin/sh
echo "docker $*" >> "$CALLS"
case "$1 $2" in
  "image inspect") exit 0 ;;
  "image prune") exit 0 ;;
  "compose -p")
    case "$*" in
      *" build"*) [ -n "$BUILD_FAIL" ] && { echo "build broke"; exit 1; }; exit 0 ;;
      *"--no-build"*) echo "old" > "$STATE"; exit 0 ;;
      *" up "*) echo "new" > "$STATE"; exit 0 ;;
    esac ;;
esac
case "$1" in
  inspect) if [ "$(cat "$STATE" 2>/dev/null)" = "new" ]; then echo "$NEW_HEALTH"; else echo healthy; fi; exit 0 ;;
  logs) echo "Traceback: something broke"; exit 0 ;;
  tag) exit 0 ;;
esac
exit 0
"""
FAKE_WGET = r"""#!/bin/sh
n=$(cat "$WGET_COUNT" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$WGET_COUNT"
[ "$n" -le "${WGET_FAILS:-0}" ] && exit 4
while [ $# -gt 0 ]; do [ "$1" = "-O" ] && { echo zip > "$2"; }; shift; done
exit 0
"""
FAKE_UNZIP = r"""#!/bin/sh
mkdir -p Burrow-main
"""


def run_helper(tmp_path, **env):
    from burrow import updater
    if not shutil.which("sh"):
        pytest.skip("needs a POSIX shell")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name, body in (("docker", FAKE_DOCKER), ("wget", FAKE_WGET), ("unzip", FAKE_UNZIP)):
        f = bin_dir / name
        f.write_text(body)
        f.chmod(0o755)
    log = tmp_path / "update.log"
    calls = tmp_path / "calls"
    full = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "LOG": str(log), "CALLS": str(calls),
            "STATE": str(tmp_path / "state"), "WGET_COUNT": str(tmp_path / "wget_n"), "SRC": str(tmp_path / "src"),
            "REPO": "x/y", "BRANCH": "main", "RETRY_WAIT": "0", "HEALTH_WAIT": "0", "START_WAIT": "0",
            "HEALTH_TRIES": "4", "NEW_HEALTH": "healthy", **env}
    subprocess.run(["sh", "-c", updater.HELPER_SCRIPT], env=full, timeout=60, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return log.read_text(), calls.read_text() if calls.exists() else ""


@docker_only
def test_helper_happy_path_tidies_old_copies(tmp_path):
    log, calls = run_helper(tmp_path, WGET_FAILS="2")
    assert log.strip().endswith("UPDATE OK"), log
    assert "try 2 of 5" in log
    assert "docker tag burrow-app:local burrow-app:previous" in calls
    assert "image prune -f --filter label=burrow.app=1" in calls


@docker_only
def test_helper_build_failure_changes_nothing(tmp_path):
    log, calls = run_helper(tmp_path, BUILD_FAIL="1")
    assert log.strip().endswith("UPDATE FAILED") and "nothing was changed" in log
    assert " up " not in calls


@docker_only
def test_helper_rolls_back_when_new_version_wont_start(tmp_path):
    log, calls = run_helper(tmp_path, NEW_HEALTH="unhealthy")
    assert "ROLLED BACK" in log and log.strip().endswith("UPDATE FAILED"), log
    assert "Traceback: something broke" in log  # the new version's last words are kept for Claude
    assert "docker tag burrow-app:previous burrow-app:local" in calls
    assert "--no-build" in calls
    assert "image prune" not in calls


@docker_only
def test_helper_gives_up_when_github_unreachable(tmp_path):
    log, calls = run_helper(tmp_path, WGET_FAILS="99")
    assert "Couldn't download the update" in log and log.strip().endswith("UPDATE FAILED")
    assert "compose" not in calls


def test_vanished_updater_doesnt_hang_the_screen(client, monkeypatch, tmp_path):
    from burrow import updater
    sock = tmp_path / "docker.sock"
    sock.write_text("")
    monkeypatch.setattr(updater, "DOCKER_SOCK", str(sock))
    monkeypatch.setattr(updater, "UPDATE_LOG", tmp_path / "update.log")
    (tmp_path / "update.log").write_text("== STEP 3/4: Building the new version\n#5 [app 2/9] RUN apt-get\n")
    old = time.time() - 120
    os.utime(tmp_path / "update.log", (old, old))

    alive = {"v": True}

    async def fake_running():
        return alive["v"]

    monkeypatch.setattr(updater, "helper_running", fake_running)
    assert client.get("/api/update/status").json()["state"] == "running"
    assert client.post("/api/update").status_code == 409  # no second update on top of a running one
    alive["v"] = False  # PC restarted mid-update: the helper is gone
    st = client.get("/api/update/status").json()
    assert st["state"] == "failed" and "stopped before it finished" in st["log"]


def test_github_rate_limit_message(client, monkeypatch):
    from burrow import updater
    monkeypatch.setattr(updater, "transport", httpx.MockTransport(lambda req: httpx.Response(403)))
    r = client.get("/api/update").json()
    assert "slow down" in r["error"] and r["available"] is False


# ---------------- chat engine ----------------

def test_unload_while_loading_is_not_an_error(client):
    import threading
    from burrow import config
    write_gguf(config.LLM_DIR / "slow-Q4_K_M.gguf")
    client.post("/api/models/scan")
    slow = next(m for m in client.get("/api/models").json() if m["name"].startswith("slow"))
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("r", client.post(f"/api/models/{slow['id']}/load",
                                                                        json={"ctx": 2048})))
    t.start()
    for _ in range(50):
        if client.get("/api/system").json()["llm"]["state"] == "loading":
            break
        time.sleep(0.05)
    assert client.post("/api/models/unload").json()["state"] == "idle"
    t.join(10)
    assert out["r"].status_code == 409 and out["r"].json()["code"] == "superseded"
    st = client.get("/api/system").json()["llm"]
    assert st["state"] == "idle" and not st["error"]  # unloading on purpose isn't shown as a failure
    client.delete(f"/api/models/{slow['id']}")


def test_engine_crash_mid_reply_is_explained(client):
    import json as _json
    client.put("/api/settings", json={"self_heal": False})  # with fixing itself off, the crash is explained
    try:
        model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Test-GGUF")
        assert client.post(f"/api/models/{model['id']}/load", json={"ctx": 2048}).json()["state"] == "ready"
        conv = client.post("/api/conversations", json={}).json()
        r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "please crash now"})
        events = [_json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]
        err = events[-1]
        assert err["type"] == "error" and "ran out of memory" in err["detail"], err
        assert client.get("/api/system").json()["llm"]["state"] == "error"
    finally:
        client.put("/api/settings", json={"self_heal": True})
        client.post("/api/models/unload")


def test_engine_crash_mid_reply_fixes_itself(client):
    """v0.42.0: the chat engine is restarted with safer settings and the reply carries on where it stopped."""
    import json as _json
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Test-GGUF")
    assert client.post(f"/api/models/{model['id']}/load", json={"ctx": 8192}).json()["state"] == "ready"
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "please crash now"})
    events = [_json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]
    assert events[-1]["type"] == "done", events[-1]
    steps = [e for e in events if e["type"] == "step" and e["id"] == "heal"]
    assert steps and steps[-1]["state"] == "done" and "4K" in steps[-1]["text"]
    reply = events[-1]["message"]["content"]
    assert reply.startswith("You said:") and reply.strip().endswith("how the story ends.")
    st = client.get("/api/system").json()["llm"]
    assert st["state"] == "ready" and st["ctx"] == 4096
    log = client.get("/api/auto/log").json()["items"]
    assert any("restarted" in a["text"] for a in log)
    client.post("/api/models/unload")


def test_gpu_hiccup_is_read_again(monkeypatch):
    from burrow import gpu
    answers = [{"available": False, "reason": "nvidia-smi failed: timeout"},
               {"available": True, "total_mb": 24576, "used_mb": 1000, "free_mb": 23576}]
    monkeypatch.setattr(gpu, "_query", lambda: answers.pop(0))
    monkeypatch.setattr(gpu, "_cache", (0.0, {"available": True}))
    assert gpu.status(max_age=0)["available"] is True
    assert not answers


def test_windows_launchers_stay_windows_friendly():
    from burrow import updater
    root = Path(__file__).parents[2]
    for bat in root.glob("*.bat"):
        raw = bat.read_bytes()
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), f"{bat.name} must use CRLF line endings"
        assert b'cd /d "%~dp0"' in raw, f"{bat.name} must work from folders with spaces in their names"
    rebuild = (root / "Rebuild Burrow.bat").read_text()
    assert f"github.com/{updater.REPO}/archive/refs/heads/{updater.BRANCH}.zip" in rebuild
