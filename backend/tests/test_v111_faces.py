"""v1.1.1 (batch 27, release 2): reference pictures for untrained characters, look bank offers training at 15."""
from pathlib import Path


def _img(name="ref.png"):
    from PIL import Image

    from burrow import config, db
    f = config.GALLERY_DIR / name
    f.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), "white").save(f)
    return db.add_image(f.name, 64, 64, "x", {})


def _char(name, portrait=""):
    from burrow import db
    c = db.create_character({"name": name, "avatar": "🙂", "description": "", "system_prompt": "", "greeting": ""})
    return db.update_character(c["id"], {"look": "short red hair, green eyes", **({"portrait": portrait} if portrait else {})})


def test_reference_plan_for_untrained_characters(monkeypatch):
    from burrow import db, editor, pictures, refpics, training
    img = _img("ref-a.png")
    c = _char("Refa", img["id"])
    conv = db.create_conversation("Refs", None, "")
    monkeypatch.setattr(pictures, "pick_model", lambda conv, ids=None, text="": {"id": "zimage", "meta": {"family": "zimage"}})
    monkeypatch.setattr(pictures, "wants_tags", lambda m: False)
    monkeypatch.setattr(editor, "ready", lambda engine="qwen": True)
    monkeypatch.setattr(training, "trained_lora", lambda c, mid=None: None)
    p = refpics.plan(conv, "Refa", "walking in the rain")
    assert p["refs"] == [img["id"]] and p["character_ids"] == [c["id"]]
    assert p["prompt"].startswith("walking in the rain. Picture 1 shows Refa.")
    assert refpics.plan(conv, "", "a forest") is None  # nobody named: drawn as usual
    monkeypatch.setattr(pictures, "wants_tags", lambda m: True)
    assert refpics.plan(conv, "Refa", "x") is None  # tag models keep their own way
    monkeypatch.setattr(pictures, "wants_tags", lambda m: False)
    monkeypatch.setattr(editor, "ready", lambda engine="qwen": False)
    assert refpics.plan(conv, "Refa", "x") is None  # no editor: nothing downloaded by itself
    monkeypatch.setattr(editor, "ready", lambda engine="qwen": True)
    monkeypatch.setattr(training, "trained_lora", lambda c, mid=None: {"id": "lora"})
    assert refpics.plan(conv, "Refa", "x") is None  # a trained look wins
    db.set_setting("story_refs", False)
    try:
        monkeypatch.setattr(training, "trained_lora", lambda c, mid=None: None)
        assert refpics.plan(conv, "Refa", "x") is None
    finally:
        db.set_setting("story_refs", True)


def test_chat_picture_goes_to_the_editor_and_back(monkeypatch):
    from burrow import db, editor, images, pictures, refpics
    img = _img("ref-b.png")
    _char("Refb", img["id"])
    conv = db.create_conversation("Refs 2", None, "")
    msg = db.add_message(conv["id"], "assistant", "Here")
    pic = pictures._add(conv["id"], msg["id"], 0, "at the beach", "Refb")
    monkeypatch.setattr(refpics, "plan", lambda conv, who, prompt: {"refs": [img["id"]], "character_ids": ["c"], "prompt": "p"})
    started = {}

    def fake_start(p):
        started.update(p)
        job = {"id": "edit1", "state": "queued", "params": p, "image": None}
        editor.manager.jobs["edit1"] = job
        return job

    monkeypatch.setattr(editor.manager, "start", fake_start)
    monkeypatch.setattr(images.manager, "start", lambda p: (_ for _ in ()).throw(AssertionError("not the editor")))
    got = pictures._start(pic, conv)
    assert got["job_id"] == "edit1" and started["refs"] == [img["id"]] and started["from_chat"]
    out = _img("edit-out.png")
    editor.manager.jobs["edit1"].update(state="done", image=out)
    editor.manager.tell(editor.manager.jobs["edit1"])
    assert pictures.get(pic["id"])["image_ids"] == [out["id"]]
    assert pictures.live(pictures.get(pic["id"]))["image_ids"] == [out["id"]]
    editor.manager.jobs.pop("edit1", None)


def test_first_picture_becomes_the_reference(monkeypatch):
    from burrow import db, helpful, refpics
    c = _char("Refc")
    img = _img("first.png")
    notes = []
    monkeypatch.setattr(helpful, "note_now", lambda *a, **k: notes.append(a))
    refpics.on_picture_job({"id": "j1", "state": "done", "params": {"character_ids": [c["id"]]}, "images": [img]})
    assert db.get_character(c["id"])["portrait"] == img["id"]
    other = _img("second.png")
    refpics.on_picture_job({"id": "j2", "state": "done", "params": {"character_ids": [c["id"]]}, "images": [other]})
    assert db.get_character(c["id"])["portrait"] == img["id"]  # never replaced by itself


