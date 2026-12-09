"""v0.33.5: desktop app safety checks (bug check of v0.32-0.33): ports already taken, a failed Docker import,
download progress after a resume, folder names that would break the picture engine's settings file."""
import json
import socket
from pathlib import Path

import pytest


@pytest.fixture()
def home(tmp_path, monkeypatch):
    from burrow import host
    monkeypatch.setenv("BURROW_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(host, "DESKTOP", True)
    return tmp_path / "home"


def test_free_port_skips_a_taken_one():
    from burrow import host
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        taken = s.getsockname()[1]
        assert host.free_port(taken) != taken


def test_failed_import_keeps_current_things(home, tmp_path, monkeypatch):
    import shutil

    from burrow import desktop
    data = tmp_path / "data"
    monkeypatch.setenv("BURROW_DATA_DIR", str(data))
    data.mkdir()
    (data / "burrow.db").write_text("mine")
    stage = home / "import-data"
    stage.mkdir(parents=True)
    (stage / "burrow.db").write_text("from docker")
    (home / "pending-import.json").write_text(json.dumps({"from": str(stage)}))

    def full_disk(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(shutil, "move", full_disk)
    got = desktop.finish_pending_import()
    assert isinstance(got, str) and "kept your current ones" in got
    assert (data / "burrow.db").read_text() == "mine"  # untouched
    assert not (tmp_path / "data-importing").exists()
    assert not (home / "pending-import.json").exists()  # Burrow still opens normally next time


def test_import_into_an_empty_data_folder(home, tmp_path, monkeypatch):
    from burrow import desktop
    data = tmp_path / "data"
    monkeypatch.setenv("BURROW_DATA_DIR", str(data))
    data.mkdir()
    stage = home / "import-data"
    stage.mkdir(parents=True)
    (stage / "burrow.db").write_text("from docker")
    (home / "pending-import.json").write_text(json.dumps({"from": str(stage)}))
    assert desktop.finish_pending_import() is True
    assert (data / "burrow.db").read_text() == "from docker"


def test_download_progress_counts_resumed_part(home, tmp_path, monkeypatch):
    import asyncio

    from burrow import desktop
    blob = b"z" * (3 * 2 ** 20)

    class Resp:
        status_code = 206

        def raise_for_status(self):
            pass

        async def aiter_bytes(self, n):
            got = blob[2 * 2 ** 20:]
            for i in range(0, len(got), n):
                yield got[i:i + n]

    class Stream:
        async def __aenter__(self):
            return Resp()

        async def __aexit__(self, *a):
            return False

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def stream(self, *a, **k):
            return Stream()
    monkeypatch.setattr(desktop.httpx, "AsyncClient", Client)
    dest = tmp_path / "dl" / "file.bin"
    dest.parent.mkdir()
    (dest.parent / "file.bin.part").write_bytes(blob[:2 * 2 ** 20])  # 2 MB from last time
    job = {"done_mb": 5}  # 5 MB from an earlier file of the same engine
    asyncio.run(desktop.download({"name": "file.bin", "url": "x", "size": len(blob), "sha256": ""}, dest, job))
    assert dest.read_bytes() == blob
    assert job["done_mb"] == 5 + 3


def test_picture_engine_paths_file_is_safe_yaml():
    from burrow import comfy
    yaml = pytest.importorskip("yaml")
    odd = r"D:\Ben's #1 models\image"
    got = yaml.safe_load(comfy.EXTRA_PATHS.format(base=odd.replace("'", "''"), nodes=odd.replace("'", "''")))
    assert got["burrow"]["base_path"] == odd
    assert got["burrow_addons"]["custom_nodes"] == odd


def test_launcher_remembers_its_port(home, monkeypatch):
    monkeypatch.setenv("BURROW_DESKTOP", "1")  # the launcher sets it; put things back after the test
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "desktop"))
    import launcher
    first = launcher.sticky_port()
    assert (home / "port.txt").read_text() == str(first)
    assert launcher.sticky_port() == first  # same address next time, so the page keeps your theme
    with socket.socket() as s:  # taken by something else: the next free one
        s.bind(("127.0.0.1", first))
        s.listen(1)
        assert launcher.sticky_port() != first
    lock = launcher.single_instance()
    assert lock is not None
    lock.close()


def test_closing_by_itself_never_hangs_forever(home, monkeypatch):
    monkeypatch.setenv("BURROW_DESKTOP", "1")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "desktop"))
    import threading

    import launcher
    left = threading.Event()
    monkeypatch.setattr(launcher.os, "_exit", lambda code: left.set())
    launcher.leave_for_sure("quit", after=0.1)
    assert left.wait(5)  # a hang while closing can't leave an invisible Burrow behind


def test_half_removed_copy_is_noticed(monkeypatch, tmp_path):
    # v0.55.1: an old copy uninstalled while it ran kept Burrow.exe but lost its page and showed only "Not Found"
    import sys
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "desktop"))
    import burrow
    import launcher
    assert launcher.page_files_present()  # running from source: always fine
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    pkg = tmp_path / "burrow"
    pkg.mkdir()
    monkeypatch.setattr(burrow, "__file__", str(pkg / "__init__.py"))
    assert not launcher.page_files_present()
    (pkg / "static").mkdir()
    (pkg / "static" / "index.html").write_text("<html></html>")
    assert launcher.page_files_present()
