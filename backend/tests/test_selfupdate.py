"""v0.34.1: the desktop app updates itself with its installer."""
import asyncio


def test_notes_drop_docker_timing_and_script_quotes():
    from pathlib import Path

    from burrow import selfupdate
    text = "This update takes about 3 to 6 minutes for the Docker version. Everything you\nmade is kept.\n\n### Changes\n- x"
    notes = selfupdate._desktop_notes([{"version": "0.33.7", "notes": text}])
    assert notes[0]["notes"].startswith("### Changes")
    s = selfupdate.installer_script(42, Path("C:/Users/O'Neil/Burrow-Setup.exe"), Path("C:/Burrow/Burrow.exe"))
    assert "Wait-Process -Id 42" in s and "O''Neil" in s and "/SILENT " in s


def test_check_uses_the_published_installer(monkeypatch):
    from burrow import config, selfupdate, updater

    async def fake_check():
        return {"current": config.VERSION, "latest": "99.0.0", "available": True, "can_update": False, "error": "",
                "notes": [{"version": "99.0.0", "notes": "new"}, {"version": "98.0.0", "notes": "older"}]}

    async def fake_release():
        return {"version": "98.0.0", "name": "Burrow-Setup.exe", "url": "u", "size": 1, "sha256": ""}
    monkeypatch.setattr(updater, "check", fake_check)
    monkeypatch.setattr(selfupdate, "latest_release", fake_release)
    got = asyncio.run(selfupdate.check())
    assert got["latest"] == "98.0.0" and got["desktop"] is True
    assert [n["version"] for n in got["notes"]] == ["98.0.0"]  # the code is newer than the installer: not offered yet


def test_installer_script_ends_a_stuck_burrow_and_logs():
    from pathlib import PureWindowsPath as P

    from burrow import selfupdate
    s = selfupdate.installer_script(7, P("C:/u/Setup.exe"), P("C:/b/Burrow.exe"), P("C:/l/desktop-update.log"))
    assert "Wait-Process -Id 7 -Timeout 60" in s and "Stop-Process -Id 7 -Force" in s
    assert s.index("Stop-Process") < s.index("Setup.exe") < s.index("Burrow.exe")
    assert "/CLOSEAPPLICATIONS" in s and "installer.log" in s and "desktop-update.log" in s


def test_update_opens_burrow_exactly_once():
    # v0.51.1: every Burrow.exe from the program folder is waited for, and Burrow is only opened if none is running
    from pathlib import PureWindowsPath as P

    from burrow import selfupdate
    s = selfupdate.installer_script(7, P("C:/u/Setup.exe"), P("C:/p/Burrow/Burrow.exe"), P("C:/l/desktop-update.log"))
    assert "/NORESTARTAPPLICATIONS" in s and "Get-Process -Name 'Burrow'" in s and "StartsWith('C:\\p\\Burrow\\'" in s
    assert s.count("Start-Process -FilePath 'C:\\p\\Burrow\\Burrow.exe'") == 1
    assert s.index("ending them") < s.index("installing") < s.index("not opening a second copy") < s.index("opened Burrow")
    assert "{{" not in s and "}}" not in s


def test_update_marks_itself_while_installing(tmp_path, monkeypatch):
    # v0.81.1: a Burrow opened during the install says "updating" instead of "missing some of its files"
    import os
    import time
    from pathlib import PureWindowsPath as P

    from burrow import host, selfupdate
    monkeypatch.setattr(host, "home", lambda: tmp_path)
    s = selfupdate.installer_script(7, P("C:/u/Setup.exe"), P("C:/b/Burrow.exe"), P("C:/l/desktop-update.log"))
    mark = str(tmp_path / "updating")
    assert s.index("Set-Content -Path '" + mark) < s.index("installing") < s.index("Remove-Item -Path '" + mark)
    assert s.index("Remove-Item -Path '" + mark) < s.index("opened Burrow")
    assert not selfupdate.update_installing()
    (tmp_path / "updating").write_text("now")
    assert selfupdate.update_installing()
    old = time.time() - selfupdate.UPDATING_FRESH - 5
    os.utime(tmp_path / "updating", (old, old))
    assert not selfupdate.update_installing()  # left behind by a script that died: ignored
