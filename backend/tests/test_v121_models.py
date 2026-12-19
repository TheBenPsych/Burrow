"""v1.2.1 (batch 27, release 3): Anima Turbo trial, LTX-2.5 clips with sound, character voices with moods."""
import asyncio

from tests.test_longclip import INFO

UI = {"nodes": [
    {"id": 1, "type": "UNETLoader", "widgets_values": ["ltx-2.5-22b.safetensors", "default"]},
    {"id": 3, "type": "CLIPLoader", "widgets_values": ["gemma4.safetensors", "stable_diffusion", "default"]},
    {"id": 4, "type": "VAELoader", "widgets_values": ["ltx-vae.safetensors"]},
    {"id": 5, "type": "LoadImage", "widgets_values": ["demo.png", "image"]},
    {"id": 12, "type": "CLIPTextEncode", "title": "Positive", "widgets_values": ["demo words"],
     "inputs": [{"name": "clip", "link": 32}]},
    {"id": 16, "type": "Wan22ImageToVideoLatent", "widgets_values": [1248, 704, 121, 1],
     "inputs": [{"name": "vae", "link": 33}, {"name": "start_image", "link": 34}]},
    {"id": 17, "type": "KSampler", "widgets_values": [43, "fixed", 8],
     "inputs": [{"name": "model", "link": 35}, {"name": "positive", "link": 36}, {"name": "latent_image", "link": 37}]},
    {"id": 20, "type": "SaveVideo", "widgets_values": ["video/ltx"], "inputs": [{"name": "video", "link": 38}]},
], "links": [[32, 3, 0, 12, 1, "CLIP"], [33, 4, 0, 16, 0, "VAE"], [34, 5, 0, 16, 1, "IMAGE"], [35, 1, 0, 17, 0, "MODEL"],
             [36, 12, 0, 17, 1, "CONDITIONING"], [37, 16, 0, 17, 2, "LATENT"], [38, 17, 0, 20, 0, "LATENT"]]}


def test_sound_clip_shots_and_workflow():
    from burrow import soundclip
    assert soundclip.shots_prompt("Rain at night.", ["she looks up", ""]) == "Rain at night."  # one shot: plain
    p = soundclip.shots_prompt("Rain at night.", ["she looks up.", "thunder", "she runs", "door", "too many"])
    assert p == "Rain at night.\nShot 1: she looks up. Shot 2: thunder. Shot 3: she runs. Shot 4: door."
    api = soundclip.build(UI, INFO, {"image": "in.png", "prompt": p, "seed": 7, "prefix": "burrow-sound/x"})
    by = {n["class_type"]: n["inputs"] for n in api.values()}
    assert by["LoadImage"]["image"] == "in.png" and by["CLIPTextEncode"]["text"] == p
    assert by["KSampler"]["seed"] == 7 and by["SaveVideo"]["filename_prefix"] == "burrow-sound/x"
    assert by["UNETLoader"]["unet_name"] == "ltx-2.5-22b.safetensors"  # the template's own files stay


def test_anima_plain_workflow_and_template():
    from burrow import animatrial
    from burrow.engine_jobs import JobError
    files = {"model": "anima-turbo.safetensors", "reader": "qwen_3_06b_base.safetensors", "vae": "qwen_image_vae.safetensors"}
    info = {**INFO, "CLIPLoader": {"input": {"required": {"clip_name": [["t"]], "type": [["stable_diffusion", "anima"]]}}}}
    api = animatrial.build(None, info, files, "1girl, smile", 5, "burrow-anima/x")
    ks = api["7"]["inputs"]
    assert api["2"]["inputs"]["type"] == "anima" and ks["cfg"] == 1.0 and ks["steps"] == 10 and ks["seed"] == 5
    assert api["4"]["inputs"]["text"] == "1girl, smile" and api["1"]["inputs"]["unet_name"] == files["model"]
    try:
        animatrial.build(None, INFO, files, "x", 1, "p")  # an engine with no Anima reader says so
        raise AssertionError("should refuse")
    except JobError as e:
        assert e.code == "old_engine"
    ui = {**UI, "nodes": [{**n, "type": "SaveImage"} if n["type"] == "SaveVideo" else n for n in UI["nodes"]]}
    info = {**INFO, "SaveImage": {**INFO["SaveVideo"], "input": {"required": {"images": ["LATENT"],
                                                                              "filename_prefix": ["STRING", {}]}}}}
    api = animatrial.build(ui, info, files, "1girl", 3, "burrow-anima/y")  # the engine's own template
    by = {n["class_type"]: n["inputs"] for n in api.values()}
    assert by["UNETLoader"]["unet_name"] == files["model"] and by["CLIPLoader"]["clip_name"] == files["reader"]
    assert by["CLIPTextEncode"]["text"] == "1girl" and by["KSampler"]["seed"] == 3


