"""v1.0.4: fixes from the methods check-up (faster picture engine, MTP retried, why one lane, helper on the second
lane, 8-bit chat memory for expert models, lighter picture picks on 32 GB PCs)."""
import time
from pathlib import Path


def _engine(root: Path, cuda: str, tag: str = "0.49.1") -> Path:
    tv = root / "python_embeded" / "Lib" / "site-packages" / "torch"
    tv.mkdir(parents=True, exist_ok=True)
    (tv / "version.py").write_text(f"__version__ = '2.14.1+cu{cuda.replace('.', '')}'\ncuda: Optional[str] = '{cuda}'\n")
    (root / "burrow-engine.txt").write_text(tag)
    return root


def test_cuda_line_needs_new_driver_and_rtx(monkeypatch):
    from burrow import desktop
    monkeypatch.delenv("BURROW_PICTURE_CUDA", raising=False)
    assert desktop.parse_driver_line("591.44, 8.6\n") == (591.44, 8.6)
    assert desktop.parse_driver_line("") == (0.0, 0.0)
    assert desktop.cuda_line(591.44, 8.6) == "13"  # RTX 3090, new driver
    assert desktop.cuda_line(566.36, 8.6) == "12"  # driver too old for CUDA 13
    assert desktop.cuda_line(591.44, 6.1) == "12"  # GTX 10-series
    monkeypatch.setenv("BURROW_PICTURE_CUDA", "12")
    assert desktop.cuda_line(591.44, 8.6) == "12"


def test_picture_package_by_cuda_line():
    from burrow import desktop
    assets = [{"name": "ComfyUI_windows_portable_nvidia.7z"}, {"name": "ComfyUI_windows_portable_nvidia_cu126.7z"},
              {"name": "ComfyUI_windows_portable_amd.7z"}]
    e = desktop.ENGINES["pictures"]
    new = desktop.pick_assets({**e, "assets": desktop.PICTURE_ASSETS["13"]}, assets)
    old = desktop.pick_assets({**e, "assets": desktop.PICTURE_ASSETS["12"]}, assets)
    assert [a["name"] for a in new] == ["ComfyUI_windows_portable_nvidia.7z"]
    assert [a["name"] for a in old] == ["ComfyUI_windows_portable_nvidia_cu126.7z"]


def test_engine_cuda_read_from_folder_and_newer(tmp_path, monkeypatch):
    from burrow import desktop
    monkeypatch.setenv("BURROW_PICTURE_CUDA", "13")
    cur = _engine(tmp_path / "cur", "12.6")
    new = _engine(tmp_path / "new", "13.0")
    assert desktop.pictures_cuda(cur) == "12" and desktop.pictures_cuda(new) == "13"
    assert desktop.pictures_build(new) == "0.49.1+cu13"
    assert desktop.pictures_cuda_upgrade(cur) and not desktop.pictures_cuda_upgrade(new)
    assert desktop._newer(new, cur) and not desktop._newer(cur, new)
    assert not desktop._newer(_engine(tmp_path / "older", "13.0", "0.48.0"), cur)
    assert desktop.pictures_cuda(tmp_path / "nothing") == ""


def test_step_speed_and_slower_trial(tmp_path, monkeypatch):
    from burrow import comfy, db, desktop
    assert comfy.step_seconds([0, 30, 31, 32, 33, 34, 35.2]) == 1.0  # first steps (loading) left out
    assert comfy.step_seconds([0, 1, 2]) == 0.0
    wf = {"4": {"class_type": "KSampler", "inputs": {}}, "1": {"class_type": "UNETLoader",
                                                            "inputs": {"unet_name": "z_image_turbo_bf16.safetensors"}}}
    assert comfy.workflow_model(wf) == "z_image_turbo_bf16.safetensors"
    desktop.note_step_speed("z.safetensors", 3.5, build="0.49.1+cu12")
    assert desktop.step_speed("0.49.1+cu12", "z.safetensors") == 3.5
    monkeypatch.setattr(desktop, "comfy_root", lambda: tmp_path / "comfy-portable")
    (tmp_path / "comfy-portable.old").mkdir(parents=True)
    trial = {"tag": "0.49.1+cu13", "old_tag": "0.49.1+cu12", "at": time.time()}
    db.set_setting(desktop.PIC_TRIAL_KEY, trial)
    desktop.pictures_trial_passed("z.safetensors", 5.0)  # slower: kept on trial, marked
    assert desktop.pictures_slower_on_trial()
    assert (tmp_path / "comfy-portable.old").exists()
    db.set_setting(desktop.PIC_TRIAL_KEY, trial)
    desktop.pictures_trial_passed("z.safetensors", 0.7)  # faster: kept, old one removed
    assert db.get_setting(desktop.PIC_TRIAL_KEY, None) is None
    assert not (tmp_path / "comfy-portable.old").exists()


