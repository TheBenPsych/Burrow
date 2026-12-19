"""v0.100.0 (batch 20, ideas 5 and 7): chat tools for the other pages, follow-ups, one Library, new model alerts."""
import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _new_conv(client):
    return client.post("/api/conversations", json={}).json()["id"]


def test_ringtone_takes_the_liveliest_part(client):
    import numpy as np

    from burrow import avstudio, media, moretools, music
    sr = avstudio.SR
    x = np.full((2, sr * 70), 0.02, np.float32)
    x[:, sr * 30: sr * 55] = 0.5 * np.sin(np.linspace(0, 2000, sr * 25))  # the loud chorus, 30-55 s
    music.AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    media.write_wav(music.AUDIO_DIR / "ring-test.wav", x, sr)
    cid = _new_conv(client)
    music.add_track("music", "Test song", "a test", "", 70, "ring-test.wav", cid, {})
    t = moretools.last_track(cid)
    assert t and t["file"] == "ring-test.wav"
    at = moretools.liveliest(x, sr, 30)
    assert 25 <= at <= 30
    j = {"status": ""}
    it = moretools.make_ringtone(j, music.AUDIO_DIR / t["file"], t["title"], 30, None)
    out = avstudio._out(it["files"][0])
    assert out.exists() and it["label"].startswith("Ringtone") and abs(it["seconds"] - 30) < 0.6
    y = media.read_audio(out, sr)
    assert abs(y[:, 0]).max() < 0.05  # it fades in


def test_new_page_jobs_and_their_words():
    from burrow import agent, chatfirst, moretools
    for job in ("ringtone", "gif", "photo_fix", "mc_pack", "app", "letter", "trip", "meals"):
        assert job in chatfirst.JOBS
    assert "ringtone" in agent.ACTIONS["page_job"]["desc"]
    assert moretools.photo_ops("make it warmer and black and white") == {"warmth": 0.35, "bw": True}
    assert moretools.photo_ops("fix my photo")["auto"] is True
    assert moretools.app_kind("a discord bot that rolls dice") == "discord"
    assert moretools.app_kind("a firefox add-on that hides ads") == "firefox"
    assert moretools.app_kind("a timer app") == "windows"
    assert "page_job" in (chatfirst.pick_tools("turn my last song into a ringtone") or [])
    assert "redo_last" in (chatfirst.pick_tools("again but darker") or [])
    assert agent.wants("make it again but darker")
    assert "redo_last" in agent.KINDS["gpu"][1]


def test_photo_fix_from_the_chat(client, monkeypatch):
    from burrow import agent, studio
    seen = {}

    async def fake_fix(iid, o):
        seen.update(iid=iid, ops=o)
        return {"id": "new"}
    monkeypatch.setattr(studio, "fix", fake_fix)
    monkeypatch.setattr("burrow.moretools.last_picture", lambda cid="": "pic1")
    cid = _new_conv(client)
    out = _run(agent.do("page_job", {"job": "photo_fix", "what": "brighter please"}, {"cid": cid}))
    assert "Started" in out and seen["iid"] == "pic1" and seen["ops"].bright == 0.25


def test_again_but_darker_redoes_the_last_job(client, monkeypatch):
    from burrow import agent, gamemaker, moretools
    bodies = []

    async def fake_icons(body):
        bodies.append(body)
        return {"id": "b1"}
    monkeypatch.setattr(gamemaker, "api_icons", fake_icons)
    cid = _new_conv(client)
    assert "Nothing was made" in _run(agent.do("redo_last", {"change": "darker"}, {"cid": cid}))
    _run(agent.do("page_job", {"job": "icons", "what": "fantasy potions", "items": "red potion"}, {"cid": cid}))
    assert moretools.last_job(cid)["args"]["what"] == "fantasy potions"
    out = _run(agent.do("redo_last", {"change": "again but darker"}, {"cid": cid}))
    assert "Started" in out
    assert bodies[-1].theme == "fantasy potions, darker" and bodies[-1].names == ["red potion"]
    # a failed job isn't remembered as the last one
    assert moretools.changed("make_song", {"idea": "a calm song"}, "same but 20 seconds") == {"idea": "a calm song, 20 seconds",
                                                                                              "seconds": 20}


def test_one_library_lists_everything(client):
    from burrow import db, video
    pic = db.add_image("lib-pic-1.png", 512, 512, "a red fox in the library test", {})
    r = client.get("/api/library").json()
    assert set(r["counts"]) == {"picture", "clip", "sound", "studio", "3d", "page", "file"}  # v1.3.1 pages + documents too
    ats = [i["at"] for i in r["items"]]
    assert ats == sorted(ats, reverse=True)
    sounds = client.get("/api/library?kind=sound").json()["items"]
    assert sounds and all(i["kind"] == "sound" for i in sounds)
    assert any(i["title"] == "Test song" for i in sounds)
    found = {i["title"] for i in client.get("/api/library?q=test%20song").json()["items"]}
    assert {"Test song", "Ringtone: Test song"} <= found
    assert client.get("/api/library?kind=nope").status_code == 200
    assert any(i["id"] == pic["id"] and i["kind"] == "picture" for i in client.get("/api/library?kind=picture").json()["items"])
    assert video  # imported for its table


def test_new_model_alerts(client, monkeypatch):
    from burrow import db, inbox, modelalerts, recommend
    monkeypatch.setenv("BURROW_MODEL_ALERTS", "on")
    data = {"models": {"old": {"role": "chat", "name": "Old", "source": "hf", "size_gb": 4, "why": "old one"}}}

    async def fake_refresh(force=False):
        return data
    monkeypatch.setattr(recommend, "refresh", fake_refresh)
    monkeypatch.setattr(recommend, "installed", lambda m: None)
    monkeypatch.setattr(recommend, "_fit", lambda m, ctx, b: "too_big" if m["name"] == "Huge" else "fits")
    monkeypatch.setattr(modelalerts, "_budget", lambda: (20000, "Test card"))
    db.set_setting("model_alerts_state", {})
    assert _run(modelalerts.check()) == []  # the first look only learns the list
    assert "old" in db.get_setting("model_alerts_state")["seen"]
    data["models"]["new"] = {"role": "image", "name": "New One", "source": "hf", "size_gb": 6, "why": "sharp pictures"}
    data["models"]["huge"] = {"role": "chat", "name": "Huge", "source": "hf", "size_gb": 90, "why": "big"}
    assert _run(modelalerts.check()) == []  # once a week
    made = _run(modelalerts.check(force=True))
    assert [m["title"] for m in made] == ["New model that fits your PC: New One"]
    assert "Nothing downloads by itself" in made[0]["body"] and "Test card" in made[0]["body"]
    assert _run(modelalerts.check(force=True)) == []  # each model once
    note = _run(inbox.answer(made[0]["id"], "Show me"))["note"]
    assert "Recommended setups" in note
    db.set_setting("online_checks", "off")
    try:
        assert _run(modelalerts.check(force=True)) == []
    finally:
        db.set_setting("online_checks", "updates")
