"""v0.33.0: the desktop app: first-start folders, engine downloads (resume, fingerprint, unpack) and the Docker move."""
import asyncio
import hashlib
import http.server
import io
import json
import threading
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def home(tmp_path, monkeypatch):
    from burrow import host
    monkeypatch.setenv("BURROW_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(host, "DESKTOP", True)
    return tmp_path / "home"


def test_pick_assets_finds_windows_builds():
    from burrow import desktop
    assets = [{"name": n} for n in ("llama-b1-bin-ubuntu-x64.zip", "llama-b1-bin-win-cuda-12.4-x64.zip",
                                    "llama-b1-bin-win-cuda-13.1-x64.zip", "cudart-llama-bin-win-cuda-12.4-x64.zip",
                                    "llama-b1-bin-win-cpu-x64.zip")]
    got = [a["name"] for a in desktop.pick_assets(desktop.ENGINES["chat"], assets)]
    assert got == ["llama-b1-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-12.4-x64.zip"]
    pics = [{"name": "ComfyUI_windows_portable_nvidia.7z"}, {"name": "ComfyUI_windows_portable_amd.7z"}]
    assert [a["name"] for a in desktop.pick_assets(desktop.ENGINES["pictures"], pics)] == ["ComfyUI_windows_portable_nvidia.7z"]
    with pytest.raises(RuntimeError):
        desktop.pick_assets(desktop.ENGINES["pictures"], [{"name": "other.zip"}])


def test_folders_and_setup_flow(_env, home, tmp_path):
    from burrow import main
    with TestClient(main.app) as c:
        st = c.get("/api/desktop").json()
        assert st["desktop"] and not st["setup_done"] and st["docker"]["found"] is False
        r = c.put("/api/desktop/folders", json={"models": "relative/path"})
        assert r.status_code == 400
        st = c.put("/api/desktop/folders", json={"models": str(tmp_path / "M"), "files": str(tmp_path / "F")}).json()
        assert st["chosen"]["models"] == str(tmp_path / "M") and st["restart_needed"]
        assert json.loads((home / "folders.json").read_text())["files"] == str(tmp_path / "F")
        assert c.post("/api/desktop/finish").json()["setup_done"]
        assert not c.post("/api/desktop/setup-again").json()["setup_done"]
        c.post("/api/desktop/restart")
        assert (home / "restart-now").exists()
        c.post("/api/shutdown")
        assert (home / "quit-now").exists()
        r = c.post("/api/update")
        assert r.status_code == 409 and "installer" in r.json()["detail"]


def test_not_in_docker_version(_env):
    from burrow import main
    with TestClient(main.app) as c:
        assert c.get("/api/desktop").json()["desktop"] is False
        assert c.post("/api/desktop/finish").status_code == 400


class _Files(http.server.SimpleHTTPRequestHandler):
    drop_after = 0  # the first response stops after this many bytes (a dropped connection)

    def log_message(self, *a):
        pass

    def do_GET(self):  # tiny server with Range support
        data = self.server.blob
        start = 0
        if self.headers.get("Range"):
            start = int(self.headers["Range"].split("=")[1].split("-")[0])
            self.send_response(206)
        else:
            self.send_response(200)
        body = data[start:]
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not start and _Files.drop_after:
            self.wfile.write(body[:_Files.drop_after])
            _Files.drop_after = 0
            self.wfile.flush()
            self.connection.close()
            return
        self.wfile.write(body)


def _serve(blob: bytes):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Files)
    srv.blob = blob
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_engine_download_resumes_checks_and_unpacks(home, tmp_path, monkeypatch):
    from burrow import config, desktop, host
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("build/bin/" + host.exe("llama-server"), b"x" * 300_000)
        z.writestr("build/bin/ggml-cuda.dll", b"y")
    blob = buf.getvalue()
    srv = _serve(blob)
    url = f"http://127.0.0.1:{srv.server_address[1]}/llama.zip"
    monkeypatch.setattr(config, "ENGINES_DIR", tmp_path / "engines")
    monkeypatch.setattr(config, "LLAMA_SERVER_BIN", str(tmp_path / "engines" / "llama" / host.exe("llama-server")))

    async def fake_resolve(name):
        return [{"name": "llama.zip", "url": url, "size": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}]
    monkeypatch.setattr(desktop, "resolve", fake_resolve)
    monkeypatch.setattr(asyncio, "sleep", _no_sleep(asyncio.sleep))
    _Files.drop_after = 1000  # the internet drops once: it picks up where it stopped
    asyncio.run(desktop.install_engine("chat"))
    job = desktop._job("chat")
    assert job["state"] == "done", job
    assert Path(config.LLAMA_SERVER_BIN).exists() and (Path(config.LLAMA_SERVER_BIN).parent / "ggml-cuda.dll").exists()
    assert not (tmp_path / "engines" / ".downloads" / "llama.zip").exists()  # tidied

    async def bad_resolve(name):
        return [{"name": "llama2.zip", "url": url, "size": len(blob), "sha256": "0" * 64}]
    monkeypatch.setattr(desktop, "resolve", bad_resolve)
    asyncio.run(desktop.install_engine("chat"))
    assert job["state"] == "error" and "fingerprint" in job["error"]
    srv.shutdown()


