"""v0.36.0 voices with feeling: a pretend Qwen3-TTS (and torch) in the worker's library folder, the real worker."""
import io
import sys
import time

import pytest
from fastapi.testclient import TestClient

FAKE_TTS = '''
import numpy as np
class Qwen3TTSModel:
    @classmethod
    def from_pretrained(cls, path, **kw):
        m = cls(); m.path = path; return m
    def generate_custom_voice(self, text, language, speaker, instruct=None):
        assert "custom" in self.path
        n = 2400 if not instruct else 4800  # with a feeling: a longer clip, so the test can tell
        return [np.zeros(n, dtype="float32")], 24000
    def create_voice_clone_prompt(self, ref_audio, ref_text=None, x_vector_only_mode=False):
        return {"ref": ref_audio}
    def generate_voice_clone(self, text, language, voice_clone_prompt):
        assert "base" in self.path
        return [np.zeros(7200, dtype="float32")], 24000
'''
FAKE_TORCH = '''
bfloat16 = "bf16"
class cuda:
    @staticmethod
    def empty_cache(): pass
'''


@pytest.fixture(scope="module")
def client():
    from burrow import config, main, voice_plus
    (voice_plus.LIB_DIR / "qwen_tts").mkdir(parents=True, exist_ok=True)
    (voice_plus.LIB_DIR / "qwen_tts" / "__init__.py").write_text(FAKE_TTS)
    (voice_plus.LIB_DIR / "torch").mkdir(parents=True, exist_ok=True)
    (voice_plus.LIB_DIR / "torch" / "__init__.py").write_text(FAKE_TORCH)
    for k in voice_plus.REPOS:
        (voice_plus.ROOT / k).mkdir(parents=True, exist_ok=True)
        (voice_plus.ROOT / k / "config.json").write_text("{}")
    old = config.COMFY_PYTHON
    config.COMFY_PYTHON = sys.executable
    with TestClient(main.app) as c:
        yield c
    config.COMFY_PYTHON = old


def test_feeling_and_chunks():
    from burrow import voice_plus
    assert "Whispering" in voice_plus.feeling_for("she whispered his name")
    assert "Shouting" in voice_plus.feeling_for('"Get out!" he yelled.')
    assert voice_plus.feeling_for("It was a quiet day.") == ""
    parts = voice_plus.chunks("First line. Second line.\n\n" + "A long sentence here. " * 40 + "\n\n<picture>x</picture>")
    assert parts[0] == "First line. Second line." and all(len(p) <= 400 for p in parts) and len(parts) > 3


def test_character_voice_with_feeling(client, monkeypatch):
    from burrow import db, voice_plus
    async def roomy():
        return 20000
    monkeypatch.setattr(voice_plus.engine, "_free_mb", roomy)
    ch = client.post("/api/characters", json={"name": "Mara"}).json()
    client.put(f"/api/characters/{ch['id']}", json={**ch, "voice": {"feeling": {"speaker": "Vivian", "style": "bright"}}})
    assert voice_plus.voice_of(ch["id"])["speaker"] == "Vivian"
    assert client.get("/api/voice/feeling").json()["installed"]
    r = client.post("/api/voice/speak", json={"text": "Hello there!! We made it!", "character_id": ch["id"]})
    assert r.status_code == 200 and r.headers["x-voice"] == "feeling", r.text
    import soundfile as sf
    data, rate = sf.read(io.BytesIO(r.content))
    assert rate == 24000 and len(data) == 4800  # the "excited" style went along
    assert voice_plus.engine.running()
    # a copied voice
    wav = io.BytesIO()
    import numpy as np
    sf.write(wav, np.zeros(48000, dtype="float32"), 24000, format="WAV")
    s = client.post("/api/voice/feeling/sample", content=wav.getvalue()).json()
    assert s["sample"].endswith(".wav")
    db.update_character(ch["id"], {"voice": {"feeling": {"sample": s["sample"], "sample_text": "hi"}}})
    r = client.post("/api/voice/speak", json={"text": "Copied voice.", "character_id": ch["id"]})
    assert r.headers["x-voice"] == "feeling" and len(sf.read(io.BytesIO(r.content))[0]) == 7200
    # a picture job takes the VRAM back
    from burrow.vram import swapper
    client.portal.call(swapper.make_room_for_image, 1000, 500, "Picture")
    assert not voice_plus.engine.running()


def test_no_room_falls_back_to_the_normal_voice(client, monkeypatch):
    from burrow import voice, voice_plus
    async def tight():
        return 1000
    monkeypatch.setattr(voice_plus.engine, "_free_mb", tight)
    import numpy as np

    class K:
        def create(self, text, voice, speed, lang):
            return np.zeros(100, dtype="float32"), 24000
    monkeypatch.setattr(voice, "_kokoro", lambda: K())
    ch = client.post("/api/characters", json={"name": "Tom", "voice": {"feeling": {"speaker": "Ryan"}}}).json()
    from burrow import db
    db.update_character(ch["id"], {"voice": {"feeling": {"speaker": "Ryan"}}})
    r = client.post("/api/voice/speak", json={"text": "Hi.", "character_id": ch["id"]})
    assert r.status_code == 200 and r.headers["x-voice"] == "plain"


def test_audiobook_plain_voice(client, monkeypatch):
    from burrow import db, voice
    import numpy as np

    class K:
        def create(self, text, voice, speed, lang):
            return np.zeros(2400, dtype="float32"), 24000
    monkeypatch.setattr(voice, "_kokoro", lambda: K())
    monkeypatch.setattr(voice, "installed", lambda part: True)
    c = client.post("/api/conversations", json={"title": "Night Road"}).json()
    db.add_message(c["id"], "user", "go")
    db.add_message(c["id"], "assistant", "The road was dark. She ran.\n\nThen the dawn came.")
    b = client.post("/api/audiobooks", json={"kind": "conversations", "id": c["id"]}).json()
    deadline = time.time() + 20
    while time.time() < deadline:
        b = client.get(f"/api/audiobooks/{b['id']}").json()
        if b["state"] != "working":
            break
        time.sleep(0.1)
    assert b["state"] == "done", b
    assert b["total"] == 2
    r = client.get(f"/api/audiobooks/{b['id']}/file")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
    assert 'Night%20Road.mp3' in r.headers["content-disposition"]