def test_look_bank_offers_a_first_look_at_15(monkeypatch):
    from burrow import db, helpful, inbox, lookbank
    c = _char("Bankd")
    banks = lookbank._all()
    ids = [_img(f"bank{i}.png")["id"] for i in range(15)]
    banks[c["id"]] = [{"id": i, "score": 90, "prompt": f"p{i}", "at": 0} for i in ids]
    db.set_setting(lookbank.KEY, banks)
    assert lookbank.needed(c) == 15 and lookbank.needed({**c, "trained": {"lora_id": "x"}}) == 30
    assert lookbank.train_minutes(15) >= 5
    cards, notes = [], []
    monkeypatch.setattr(inbox, "add", lambda *a, **k: cards.append(a) or {"id": "i"})
    monkeypatch.setattr(lookbank, "chat_of", lambda iid: "chat1")
    monkeypatch.setattr(helpful, "note_now", lambda cid, text, opts=None, kind="note": notes.append((cid, text, opts)))
    assert lookbank.maybe_offer(c["id"], ids[0])
    assert cards and "minutes" in cards[0][2]
    assert notes[0][0] == "chat1" and notes[0][2][0]["do"] == {"type": "lookbank_train", "value": c["id"]}
    assert lookbank.maybe_offer(c["id"], ids[0]) is None  # once a month


FAKE_TRAIN = r'''
import sys, time
from pathlib import Path
args = dict(a[2:].split("=", 1) for a in sys.argv[1:] if a.startswith("--") and "=" in a)
steps = int(args["max_train_steps"])
for i in range(1, steps + 1):
    sys.stderr.write(f"\rsteps:  {i * 100 // steps:3d}%|###   | {i}/{steps} [00:01<00:00,  1.50s/it, avr_loss=0.1]")
sys.stderr.write("\n")
out = Path(args["output_dir"]); out.mkdir(parents=True, exist_ok=True)
(out / (args["output_name"] + ".safetensors")).write_bytes(b"raw")
(out.parent / "seen.txt").write_text(" ".join(sys.argv[1:]))
'''


def test_zimage_look_trains_with_musubi(monkeypatch, tmp_path):
    import asyncio
    import sys

    from burrow import config, db, training, zimagetrain
    src = tmp_path / "musubi" / "src" / "musubi_tuner"
    (src / "networks").mkdir(parents=True)
    (src / "zimage_cache_latents.py").write_text("print('caching latents')")
    (src / "zimage_cache_text_encoder_outputs.py").write_text("print('caching text')")
    (src / "zimage_train_network.py").write_text(FAKE_TRAIN)
    (src / "networks" / "convert_lora.py").write_text(
        "import sys, shutil\nargs = dict(a[2:].split('=', 1) for a in sys.argv[1:])\nshutil.copy(args['input'], args['output'])")
    monkeypatch.setenv("BURROW_MUSUBI_DIR", str(tmp_path / "musubi"))
    monkeypatch.setenv("BURROW_MUSUBI_PYTHON", sys.executable)
    monkeypatch.setattr(zimagetrain, "SRC", tmp_path / "musubi" / "src")
    monkeypatch.setattr(zimagetrain, "ADAPTER", tmp_path / "musubi" / "adapter" / zimagetrain.ADAPTER_FILE)
    zimagetrain.ADAPTER.parent.mkdir(parents=True)
    zimagetrain.ADAPTER.write_bytes(b"a")
    model = {"id": "zt", "name": "Z-Image Turbo", "kind": "diffusion_model", "files": ["z_image_turbo_bf16.safetensors"],
             "meta": {"family": "zimage"}}
    assert zimagetrain.trainable(model) and zimagetrain.ready(model) and zimagetrain.is_turbo(model)
    assert not zimagetrain.trainable({**model, "files": ["z_image_turbo_int8_convrot.safetensors"]})
    monkeypatch.setattr(zimagetrain, "files_for", lambda m: {"dit": tmp_path / "dit.st", "vae": tmp_path / "vae.st",
                                                            "te": tmp_path / "te.st"})
    c = _char("Zeta")
    run = tmp_path / "run"
    (run / "out").mkdir(parents=True)
    s = {"character_id": c["id"], "name": "Zeta", "trigger": "zeta_look", "image_count": 12, "progress": {},
         "settings": {**training.DEFAULTS, "steps": 300, "rank": 16, "alpha": 8, "batch": 1, "resolution": 1024,
                      "learning_rate": 1e-4, "strength": 1.0}}
    monkeypatch.setattr(training.trainer, "save", lambda s: None)
    monkeypatch.setattr(training.trainer, "_finish", lambda s, c, m, out: s.update(done_file=str(out)))
    from burrow import hold
    try:
        with open(tmp_path / "log.txt", "w") as log:
            asyncio.run(training.trainer._run_zimage(s, c, model, run, log))
    finally:
        hold.release()  # the real run lets the graphics card go in _run; this test calls the step directly
    assert s["done_file"].endswith("zeta_look.safetensors") and Path(s["done_file"]).read_bytes() == b"raw"
    seen = (run / "seen.txt").read_text()
    assert "--network_module=networks.lora_zimage" in seen and "--fp8_base" in seen
    assert f"--base_weights={zimagetrain.ADAPTER}" in seen and "--save_every_n_steps=100" in seen
    toml = zimagetrain.dataset_toml(run / "img", run / "cache", 1024, 1)
    assert 'image_directory = "' in toml and "resolution = [1024, 1024]" in toml
    assert zimagetrain.caption(c, {"prompt": "(red coat:1.2), walking in snow"}, "zeta_look").startswith("a photo of zeta_look,")
