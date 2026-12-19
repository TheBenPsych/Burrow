"""The SDXL look trainer can be set up in the Windows app (sdxltrain.py), and the songs kit points at the renamed repo."""
from pathlib import Path

REQS = """accelerate==1.15.0
transformers==5.17.0
diffusers[torch]==0.40.0
# albumentations==1.3.0
opencv-python==4.10.0.84; platform_machine != "ARM64"
bitsandbytes
torch==2.9.0
torchvision
tensorboard; platform_machine != "ARM64"
numpy
# <=2.0
-e .
"""


def test_requirements_drop_torch_and_editable_and_go_headless():
    from burrow import sdxltrain
    got = sdxltrain.wanted_requirements(REQS)
    assert "accelerate==1.15.0" in got and "diffusers[torch]==0.40.0" in got and "bitsandbytes" in got
    assert 'opencv-python-headless==4.10.0.84; platform_machine != "ARM64"' in got
    assert not any(x.startswith(("torch", "-e", "#")) for x in got)
    assert "numpy" in got and len(got) == 7


def test_python_and_env_follow_the_trainer_venv(monkeypatch, tmp_path):
    from burrow import config, sdxltrain, training
    monkeypatch.setattr(training, "TRAINER_DIR", tmp_path / "sd-scripts")
    monkeypatch.setattr(training, "TRAINER_SCRIPT", str(tmp_path / "sd-scripts" / "sdxl_train_network.py"))
    monkeypatch.setattr(training, "TRAINER_PYTHON", str(tmp_path / "train-venv" / "python"))
    monkeypatch.setattr(config, "COMFY_PYTHON", str(tmp_path / "comfy" / "python"))
    # no venv (the Windows app): the picture engine's Python, with the trainer's parts first on the path
    assert sdxltrain.python() == str(tmp_path / "comfy" / "python")
    assert sdxltrain.env() == {} and not sdxltrain.parts_ok() and not training.installed()
    (tmp_path / "sd-scripts" / "burrow-lib").mkdir(parents=True)
    Path(training.TRAINER_SCRIPT).write_text("print('train')")
    pp = sdxltrain.env()["PYTHONPATH"]
    assert str(tmp_path / "sd-scripts") in pp and str(tmp_path / "sd-scripts" / "burrow-lib") in pp
    monkeypatch.setattr("burrow.voice_plus.engine_python", lambda: "comfy-0.49+cu13")
    assert not sdxltrain.parts_ok()  # set up for another picture engine: set up again
    (tmp_path / "sd-scripts" / "burrow-lib" / sdxltrain.NOTE).write_text("comfy-0.49+cu13")
    assert sdxltrain.parts_ok() and training.installed()
    # its own venv (Docker): that Python, nothing added to the path
    venv = Path(training.TRAINER_PYTHON)
    venv.parent.mkdir(parents=True)
    venv.write_text("")
    assert sdxltrain.python() == str(venv) and sdxltrain.env() == {}


def test_overview_offers_the_setup_only_in_the_windows_app(monkeypatch):
    from fastapi.testclient import TestClient

    from burrow import config, main
    with TestClient(main.app) as c:
        t = c.get("/api/training").json()["sdxl_trainer"]
        assert t["can_install"] == bool(config._NATIVE) and t["state"] in ("idle", "done", "error")
        monkeypatch.setattr(config, "_NATIVE", False)
        r = c.post("/api/training/sdxl/install")
        assert r.status_code == 400 and "Update Burrow" in r.json()["detail"]


def test_songs_kit_uses_the_renamed_repo():
    from burrow import music
    f = music.SONG.files["aio"]
    assert f["repo"] == "Comfy-Org/ACE-Step-1.5"
    assert f["path"] == "checkpoints/ace_step_1.5_turbo_aio.safetensors"
    assert f["file"] == "ace_step_1.5_turbo_aio.safetensors"  # same name on disk: nothing downloads again


def _wav(rate=24000, seconds=2):
    import io
    import math
    import struct
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 10))) for i in range(rate * seconds)))
    return buf.getvalue()


def test_talk_to_type_decodes_without_faster_whispers_decoder(monkeypatch):
    """faster-whisper 1.2.1 passes metadata_errors= to av.open, which PyAV 17+ refuses: Burrow decodes itself."""
    from burrow import voice
    audio = voice.decode_audio(_wav())
    assert audio.dtype.name == "float32" and audio.shape == (32000,) and 0.2 < float(abs(audio).max()) < 0.3
    seen = {}

    class Model:
        def transcribe(self, a, **kw):
            seen["audio"] = a

            class Info:
                language = "en"
            return iter([]), Info()
    monkeypatch.setattr(voice, "_whisper", lambda: Model())
    out = voice.transcribe(_wav(), "en")
    assert out["language"] == "en" and seen["audio"].shape == (32000,)
