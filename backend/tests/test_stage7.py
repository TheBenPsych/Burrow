"""Stage 7: what's new / change list, the computer's clock, and night-time automatic installs."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_changelog_lists_versions_up_to_this_one(client, tmp_path, monkeypatch):
    from burrow import autoupdate, config
    cl = tmp_path / "CHANGELOG.md"
    cl.write_text("# Changelog\n\n## [Unreleased]\n- soon\n\n## [99.0.0] – 2030-01-01\n- future\n\n"
                  f"## [{config.VERSION}] – 2026-12-01\n### Additions\n- new thing\n\n"
                  "## [0.8.4] – 2026-11-30\n- older\n\n## [0.8.0]\n- oldest\n")
    monkeypatch.setattr(config, "CHANGELOG_PATH", cl)
    r = client.get("/api/changelog").json()
    assert r["current"] == config.VERSION
    assert [v["version"] for v in r["versions"]] == [config.VERSION, "0.8.4", "0.8.0"]  # no future, no Unreleased
    assert r["versions"][0]["date"] == "2026-12-01" and "new thing" in r["versions"][0]["notes"]
    r = client.get("/api/changelog", params={"since": "0.8.4"}).json()
    assert [v["version"] for v in r["versions"]] == [config.VERSION]
    assert len(client.get("/api/changelog", params={"limit": 1}).json()["versions"]) == 1


def test_repo_changelog_has_this_version():
    from burrow import autoupdate, config
    import burrow.config as c
    from pathlib import Path
    repo = Path(__file__).resolve().parents[2] / "CHANGELOG.md"
    old = c.CHANGELOG_PATH
    c.CHANGELOG_PATH = repo
    try:
        assert autoupdate.changelog(limit=1)[0]["version"] == config.VERSION
    finally:
        c.CHANGELOG_PATH = old


def test_clock_and_setting(client):
    from burrow import autoupdate
    assert client.put("/api/settings/clock", json={"offset_min": -300}).status_code == 200
    loc = autoupdate.local_now(datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc))
    assert loc.hour == 4  # 9:00 UTC is 4:00 in New York
    assert client.put("/api/settings/clock", json={"offset_min": 99999}).status_code == 422
    s = client.get("/api/settings").json()
    assert s["auto_update"]["on"] is False and s["auto_update"]["clock_known"] is True
    s = client.put("/api/settings", json={"auto_update": True}).json()
    assert s["auto_update"]["on"] is True
    client.put("/api/settings", json={"auto_update": False})


def test_clicks_count_as_use_but_the_clock_does_not(client):
    from burrow import autoupdate
    autoupdate._last_touch = 0
    client.put("/api/settings/clock", json={"offset_min": 0})
    client.get("/api/settings")
    assert autoupdate.idle_seconds() > 10_000
    client.put("/api/settings", json={"auto_update": False})
    assert autoupdate.idle_seconds() < 5


def test_night_install_rules(client, monkeypatch):
    import asyncio
    run = asyncio.run
    from burrow import autoupdate, busy, db, updater
    night = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)
    day = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)
    db.set_setting("tz_offset_min", 0)
    db.set_setting("auto_update_tried", "")
    calls = []

    async def check():
        return {"available": True, "latest": "99.0.0"}

    async def apply():
        calls.append("apply")
        return {}

    monkeypatch.setattr(updater, "check", check)
    monkeypatch.setattr(updater, "apply", apply)
    monkeypatch.setattr(updater, "docker_available", lambda: True)
    monkeypatch.setattr(updater, "status", lambda: {"state": "idle"})
    monkeypatch.setattr(busy, "reasons", lambda **k: [])

    db.set_setting("auto_update", False)
    assert run(autoupdate.look_once(night)) == "off"
    db.set_setting("auto_update", True)
    try:
        assert run(autoupdate.look_once(day)) == "waiting for the night"
        autoupdate.touch()
        assert "45 minutes" in run(autoupdate.look_once(night))
        autoupdate._last_touch = 0
        monkeypatch.setattr(busy, "reasons", lambda **k: ["Pictures are being made."])
        assert run(autoupdate.look_once(night)) == "Burrow is busy"
        monkeypatch.setattr(busy, "reasons", lambda **k: [])
        db.set_setting("online_checks", "off")
        assert "Going online" in run(autoupdate.look_once(night))
        db.set_setting("online_checks", "updates")
        assert calls == []
        assert run(autoupdate.look_once(night)) == "installing 99.0.0"
        assert calls == ["apply"]
        assert run(autoupdate.look_once(night)) == "already tried tonight"  # one go per night
        assert calls == ["apply"]
    finally:
        db.set_setting("auto_update", False)
        db.set_setting("auto_update_tried", "")


def test_system_says_when_an_update_runs(client, monkeypatch):
    from burrow import updater
    assert client.get("/api/system").json()["updating"] is False
    monkeypatch.setattr(updater, "status", lambda: {"state": "running", "quiet_s": 3})
    assert client.get("/api/system").json()["updating"] is True
