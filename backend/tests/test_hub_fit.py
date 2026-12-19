"""v0.81.2: before a download, Burrow reads the first few MB of a file on Hugging Face to see what really goes on the
graphics card (Qwen4's disk table, expert models whose experts can sit in normal RAM)."""
import asyncio
import struct

import httpx

GiB = 1024 ** 3


def _s(x: str) -> bytes:
    b = x.encode()
    return struct.pack("<Q", len(b)) + b


def _header(tensors: list[tuple[str, int]], arch: str = "qwen4exp", experts: int = 256, pad_kb: int = 0) -> bytes:
    """Just the header of a GGUF file (no weights). The last tensor runs to the end of the file."""
    u32 = lambda k, v: _s(k) + struct.pack("<I", 4) + struct.pack("<I", v)  # noqa: E731
    kvs = [_s("general.architecture") + struct.pack("<I", 8) + _s(arch),
           u32(f"{arch}.block_count", 40), u32(f"{arch}.context_length", 262144),
           u32(f"{arch}.embedding_length", 2048), u32(f"{arch}.attention.head_count", 16),
           u32(f"{arch}.attention.head_count_kv", 2), u32(f"{arch}.expert_count", experts),
           _s("tokenizer.ggml.pad") + struct.pack("<I", 8) + _s("x" * (pad_kb * 1024))]
    out = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kvs)) + b"".join(kvs)
    off = 0
    for name, n in tensors:
        out += _s(name) + struct.pack("<I", 1) + struct.pack("<Q", max(n, 1)) + struct.pack("<I", 0) + struct.pack("<Q", off)
        off += n
    return out + b"\0" * (-len(out) % 32)


def _hub(monkeypatch, repo: str, files: dict[str, tuple[int, bytes]], seen: list | None = None):
    from burrow import hf
    hf._HEADER_CACHE.clear()
    hf.db.set_setting(hf.HEADER_SAVED_KEY, {})

    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p == f"/api/models/{repo}":
            return httpx.Response(200, json={"id": repo, "tags": ["gguf"]})
        if p == f"/api/models/{repo}/tree/main":
            return httpx.Response(200, json=[{"type": "file", "path": f, "lfs": {"size": sz, "oid": "oid-" + f}}
                                             for f, (sz, _h) in files.items()])
        for f, (sz, head) in files.items():
            if p == f"/{repo}/resolve/main/{f}":
                if seen is not None:
                    seen.append((f, req.headers.get("Range")))
                rng = req.headers.get("Range", "")
                end = int(rng.split("-")[1]) + 1 if rng else len(head)
                return httpx.Response(206, content=(head + b"\0" * end)[:end])
        return httpx.Response(404)

    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(hf.gpu, "status", lambda: {"available": True, "total_mb": 24576, "name": "RTX 3090"})


def test_header_from_bytes_reads_sizes():
    from burrow import gguf
    size = 31 * GiB
    head = _header([("blk.0.ffn_up_exps.weight", 18 * GiB), ("per_layer_token_embd.weight", 0)])
    meta, sizes = gguf.header_from_bytes(head, size)
    assert meta["general.architecture"] == "qwen4exp"
    assert sizes["blk.0.ffn_up_exps.weight"] == 18 * GiB
    assert 12 * GiB - 4096 < sizes["per_layer_token_embd.weight"] <= 13 * GiB
    try:
        gguf.header_from_bytes(head[:100], size)
        raise AssertionError("short data must ask for more")
    except gguf.GGUFError as e:
        assert "Unexpected end" in str(e)


def test_qwen4_on_hub_uses_the_real_disk_table(monkeypatch):
    """A Qwen4 build whose table is bigger than Burrow's name-based guess: the real header wins, and it fits."""
    from burrow import hf
    repo = "someone/Qwen4-35B-A3B-Uncensored-GGUF"
    f1, f2 = "Qwen4-35B-A3B-Uncensored-AD-IQ3_S.gguf", "Qwen4-35B-A3B-Uncensored-AD-Q4_K_M.gguf"
    files = {
        f1: (int(29 * GiB), _header([("blk.0.ffn_up_exps.weight", int(16.5 * GiB)), ("per_layer_token_embd.weight", 0)])),
        f2: (int(35.9 * GiB), _header([("blk.0.ffn_up_exps.weight", int(20.5 * GiB)), ("per_layer_token_embd.weight", 0)])),
    }
    _hub(monkeypatch, repo, files)
    out = asyncio.run(hf.repo_files(repo, 8192))
    by = {g["quant"]: g for g in out["files"]}
    assert by["IQ3_S"]["measured"] and by["IQ3_S"]["fit"] == "fits", by["IQ3_S"]
    assert by["IQ3_S"]["need_mb"] < 19 * 1024
    assert by["Q4_K_M"]["fit"] in ("fits", "tight")
    assert any(g.get("recommended") for g in out["files"])
    assert all("part_sizes" not in g for g in out["files"])


