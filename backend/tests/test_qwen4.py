"""v0.48.0 Qwen4 support: the n-gram table stays off the graphics card, experts can sit in RAM, new engine swap."""
import struct

import pytest


def _gguf(path, tensors, arch="qwen4exp"):
    """A tiny but valid GGUF file: tensors = [(name, bytes)]."""
    def s(x):
        b = x.encode()
        return struct.pack("<Q", len(b)) + b
    kvs = [(s("general.architecture"), 8, s(arch)), (s("general.alignment"), 4, struct.pack("<I", 32))]
    out = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kvs))
    for k, t, v in kvs:
        out += k + struct.pack("<I", t) + v
    off = 0
    for name, n in tensors:
        out += s(name) + struct.pack("<I", 1) + struct.pack("<Q", n) + struct.pack("<I", 0) + struct.pack("<Q", off)
        off += -(-n // 32) * 32
    out += b"\0" * (-len(out) % 32)
    for _name, n in tensors:
        out += b"\1" * n + b"\0" * (-n % 32)
    path.write_bytes(out)
    return path


def test_lazy_table_is_measured_from_the_file(tmp_path):
    from burrow import gguf
    a = _gguf(tmp_path / "m-00001-of-00002.gguf", [("blk.0.ffn_up_exps.weight", 4000), ("output.weight", 100)])
    b = _gguf(tmp_path / "m-00002-of-00002.gguf", [("per_layer_token_embd.weight", 9000)])
    sizes = gguf.tensor_sizes(a)
    assert sizes["blk.0.ffn_up_exps.weight"] == 4000 and sizes["output.weight"] >= 100
    assert gguf.lazy_bytes([a, b]) == 9024  # padded to the 32-byte alignment
    assert gguf.lazy_bytes([a]) == 0


def test_lazy_guess_before_download():
    from burrow import fit
    assert fit.lazy_guess("Qwen3.8-27B-Q4_K_M", "Q4_K_M", [17 * fit.GB]) == 0
    assert fit.lazy_guess("UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS", "UD-IQ4_XS", [20 * fit.GB, 11 * fit.GB]) == 11 * fit.GB
    assert fit.lazy_guess("Qwen4-35B-A3B-Q4_K_M", "Q4_K_M", [36 * fit.GB]) == int(14.1 * fit.GB)
    assert fit.lazy_guess("Qwen4-35B-A3B-Q8_0", "Q8_0", [59 * fit.GB]) == int(21.8 * fit.GB)
    # v0.55.0: single-file IQ sizes (bartowski, Abiray) keep the table at IQ4_NL, 11.5 GB
    assert fit.lazy_guess("OpenUncensored_Qwen4-35B-A3B-Uncensored-IQ4_XS", "IQ4_XS", [32 * fit.GB]) == int(11.5 * fit.GB)


def test_engram_folder_is_not_a_model_choice():
    from burrow import hf
    gb = 1024 ** 3
    tree = [{"type": "file", "path": "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf", "size": 20 * gb},
            {"type": "file", "path": "Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf", "size": 11 * gb},
            {"type": "file", "path": "engram/Qwen4-35B-A3B-engram-Q8_0.gguf", "size": 21 * gb},
            {"type": "file", "path": "mmproj-BF16.gguf", "size": gb}]
    groups = hf.group_gguf_files(tree)
    assert len(groups) == 1
    g = groups[0]
    assert g["parts"] == 2 and g["quant"] == "UD-IQ4_XS" and g["lazy_bytes"] == 11 * gb


def test_moe_spill_keeps_experts_in_ram():
    from burrow import fit, llm
    info = {"experts": 256, "layers": 40}
    w = int(24.7 * 1024 ** 3)  # UD-Q4_K_XL on the card
    got = llm.moe_spill(info, w, 32768, 48 * 1024, 23040, ram_free_mb=20000)
    assert got and got["n_cpu_moe"] >= 1 and got["need_mb"] <= 23040 and got["kv_cache"] == "q8_0"
    assert llm.moe_spill(info, w, 32768, 48 * 1024, 23040, ram_free_mb=6000) is None  # RAM too tight: refuse
    assert llm.moe_spill({"experts": 0, "layers": 40}, w, 32768, None, 23040, 64000) is None  # not an experts model
    assert fit.estimate_mb(w, 4096) > 0


def test_ram_for_layers():
    from burrow import llm
    assert llm.ram_for_layers(20000, 40, 30) == 5000
    assert llm.ram_for_layers(20000, 40, 999) == 0


def test_qwen4_sampling():
    from burrow import sampling
    plain = sampling.recommended("Qwen4-35B-A3B", {}, think=False)
    think = sampling.recommended("Qwen4-35B-A3B", {}, think=True)
    assert plain["family"] == "Qwen4" and plain["presence_penalty"] == 1.5 and plain["top_p"] == 0.8
    assert think["temperature"] == 1.0 and "presence_penalty" not in think
    assert sampling.recommended("Qwen3.8-27B", {}, think=False)["family"] == "Qwen"
    out = sampling.resolve(model_name="Qwen4-35B-A3B", info={}, think=False, story=False, mode="model",
                           global_gen={}, chat_gen={}, no_repeat=False)
    assert out["presence_penalty"] == 1.5


def test_new_engine_swaps_in(tmp_path, monkeypatch):
    from burrow import config, desktop, host
    cur = tmp_path / "llama"
    cur.mkdir()
    (cur / host.exe("llama-server")).write_text("old")
    monkeypatch.setattr(config, "LLAMA_SERVER_BIN", str(cur / host.exe("llama-server")))
    assert desktop.engine_tag() == "b12843"  # no note: an engine from before v0.48.0
    assert desktop.swap_in_new_engine() is False  # nothing downloaded yet
    new = tmp_path / "llama.new"
    new.mkdir()
    (new / host.exe("llama-server")).write_text("new")
    (new / desktop.ENGINE_MARK).write_text(desktop.LLAMA_BUILD)
    monkeypatch.setattr(desktop, "engine_runs", lambda folder: True)  # v0.92.0: it must start before the swap
    assert desktop.swap_in_new_engine() is True
    assert (cur / host.exe("llama-server")).read_text() == "new" and desktop.engine_tag() == desktop.LLAMA_BUILD
    # v0.92.0: the old engine is kept until a model really loads with the new one
    assert not new.exists() and (tmp_path / "llama.old").exists() and desktop.on_trial()
    desktop.trial_passed()
    assert not (tmp_path / "llama.old").exists() and not desktop.on_trial()


def test_new_engine_that_fails_goes_back(tmp_path, monkeypatch):
    from burrow import config, db, desktop, host
    cur = tmp_path / "llama"
    cur.mkdir()
    (cur / host.exe("llama-server")).write_text("old")
    monkeypatch.setattr(config, "LLAMA_SERVER_BIN", str(cur / host.exe("llama-server")))
    new = tmp_path / "llama.new"
    new.mkdir()
    (new / host.exe("llama-server")).write_text("new")
    (new / desktop.ENGINE_MARK).write_text(desktop.LLAMA_BUILD)
    monkeypatch.setattr(desktop, "engine_runs", lambda folder: False)  # doesn't even start: never swapped in
    assert desktop.swap_in_new_engine() is False and not new.exists()
    assert (cur / host.exe("llama-server")).read_text() == "old"
    new.mkdir()
    (new / host.exe("llama-server")).write_text("new")
    (new / desktop.ENGINE_MARK).write_text(desktop.LLAMA_BUILD)
    monkeypatch.setattr(desktop, "engine_runs", lambda folder: True)
    assert desktop.swap_in_new_engine() is True
    assert desktop.roll_back() is True  # it started but couldn't load the model
    assert (cur / host.exe("llama-server")).read_text() == "old" and not desktop.on_trial()
    assert db.get_setting("engine_refused") == desktop.wanted_tag()
    monkeypatch.setattr(host, "DESKTOP", True)
    monkeypatch.setattr(desktop, "installed", lambda name: True)
    assert desktop.engine_outdated() is False  # the refused build isn't fetched again
    db.set_setting("engine_refused", "")


def test_expert_cache_only_in_spare_room():
    from burrow import db, llm
    info = {"experts": 128, "layers": 40}
    plan = llm.moe_spill(info, 21 * 1024 ** 3, 32768, 40000, 22000, 30000)
    assert plan and plan["n_cpu_moe"] > 0
    assert plan["need_mb"] + plan["cache_mb"] <= int(22000 * 0.9)
    assert llm.moe_cache_args(plan["cache_mb"], "--moe-cache-mib N") == (
        ["--moe-cache-mib", str(plan["cache_mb"])] if plan["cache_mb"] else [])
    assert llm.moe_cache_args(4096, "no such switch") == []
    db.set_setting("moe_cache", False)
    assert llm.moe_cache_args(4096, "--moe-cache-mib") == []
    db.set_setting("moe_cache", True)


@pytest.mark.parametrize("key", ["qwen4-35b", "qwen4-35b-ggml"])
def test_qwen4_picks_fit_24gb(key):
    from burrow import recommend
    m = recommend.bundled()["models"][key]
    assert m["gpu_gb"] < m["size_gb"] and m["vision"]
    assert recommend._fit(m, 32768, 24576 - 1536) in ("fits", "tight")


def test_measured_size_corrects_the_sums():
    # v0.51.1: after a real load, the fit sums use what the model really took on the card
    from burrow import db, llm
    old = db.get_setting(llm.MEASURED_KEY, {})
    try:
        db.set_setting(llm.MEASURED_KEY, {})
        m = {"id": "x/qwen4:IQ4", "size_bytes": 20 * 1024 ** 3, "files": ["none.gguf"]}
        assert llm.fit_bytes(m) == llm.card_bytes(m)
        llm.remember_measured(m["id"], False, 16384, "q8_0", est_mb=22000, used_mb=20000)
        assert llm.measured_offset_mb(m["id"], False) == -2000
        assert llm.measured_offset_mb(m["id"], True) == -2000  # the other reading stands in until there's one
        assert llm.fit_bytes(m) == llm.card_bytes(m) - 2000 * 1024 * 1024
        llm.remember_measured(m["id"], False, 16384, "q8_0", est_mb=22000, used_mb=1000)
        assert llm.measured_offset_mb(m["id"], False) == -2200  # never more than a tenth of the estimate
        llm.remember_measured(m["id"], True, 16384, "q8_0", est_mb=22000, used_mb=23000)
        assert llm.measured_offset_mb(m["id"], True) == 1000  # sums too low: the real number wins, and is safer
    finally:
        db.set_setting(llm.MEASURED_KEY, old)
