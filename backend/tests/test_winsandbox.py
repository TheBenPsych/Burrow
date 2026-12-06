"""v0.79.0: the coding sandbox without Docker (the Windows desktop app). The real Windows lock is checked on GitHub's
Windows machine (desktop.yml, --sandbox); here the same runner is checked with Linux's bash."""
import asyncio
import sys

import pytest

# On Windows these need the real tools (Git's bash and so on): the desktop build sets them up and checks them there
linux_runner = pytest.mark.skipif(sys.platform == "win32", reason="checked by the desktop build's --sandbox self-test")


@pytest.fixture
def native(monkeypatch):
    from burrow import sandbox, warm
    monkeypatch.setenv("BURROW_SANDBOX", "native")
    monkeypatch.setattr(sandbox, "docker_transport", None)
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 64000, "available_mb": 60000})
    return sandbox


def test_desktop_uses_the_windows_sandbox(native, monkeypatch):
    from burrow import host
    monkeypatch.delenv("BURROW_SANDBOX")
    monkeypatch.setattr(host, "DESKTOP", True)
    assert native.native() and native.can_setup()
    st = asyncio.run(native.status())
    assert st["windows"] and st["can_setup"] and not st["docker"]
    assert native.setup.status()["running"] is False  # the Windows setup, not Docker's


@linux_runner
def test_runs_in_the_project_folder_with_its_own_home(native):
    (native.CODE_DIR / "nat000000001").mkdir(exist_ok=True)
    out = []
    res = asyncio.run(native.run("nat000000001", 'pwd; echo "home=$HOME"; echo hi > made.txt; python3 -c "print(2+2)"',
                                 internet=False, on_output=out.append))
    text = "".join(out)
    assert res["exit"] == 0 and not res["timed_out"]
    assert "nat000000001" in text and "code-cache" in text and "4" in text
    assert (native.CODE_DIR / "nat000000001" / "made.txt").read_text().strip() == "hi"


def test_zip_stand_in(native, tmp_path):
    import subprocess
    import sys
    import zipfile

    from burrow import winsandbox
    (tmp_path / "mod" / "src").mkdir(parents=True)
    (tmp_path / "mod" / "src" / "A.java").write_text("x")
    shim = tmp_path / "zip.py"
    shim.write_text(winsandbox.ZIP_PY)
    subprocess.run([sys.executable, str(shim), "-r", "-q", "out.zip", "mod"], cwd=tmp_path, check=True)
    assert zipfile.ZipFile(tmp_path / "out.zip").namelist() == ["mod/src/A.java"]
    unshim = tmp_path / "unzip.py"
    unshim.write_text(winsandbox.UNZIP_PY)
    subprocess.run([sys.executable, str(unshim), "-o", "out.zip", "-d", "back"], cwd=tmp_path, check=True)
    assert (tmp_path / "back" / "mod" / "src" / "A.java").read_text() == "x"


def test_offline_points_downloads_at_a_closed_door(native):
    from burrow import winsandbox
    env = winsandbox.env_for(False)
    assert env["HTTPS_PROXY"] == winsandbox.DEAD_PROXY and env["PIP_NO_INDEX"] == "1"
    assert "-Dhttps.proxyPort=9" in env["JAVA_TOOL_OPTIONS"]
    online = winsandbox.env_for(True)
    assert "HTTPS_PROXY" not in online and "JAVA_TOOL_OPTIONS" not in online
    # nothing of Burrow's own secrets or settings leaks into a command
    assert not any(k.startswith("BURROW") for k in env)


@linux_runner
def test_stop_and_time_limit(native):
    (native.CODE_DIR / "nat000000002").mkdir(exist_ok=True)
    res = asyncio.run(native.run("nat000000002", "sleep 30", internet=False, on_output=lambda s: None,
                                 timeout_min=0.02))
    assert res["timed_out"]

    async def stop_soon():
        h = native.Run()
        task = asyncio.create_task(native.run("nat000000002", "sleep 30", internet=False, on_output=lambda s: None,
                                              handle=h))
        await asyncio.sleep(0.5)
        await h.stop()
        return await asyncio.wait_for(task, 10)
    res = asyncio.run(stop_soon())
    assert res["stopped"] and res["seconds"] < 10


def test_missing_project_is_refused(native):
    with pytest.raises(native.SandboxError):
        asyncio.run(native.run("nope00000000", "ls", internet=False, on_output=lambda s: None))


# ---------- the other things that used to need Docker ----------

@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def test_desktop_backup_folder_without_docker(client, tmp_path, monkeypatch):
    from burrow import backupfolder, db, host
    monkeypatch.setattr(host, "DESKTOP", True)
    monkeypatch.setattr(backupfolder, "docker_transport", None)
    monkeypatch.setattr(backupfolder, "clean_path", lambda p: p)  # a Linux path stands in for D:\\...
    folder = tmp_path / "Burrow backups"
    try:
        assert client.get("/api/backup/folder").json()["available"]
        assert client.put("/api/backup/folder", json={"path": str(tmp_path / "missing")}).status_code == 400
        folder.mkdir()
        assert client.put("/api/backup/folder", json={"path": str(folder)}).json()["path"] == str(folder)
        name = "Burrow backup 2026-12-06 0400.zip"
        r = client.post("/api/backup/folder/save", json={"name": name, "pictures": False})
        assert r.status_code == 200, r.text
        assert (folder / name).is_file() and not (folder / (name + ".part")).exists()
        listed = client.get("/api/backup/folder/list").json()["backups"]
        assert [b["name"] for b in listed] == [name]
        r = client.post("/api/backup/folder/restore", json={"name": name})
        assert r.status_code == 200, r.text
    finally:
        db.set_setting("backup_folder", {})


def test_desktop_phone_access_restarts_the_app(client, monkeypatch, tmp_path):
    from burrow import db, host, lock, phone
    monkeypatch.setattr(host, "DESKTOP", True)
    monkeypatch.setattr(host, "home", lambda: tmp_path / "home")
    monkeypatch.delenv("BURROW_BIND", raising=False)
    st = client.get("/api/phone").json()
    assert st["available"] and st["desktop"] and not st["on"]
    assert phone.desktop_bind() == "127.0.0.1"
    monkeypatch.setattr(lock, "pin_set", lambda: True)
    try:
        r = asyncio.run(phone.set_phone(phone.PhoneIn(on=True)))  # (the page would need the PIN)
        assert r["restarting"]
        assert (host.home() / "restart-now").exists()
        assert phone.desktop_bind() == "0.0.0.0"
        monkeypatch.setattr(lock, "pin_set", lambda: False)
        assert phone.desktop_bind() == "127.0.0.1"  # never the whole network without a PIN
    finally:
        db.set_setting("phone_access", False)
        (host.home() / "restart-now").unlink(missing_ok=True)


def test_desktop_night_updates_are_not_blocked_by_docker(monkeypatch):
    from burrow import autoupdate, db, host, updater
    monkeypatch.setattr(updater, "docker_available", lambda: False)
    db.set_setting("auto_update", True)
    try:
        monkeypatch.setattr(host, "DESKTOP", False)
        assert autoupdate.why_not() == "This copy of Burrow can't update itself yet."
        monkeypatch.setattr(host, "DESKTOP", True)
        assert autoupdate.why_not() != "This copy of Burrow can't update itself yet."
    finally:
        db.set_setting("auto_update", False)