def _no_sleep(real):
    async def quick(s, *a, **k):
        return await real(0)
    return quick


def test_unpack_refuses_paths_outside(tmp_path):
    from burrow import desktop
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("../outside.txt", "x")
    with pytest.raises(RuntimeError):
        desktop.unpack(z, tmp_path / "out")
    assert not (tmp_path / "outside.txt").exists()


def test_pending_import_is_swapped_in(home, tmp_path, monkeypatch):
    from burrow import desktop
    data = tmp_path / "data"
    monkeypatch.setenv("BURROW_DATA_DIR", str(data))
    (data / "logs").mkdir(parents=True)
    stage = home / "import-data"
    stage.mkdir(parents=True)
    (stage / "burrow.db").write_text("from docker")
    (home / "pending-import.json").write_text(json.dumps({"from": str(stage)}))
    (home / "restart-needed").write_text("import")
    assert desktop.finish_pending_import() is True
    assert (data / "burrow.db").read_text() == "from docker"
    assert any(p.name.startswith("data-before-import-") for p in tmp_path.iterdir())
    assert not (home / "pending-import.json").exists() and not desktop.finish_pending_import()


def test_unpack_7z_shows_progress(tmp_path):
    py7zr = pytest.importorskip("py7zr")
    from burrow import desktop
    src = tmp_path / "src" / "ComfyUI_windows_portable" / "python_embeded"
    src.mkdir(parents=True)
    (src / "python.exe").write_bytes(b"z" * 100_000)
    arc = tmp_path / "engine.7z"
    with py7zr.SevenZipFile(arc, "w") as z:
        z.writeall(tmp_path / "src" / "ComfyUI_windows_portable", "ComfyUI_windows_portable")
    job = {"step": ""}
    desktop.unpack(arc, tmp_path / "out", job)
    assert (tmp_path / "out" / "ComfyUI_windows_portable" / "python_embeded" / "python.exe").stat().st_size == 100_000


def test_7zip_tool_is_found_from_latest_release():
    from burrow import desktop
    assets = [{"name": "7z2600-x64.exe"}, {"name": "7zr.exe", "browser_download_url": "u", "size": 1}]
    assert [a["name"] for a in desktop.pick_assets(desktop.TOOLS["7zr"], assets)] == ["7zr.exe"]


def test_unpack_reports_every_way_it_tried(tmp_path):
    pytest.importorskip("py7zr")  # only installed with the desktop app
    from burrow import desktop
    bad = tmp_path / "broken.7z"
    bad.write_bytes(b"not an archive")
    with pytest.raises(RuntimeError, match="Couldn't unpack broken.7z"):
        desktop.unpack(bad, tmp_path / "out", {"step": ""})


def test_remove_tree_handles_read_only_files(tmp_path):
    import os
    import stat
    from burrow import desktop
    f = tmp_path / "eng" / ".git" / "objects" / "pack.idx"
    f.parent.mkdir(parents=True)
    f.write_text("x")
    os.chmod(f, stat.S_IREAD)
    desktop.remove_tree(tmp_path / "eng")
    assert not (tmp_path / "eng").exists()
