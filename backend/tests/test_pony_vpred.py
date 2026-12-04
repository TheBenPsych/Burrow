"""v0.52.0: Pony and v-prediction models work without any setup (no node graphs)."""
import json
import struct
import uuid


def _ck(name, **meta):
    return {"id": f"ck-{uuid.uuid4().hex[:6]}", "kind": "checkpoint", "repo": "local", "name": name,
            "files": [f"{name}.safetensors"], "size_bytes": 1, "meta": {"family": "sdxl", **meta}}


def test_sdxl_file_without_vae_needs_the_sdxl_vae_not_flux():
    from burrow import images
    need = images.missing_helpers("sdxl", _ck("pony no vae", has_vae=False))
    assert "ae" not in need and need in ([], ["sdxl_vae"])
    assert images.missing_helpers("sdxl", _ck("normal")) == []


def test_pony_found_by_odd_names_and_gets_source_tags():
    from burrow import families, lineage, pictures
    assert lineage.tree(_ck("autismmixSDXL_autismmixPony")) == "pony"
    assert lineage.tree(_ck("AutismMix Confetti")) == "pony"
    assert "source_anime" in families.STYLES["pony"]["prefix"]
    assert pictures.pick_style(_ck("autismmix confetti")) == "pony"
    assert pictures.pick_style(_ck("CyberRealistic Pony")) == "pony_real"
    assert "source_anime" in families.STYLES["pony_real"]["negative"]


def test_vpred_found_by_name_and_inside_the_file(tmp_path, monkeypatch):
    from burrow import config, lineage
    assert lineage.is_vpred(_ck("noobaiXLNAIXL_vPred10Version"))
    assert not lineage.is_vpred(_ck("JANKU v5"))
    assert not lineage.is_vpred({**_ck("noob vpred"), "kind": "lora"})
    # a file whose name says nothing but carries the v_pred marker
    monkeypatch.setattr(config, "kind_dir", lambda kind: tmp_path)
    head = json.dumps({"v_pred": {"dtype": "F32", "shape": [], "data_offsets": [0, 0]}}).encode()
    (tmp_path / "merge.safetensors").write_bytes(struct.pack("<Q", len(head)) + head)
    assert lineage.is_vpred(_ck("merge"))


def test_vpred_drawing_and_training_settings():
    from burrow import families, training
    base = {"family": "sdxl", "loader": "checkpoint", "model_file": "m.safetensors", "text_encoders": [],
            "loras": [], "prompt": "1girl", "negative": "", "width": 1024, "height": 1024, "batch": 1, "steps": 20,
            "cfg": 5, "sampler": "euler", "scheduler": "normal", "seed": 1, "clip_skip": 2, "prefix": "t"}
    plain = json.dumps(families.build_workflow(base))
    assert "ModelSamplingDiscrete" not in plain
    wf = families.build_workflow({**base, "vpred": True})
    node = next(n for n in wf.values() if n["class_type"] == "ModelSamplingDiscrete")
    assert node["inputs"]["sampling"] == "v_prediction" and node["inputs"]["zsnr"] is True
    s = {"settings": {"rank": 16, "alpha": 8, "learning_rate": 1e-4, "steps": 100, "optimizer": "AdamW8bit"},
         "trigger": "t", "name": "x", "vpred": True}
    from pathlib import Path
    cmd = training.trainer.command(s, Path("run"), Path("base.safetensors"), [])
    assert "--v_parameterization" in cmd and "--zero_terminal_snr" in cmd
    cmd = training.trainer.command({**s, "vpred": False}, Path("run"), Path("base.safetensors"), [])
    assert "--v_parameterization" not in cmd