def test_big_expert_model_fits_with_experts_in_ram(monkeypatch):
    """Too big for the card on its own, but an expert model: Burrow says it runs with some experts in RAM."""
    from burrow import hf
    monkeypatch.setattr(hf.fit, "auto_fit", lambda *a, **k: None)
    import burrow.warm as warm
    monkeypatch.setattr(warm, "ram", lambda: {"available_mb": 28 * 1024, "total_mb": 32 * 1024})
    repo = "someone/Big-80B-A3B-GGUF"
    f = "Big-80B-A3B-Q4_K_M.gguf"
    _hub(monkeypatch, repo, {f: (int(30 * GiB), _header([("blk.0.ffn_up_exps.weight", 0)], arch="qwen3next", experts=512))})
    out = asyncio.run(hf.repo_files(repo, 8192))
    g = out["files"][0]
    assert g["fit"] == "tight" and "experts" in g["fit_text"], g


def test_ordinary_models_are_not_probed(monkeypatch):
    from burrow import hf
    seen: list = []
    repo = "someone/Story-12B-GGUF"
    _hub(monkeypatch, repo, {"Story-12B-Q4_K_M.gguf": (int(7.5 * GiB), b"")}, seen)
    out = asyncio.run(hf.repo_files(repo, 8192))
    assert out["files"][0]["fit"] == "fits" and not seen


def test_bad_header_falls_back_to_the_guess(monkeypatch):
    from burrow import hf
    repo = "someone/Qwen4-35B-A3B-Odd-GGUF"
    _hub(monkeypatch, repo, {"Qwen4-35B-A3B-Odd-IQ4_XS.gguf": (int(30 * GiB), b"not a gguf")})
    out = asyncio.run(hf.repo_files(repo, 8192))
    g = out["files"][0]
    assert not g.get("measured") and g["need_mb"] > 0


def test_long_header_is_read_in_one_go_and_kept(monkeypatch):
    """2026-12-19: one request that stops once the header is complete (was two fixed-size reads of up to 48 MB), and
    what was read is kept for next time, even after a restart."""
    from burrow import hf
    monkeypatch.setattr(hf, "HEADER_TRIES", (64 * 1024, 4 * 1024 * 1024))
    monkeypatch.setattr(hf, "HEADER_STEP", 64 * 1024)
    seen: list = []
    repo = "someone/Qwen4-35B-A3B-Long-GGUF"
    f = "Qwen4-35B-A3B-Long-IQ4_XS.gguf"
    _hub(monkeypatch, repo, {f: (int(30 * GiB), _header([("blk.0.w", int(19 * GiB)), ("per_layer_token_embd.weight", 0)],
                                                          pad_kb=200))}, seen)
    out = asyncio.run(hf.repo_files(repo, 8192))
    assert out["files"][0]["measured"] and len(seen) == 1
    hf._HEADER_CACHE.clear()  # as after a restart
    again = asyncio.run(hf.repo_files(repo, 8192))
    assert again["files"][0]["measured"] and len(seen) == 1


def test_expert_ram_plan_uses_the_pcs_ram_not_whats_free_now():
    """2026-12-19: a 32 GB PC with Burrow's own chat model loaded has little RAM free while browsing; the list plans
    with the PC's RAM (as Recommended setups do), since Burrow lets go of its model before loading another."""
    from burrow import hf, llm
    assert hf.ram_for_experts({"total_mb": 32768, "available_mb": 4000}) == 32768 - hf.RAM_KEEP_MB + llm.MOE_RAM_FLOOR_MB
    assert hf.ram_for_experts({"total_mb": 0, "available_mb": 4000}) == 4000
    assert hf.ram_for_experts({"total_mb": 65536, "available_mb": 64000}) == 64000


def test_sizes_are_planned_for_a_16_gb_card(monkeypatch):
    """A friend's RTX 4080 (16 GB): the parts on the card follow that card, not a 24 GB one."""
    from burrow import hf
    repo = "someone/Qwen4-35B-A3B-Small-GGUF"
    f = "Qwen4-35B-A3B-Small-IQ4_XS.gguf"
    _hub(monkeypatch, repo, {f: (int(28 * GiB), _header([("blk.0.w", int(17 * GiB)), ("per_layer_token_embd.weight", 0)]))})
    monkeypatch.setattr(hf.gpu, "status", lambda: {"available": True, "total_mb": 16376, "name": "RTX 4080"})
    from burrow import warm
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 32768, "available_mb": 6000})
    g = asyncio.run(hf.repo_files(repo, 8192))["files"][0]
    assert g["need_mb"] <= (16376 - hf.config.VRAM_SAFETY_MB) * 0.9
    assert g["ram_mb"] > 0 and g["lazy_bytes"] > 10 * GiB


