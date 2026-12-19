"""Batch 6: read aloud and talk to type. The real voice models are big downloads, so these tests use stand-ins."""

import io
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


class FakeKokoro:
    calls: list = []

    def create(self, text, voice, speed=1.0, lang="en-us"):
        FakeKokoro.calls.append((text, voice, speed, lang))
        return np.zeros(2400, dtype=np.float32) + 0.1, 24000

    def get_voices(self):
        return ["af_heart", "bm_george", "jf_alpha"]


class Seg:
    def __init__(self, t):
        self.text = t


class Info:
    language = "en"


class FakeWhisper:
    def transcribe(self, audio, language=None, vad_filter=True, beam_size=1):
        assert audio.dtype.name == "float32" and audio.shape == (1600,)  # decoded by Burrow (v1.3.x)
        return iter([Seg(" Hello there,"), Seg(" fox. ")]), Info()


@pytest.fixture
def engines(monkeypatch):
    from burrow import voice
    monkeypatch.setitem(voice._engines, "tts", FakeKokoro())
    monkeypatch.setitem(voice._engines, "stt", FakeWhisper())
    FakeKokoro.calls.clear()
    yield
    voice._engines.clear()


def test_status_before_install(client):
    st = client.get("/api/voice").json()
    assert st["tts"]["installed"] is False and st["stt"]["installed"] is False
    assert any(v["id"] == "af_heart" for v in st["voices"])
    r = client.post("/api/voice/speak", json={"text": "hi"})
    assert r.status_code == 409 and "Install" in r.json()["detail"]


def test_speak_uses_character_voice(client, engines):
    ch = client.post("/api/characters", json={"name": "Narrator Ned", "voice": {"id": "bm_george", "speed": 0.9}}).json()
    assert ch["voice"] == {"id": "bm_george", "speed": 0.9}
    r = client.post("/api/voice/speak", json={"text": "**Hello** _there_.\n```code```", "character_id": ch["id"]})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(r.content)) as w:
        assert w.getframerate() == 24000 and w.getnframes() == 2400
    assert FakeKokoro.calls[-1] == ("Hello there.", "bm_george", 0.9, "en-gb")
    # no character: the default voice
    client.put("/api/voice/settings", json={"default": {"id": "af_heart", "speed": 1.2}, "auto_read": True})
    client.post("/api/voice/speak", json={"text": "Hi"})
    assert FakeKokoro.calls[-1] == ("Hi", "af_heart", 1.2, "en-us")
    st = client.get("/api/voice").json()
    assert st["auto_read"] is True and [v["id"] for v in st["voices"]] == ["af_heart", "bm_george"]
    assert client.post("/api/voice/speak", json={"text": "x", "voice": "../etc"}).status_code == 400
    assert client.post("/api/voice/speak", json={"text": "```only code```"}).status_code == 400
    client.delete(f"/api/characters/{ch['id']}")


def test_transcribe(client, engines):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 1600)
    r = client.post("/api/voice/transcribe", content=buf.getvalue())
    assert r.status_code == 200, r.text
    assert r.json()["text"] == "Hello there, fox."
    assert client.post("/api/voice/transcribe", content=b"x").status_code == 400


def test_free_memory_unloads_voice(client, engines):
    import time
    from burrow import busy, comfy, editor, engine_jobs, images, video, voice_plus
    end = time.time() + 60  # jobs from the tests before (talking clips, sounds) may still be finishing on a slow runner
    while busy.gpu_jobs() and time.time() < end:
        time.sleep(0.2)
    r = client.post("/api/memory/free")
    still = {"images": [(j["state"], j["status"], j["params"].get("prompt", "")[:50]) for j in images.manager.jobs.values()],
             "video": [(j["state"], j.get("status")) for j in video.manager.jobs.values()],
             "editor": editor.manager.busy(), "engines": [(j["state"], j["label"]) for j in engine_jobs.manager.jobs.values()],
             "comfy": comfy.manager.busy, "book": voice_plus.book_on_gpu()}
    if r.status_code != 200:  # say in full what was still busy (an assert message gets cut short)
        import pytest
        pytest.fail(f"{r.text} {still}")
    assert "voice" in r.json()["freed"], (r.text, still)


def test_speakable_strips_markdown():
    from burrow.voice import speakable
    assert speakable("# Title\n- one\n> quote [link](http://x) `x` ![img](a.png)") == "Title one quote link x"
    assert speakable('Here it is. <artifact id="a" type="html"><p>hi</p></artifact> Done.') == "Here it is. Done."