def test_mtp_tried_again_after_days():
    from burrow import db, llm
    db.set_setting(llm.SPEC_OFF, {"m": {"at": time.time(), "n": 1}})
    assert llm.spec_off("m")
    db.set_setting(llm.SPEC_OFF, {"m": {"at": time.time() - 4 * 86400, "n": 1}})
    assert not llm.spec_off("m")
    db.set_setting(llm.SPEC_OFF, {"m": {"at": time.time() - 4 * 86400, "n": 2}})
    assert llm.spec_off("m")  # failed twice: waits 6 days
    db.set_setting("spec_off_models", ["old"])
    assert not llm.spec_off("old")  # the old for-good list gets another try


def test_eight_bit_memory_for_expert_models():
    from burrow import db, llm
    assert llm.eight_bit_memory({"experts": 128})
    assert not llm.eight_bit_memory({"experts": 0})
    db.set_setting(llm.KV_8BIT, False)
    try:
        assert not llm.eight_bit_memory({"experts": 128})
    finally:
        db.set_setting(llm.KV_8BIT, True)


def test_helper_jobs_use_the_second_lane(monkeypatch):
    import asyncio
    from burrow import helper, llm
    monkeypatch.setattr(llm.manager, "state", "ready")
    monkeypatch.setattr(llm.manager, "lanes", 2)
    seen = {}

    async def main_stream(messages, params):
        seen.update(params)
        yield {"type": "token", "text": "ok"}

    async def go():
        return [ev async for ev in helper.quick(main_stream)([{"role": "user", "content": "hi"}], {})]

    assert asyncio.run(go()) == [{"type": "token", "text": "ok"}]
    assert seen == {"lane": "side", "think": False}
    from burrow import goals
    monkeypatch.setattr(goals, "_active", {"g1": 0})  # a project thread is writing: small jobs keep off its lanes
    assert not helper.on_lane()
    monkeypatch.setattr(goals, "_active", {})
    assert helper.on_lane()
    monkeypatch.setattr(llm.manager, "lanes", 1)
    assert not helper.on_lane()


def test_light_picture_picks_on_32_gb():
    from burrow import recommend
    data = {"models": {"zimage-turbo": {"role": "image"}, "zimage-turbo-int8": {"role": "image"},
                       "janku": {"role": "image"}},
            "setups": [{"id": "a", "picks": [{"slot": "image", "model": "zimage-turbo"}],
                        "alternatives": ["zimage-turbo-int8", "janku"]},
                       {"id": "b", "picks": [{"slot": "image", "model": "janku"}], "alternatives": []}]}
    out = recommend.light_picks(data, 32 * 1024)
    assert out["setups"][0]["picks"][0]["model"] == "zimage-turbo-int8"
    assert out["setups"][0]["alternatives"] == ["zimage-turbo", "janku"]
    assert out["setups"][1] == data["setups"][1]
    assert recommend.light_picks(data, 64 * 1024) is data


def test_faster_engine_is_fetched_without_a_timed_picture(tmp_path, monkeypatch):
    """The CUDA 13 engine used to wait for a timed picture; a PC that rarely draws stayed on the slow one."""
    from burrow import config, db, desktop, host
    monkeypatch.setenv("BURROW_PICTURE_CUDA", "13")
    cur = _engine(tmp_path / "comfy-portable", "12.6", desktop.COMFY_VERSION)
    monkeypatch.setattr(desktop, "comfy_root", lambda: cur)
    monkeypatch.setattr(desktop, "installed", lambda name: True)
    monkeypatch.setattr(host, "DESKTOP", True)
    monkeypatch.setattr(config, "COMFY_MAIN", str(cur / "ComfyUI" / "main.py"))
    db.set_setting(desktop.STEP_KEY, {})
    db.set_setting("picture_engine_refused", "")
    assert desktop.pictures_outdated()
    db.set_setting("picture_engine_refused", f"{desktop.COMFY_VERSION}+cu13")
    assert not desktop.pictures_outdated()  # one that didn't start here isn't fetched again
    db.set_setting("picture_engine_refused", "")
    assert "CUDA 13" in desktop.pictures_note() and "cu12" in desktop.pictures_note()
