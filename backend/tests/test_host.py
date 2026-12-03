"""v0.32.0: Burrow runs on Windows too (the desktop app). The parts that differ between Linux and Windows."""
import asyncio
import json
import sys


def test_folders_from_first_start(tmp_path, monkeypatch):
    from burrow import host
    monkeypatch.setenv("BURROW_HOME", str(tmp_path))
    assert host.chosen_folders() == {}
    host.save_folders({"models": str(tmp_path / "M"), "bogus": "x", "pictures": ""})
    assert host.chosen_folders() == {"models": str(tmp_path / "M")}
    assert json.loads((tmp_path / "folders.json").read_text())["models"].endswith("M")
    monkeypatch.setenv("BURROW_X_DIR", "/from/env")
    assert host.default_dir("BURROW_X_DIR", "models", "/models", "models") == "/from/env"  # Docker and tests win
    monkeypatch.delenv("BURROW_X_DIR")
    monkeypatch.setattr(host, "DESKTOP", True)
    assert host.default_dir("BURROW_X_DIR", "models", "/models", "models") == str(tmp_path / "M")
    assert host.default_dir("BURROW_X_DIR", "data", "/data", "data") == str(tmp_path / "data")
    (tmp_path / "folders.json").write_text("not json")
    assert host.chosen_folders() == {}


def test_stop_tree_stops_an_engine_and_its_children():
    from burrow import host

    async def go():
        code = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); time.sleep(60)"
        proc = await asyncio.create_subprocess_exec(sys.executable, "-c", code, **host.spawn_kwargs())
        await asyncio.sleep(0.5)
        await host.stop_tree(proc, grace=5)
        return proc.returncode
    assert asyncio.run(go()) is not None
    asyncio.run(host.stop_tree(None))


def test_memory_readings():
    from burrow import host, warm
    total, avail = host.meminfo_mb()
    assert total > 0 and 0 < avail <= total
    import os
    assert host.rss_mb(os.getpid()) > 0
    assert warm.ram()["total_mb"] > 0
    assert any(mnt for _dev, mnt, _fs in host.disks())
