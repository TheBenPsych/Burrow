"""The backup folder: a short-lived helper container copies backups to a folder on the PC (faked Docker here)."""

import json
import shutil
import struct
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import docker_only


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


class FakeDocker:
    """Just enough of Docker: 'runs' the helper's script with a real shell, with /out pointing at a real folder."""

    def __init__(self, folders: dict[str, Path], fs: str = "9p"):
        self.folders, self.fs, self.made, self.out = folders, fs, [], b""

    def __call__(self, req: httpx.Request) -> httpx.Response:
        import subprocess
        p = req.url.path
        if p.startswith("/images/"):
            return httpx.Response(200, json={})
        if req.method == "DELETE":
            return httpx.Response(204)
        if p == "/containers/create":
            body = json.loads(req.content)
            src = body["HostConfig"]["Mounts"][0]["Source"]
            self.made.append(src)
            if src not in self.folders:
                return httpx.Response(400, json={"message": "invalid mount config: bind source path does not exist"})
            self.job = (self.folders[src], body["Cmd"][0], dict(e.split("=", 1) for e in body["Env"]))
            return httpx.Response(201, json={"Id": "abc"})
        if p.endswith("/start"):
            return httpx.Response(204)
        if p.endswith("/wait"):
            folder, script, env = self.job
            out = folder.parent / "out"  # the container sees the folder as /out (no spaces in that name)
            if not out.is_symlink():
                out.symlink_to(folder)
            script = script.replace("/proc/mounts", str(folder.parent / "mounts")).replace("/out", str(out))
            (folder.parent / "mounts").write_text(f"x {out} {self.fs} rw 0 0\n")
            r = subprocess.run(["sh", "-c", script], env={"PATH": "/usr/bin:/bin", **env}, capture_output=True)
            self.out = r.stdout + r.stderr
            return httpx.Response(200, json={"StatusCode": r.returncode})
        if p.endswith("/logs"):
            return httpx.Response(200, content=b"\x01\x00\x00\x00" + struct.pack(">I", len(self.out)) + self.out)
        return httpx.Response(404)


@pytest.fixture
def pc(tmp_path, monkeypatch):
    from burrow import backupfolder, db
    folder = tmp_path / "Burrow backups"
    folder.mkdir()
    fake = FakeDocker({"/host_mnt/d/Burrow backups": folder})
    monkeypatch.setattr(backupfolder, "docker_transport", httpx.MockTransport(fake))
    yield fake, folder
    db.set_setting("backup_folder", {})


def test_paths_are_checked_before_docker_sees_them():
    from fastapi import HTTPException

    from burrow import backupfolder as bf
    assert bf.clean_path(' "d:/Burrow backups/" ') == "D:\\Burrow backups"
    assert bf.candidates("D:\\Burrow backups\\x")[0] == "/run/desktop/mnt/host/d/Burrow backups/x"
    for bad in ("backups", "\\\\nas\\share", "D:\\", "D:\\a\\..\\b", "D:\\a|b", "/etc"):
        with pytest.raises(HTTPException):
            bf.clean_path(bad)


@docker_only
def test_choose_save_list_and_restore(client, pc):
    fake, folder = pc
    assert client.get("/api/backup/folder").json() == {"available": True, "path": "", "cloud": False}
    assert client.post("/api/backup/folder/save", json={}).status_code == 400  # nothing chosen yet
    r = client.put("/api/backup/folder", json={"path": "E:\\Nope"})
    assert r.status_code == 400 and "couldn't find" in r.json()["detail"]
    r = client.put("/api/backup/folder", json={"path": "d:\\Burrow backups"})
    assert r.status_code == 200 and r.json()["path"] == "D:\\Burrow backups", r.text
    assert fake.made[-2:] == ["/run/desktop/mnt/host/d/Burrow backups", "/host_mnt/d/Burrow backups"]  # tried in order
    assert not list(folder.iterdir())  # the test file is gone again

    ch = client.post("/api/characters", json={"name": "Folder Fay", "system_prompt": "x"}).json()
    name = "Burrow backup 2026-11-29 1805.zip"
    r = client.post("/api/backup/folder/save", json={"name": name, "pictures": False})
    assert r.status_code == 200 and r.json()["name"] == name, r.text
    assert (folder / name).stat().st_size == r.json()["size_bytes"] and not list(folder.glob("*.part"))
    (folder / "holiday.zip").write_bytes(b"not ours")
    listed = client.get("/api/backup/folder/list").json()
    assert [b["name"] for b in listed["backups"]] == [name] and listed["backups"][0]["size_bytes"] > 100
    assert client.post("/api/backup/folder/save", json={"name": "../evil.zip"}).status_code == 400

    client.delete(f"/api/characters/{ch['id']}")
    assert client.post("/api/backup/folder/restore", json={"name": "holiday.zip"}).status_code == 400
    r = client.post("/api/backup/folder/restore", json={"name": name})
    assert r.status_code == 200 and r.json()["ok"], r.text
    assert any(c["id"] == ch["id"] for c in client.get("/api/characters").json())
    assert client.get("/api/backup/folder").json()["path"] == "D:\\Burrow backups"  # the folder choice belongs to this PC
    client.delete(f"/api/characters/{ch['id']}")

    # the drive is unplugged
    shutil.rmtree(folder)
    fake.folders.clear()
    r = client.post("/api/backup/folder/save", json={"name": name})
    assert r.status_code == 409 and "plugged in" in r.json()["detail"]
    assert client.put("/api/backup/folder", json={"path": ""}).json()["path"] == ""


@docker_only
def test_a_folder_inside_docker_is_not_mistaken_for_the_pc(client, pc):
    fake, _folder = pc
    fake.fs = "ext4"
    r = client.put("/api/backup/folder", json={"path": "D:\\Burrow backups"})
    assert r.status_code == 400 and client.get("/api/backup/folder").json()["path"] == ""