def test_anima_paths_from_the_repo(monkeypatch):
    from burrow import animatrial, hf

    async def tree(repo):
        return [{"type": "file", "path": "split_files/diffusion_models/anima-base-v1.0.safetensors"},
                {"type": "file", "path": "split_files/diffusion_models/anima-turbo-v1.3.safetensors"},
                {"type": "file", "path": "split_files/text_encoders/qwen_3_06b_base.safetensors"},
                {"type": "file", "path": "split_files/vae/qwen_image_vae.safetensors"}]
    monkeypatch.setattr(hf, "repo_tree", tree)
    asyncio.run(animatrial.resolve_paths())
    assert animatrial.KIT.files["model"]["path"].endswith("anima-turbo-v1.3.safetensors")
    assert animatrial.KIT.files["model"]["file"] == "anima-turbo-v1.3.safetensors"


def test_anima_pairs_fill_in():
    from fastapi.testclient import TestClient

    from burrow import animatrial, db, main
    client = TestClient(main.app)
    db.set_setting(animatrial.KEY, {"pairs": [{"prompt": "a", "anima": "i1", "current_job": "j1"}]})
    animatrial.on_picture_job({"id": "j1", "state": "done", "params": {"anima_pair": 0}, "images": [{"id": "i2"}]})
    assert animatrial.results()["pairs"][0]["current"] == "i2"
    animatrial.on_picture_job({"id": "j9", "state": "done", "params": {}, "images": [{"id": "i3"}]})  # not the trial
    assert client.post("/api/anima/keep").json()["results"]["decision"] == "kept"


def test_auto_voices_and_moods(monkeypatch):
    from burrow import db, helper, voice_plus
    a = db.create_character({"name": "Mira", "avatar": "🙂", "description": "A shy girl from Japan, she is kind.",
                             "system_prompt": "", "greeting": ""})
    b = db.create_character({"name": "Old Tom", "avatar": "🙂", "description": "An old grumpy man, he fixes boats.",
                             "system_prompt": "", "greeting": ""})
    fa, fb = voice_plus.auto_voice(a), voice_plus.auto_voice(b)
    assert fa["speaker"] == "Ono_Anna" and "shy" in fa["style"] and fa["auto"]
    assert fb["speaker"] == "Uncle_Fu" and "grumpy" in fb["style"]
    assert db.get_character(a["id"])["voice"]["feeling"]["speaker"] == "Ono_Anna"  # saved: always the same voice
    assert voice_plus.parse_moods("<think>x</think>1: happy\n2) furious\n3: banana\n9: sad", 3)[2] == ""

    def fake_quick(stream):
        async def go(msgs, opts):
            yield {"type": "token", "text": "1: sad\n2: angry" if "cried" in msgs[0]["content"] else "nothing"}
        return go
    monkeypatch.setattr(helper, "quick", fake_quick)
    got = asyncio.run(voice_plus.moods_for(["She cried.", "He shouted.", "Hi."], batch=2))
    assert got[0] == voice_plus.MOODS["sad"] and got[1] == voice_plus.MOODS["angry"]
    assert got[2] == voice_plus.feeling_for("Hi.")  # its own words when the model gives nothing