def _g(quant, size_gb, fit="fits", ram_layers=0, key=None, parts=1):
    g = {"quant": quant, "size_bytes": int(size_gb * GiB), "fit": fit, "key": key or f"M-{quant}", "parts": parts}
    if ram_layers:
        g.update(ram_layers=ram_layers, layers=40)
    return g


def test_star_is_best_quality_on_the_card_not_room_for_images():
    """Ben's screenshot: IQ2_XS got the star because it left room for a picture model. Now: best that fits the card."""
    from burrow import hf
    groups = [_g("IQ2_XXS", 21.6), _g("IQ2_XS", 22.6), _g("IQ3_S", 29, "tight"), _g("IQ4_XS", 33, "tight"),
              _g("Q4_K_M", 35.9, "tight", ram_layers=6), _g("Q5_K_M", 40.7, "tight", ram_layers=14),
              _g("Q6_K", 50.4, "tight", ram_layers=24), _g("Q8_0", 55.9, "too_big")]
    star, ram = hf.pick_sizes(groups)
    assert star["quant"] == "IQ4_XS"
    assert ram["quant"] == "Q5_K_M"  # Q6_K has more than half its layers in RAM: too slow to recommend


def test_quality_beats_file_size():
    from burrow import hf
    assert hf.quality_rank("Q4_K_M") > hf.quality_rank("IQ4_XS") > hf.quality_rank("IQ3_S") > hf.quality_rank("IQ2_XS")
    assert hf.quality_rank("UD-Q4_K_XL") > hf.quality_rank("Q4_K_M")
    star, _ = hf.pick_sizes([_g("IQ4_XS", 33), _g("Q4_K_M", 30)])
    assert star["quant"] == "Q4_K_M"


def test_only_tiny_sizes_still_get_a_star():
    from burrow import hf
    star, ram = hf.pick_sizes([_g("IQ2_XS", 10), _g("Q4_K_M", 40, "too_big")])
    assert star["quant"] == "IQ2_XS" and ram is None


def test_lookalike_rows_get_names():
    from burrow import hf
    groups = [_g("IQ3_S", 29, key="Qwen4-35B-A3B-Uncensored-AD-IQ3_S"),
              _g("IQ3_S", 29, key="Qwen4-35B-A3B-Uncensored-v2-AD-IQ3_S"),
              _g("Q4_K_M", 35.9, key="Q4_K_M/Qwen4-35B-A3B-Q4_K_M", parts=2),
              _g("Q4_K_M", 35.9, key="Qwen4-35B-A3B-Q4_K_M")]
    hf.label_duplicates(groups)
    v = [g.get("variant") for g in groups]
    assert v[0] != v[1] and "v2" in v[1]
    assert v[2] and v[2] != v[3]


def test_ram_picks_for_a_3090_with_32gb(monkeypatch):
    from burrow import recommend, warm
    import burrow.gpu as gpu
    monkeypatch.setattr(gpu, "status", lambda: {"available": True, "total_mb": 24576, "name": "RTX 3090"})
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 32768, "available_mb": 26000})
    data = recommend.bundled()
    assert not recommend.validate(data)
    for want in ("standard", "uncensored"):
        picks = recommend.ram_picks(data, "24", want, 24576 - 1536)
        assert picks and all(p["ram_ok"] and p["ram_gb"] > 0 for p in picks), picks
    small = recommend.ram_plan(data["models"]["qwen4-35b-unc-q6"], 24576 - 1536, 16384)
    assert not small["ok"]  # 16 GB of RAM isn't enough for the Q6


def test_picks_use_this_pcs_card(monkeypatch):
    """Ben's friend (RTX 4080 16 GB, 32 GB RAM): a 9.8 GB Gemma fits outright, and no text claims a card size."""
    import re
    from burrow import recommend, warm
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 32768, "available_mb": 26000})
    data = recommend.bundled()
    budget = 16376 - 1536
    m = data["models"]["gemma4-12b-abl-q6"]
    assert recommend._fit(m, 16384, budget) == "fits"
    plan = recommend.ram_plan(data["models"]["qwen4-35b-unc"], budget, 32768)
    assert plan["ok"] and plan["card_gb"] < 14 and plan["ram_gb"] > 0 and plan["speed"]
    for key, mod in data["models"].items():
        assert not re.search(r"3090|\d+ GB (cards?|on the graphics card)|fits \d+ GB|graphics card only holds",
                             mod.get("why", "") + mod.get("speed", "")), key


def test_gemma_sliding_window_kv():
    from burrow import gguf
    meta = {"general.architecture": "gemma3", "gemma3.block_count": 48, "gemma3.attention.head_count": 16,
            "gemma3.attention.head_count_kv": 8, "gemma3.embedding_length": 3840, "gemma3.attention.key_length": 256,
            "gemma3.attention.value_length": 256, "gemma3.attention.sliding_window": 1024}
    full = 48 * 8 * 512 * 2
    assert gguf.summarize(meta)["kv_bytes_per_token"] == full // 6
