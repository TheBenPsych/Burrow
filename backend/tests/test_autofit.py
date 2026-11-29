"""v0.5.10: hybrid models' real KV size, loading that fits itself instead of refusing, empty negatives, prompt helper."""

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Fit-GGUF" / "fit-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def test_hybrid_kv_counts_only_attention_layers():
    from burrow import gguf
    base = {"general.architecture": "qwen35", "qwen35.block_count": 64, "qwen35.attention.head_count": 24,
            "qwen35.attention.head_count_kv": 4, "qwen35.attention.key_length": 256,
            "qwen35.attention.value_length": 256, "qwen35.embedding_length": 5120}
    dense = gguf.summarize(base)["kv_bytes_per_token"]
    assert dense == 64 * 4 * 512 * 2
    assert gguf.summarize({**base, "qwen35.full_attention_interval": 4})["kv_bytes_per_token"] == dense // 4
    assert gguf.summarize({**base, "qwen35.ssm.state_size": 128})["kv_bytes_per_token"] == dense // 4  # no interval
    per_layer = {**base, "qwen35.attention.head_count_kv": [0, 0, 0, 4] * 16}
    assert gguf.summarize(per_layer)["kv_bytes_per_token"] == dense // 4


def test_qwen_27b_fits_a_3090_now():
    from burrow import fit
    size = int(15.4 * 1024 ** 3)  # Ben's Qwen3.8-27B abliterated Q4_K_M
    kv = 16 * 4 * 512 * 2  # 16 attention layers of 64
    need = fit.estimate_mb(size, 16384, kv)
    assert need < 18.5 * 1024
    assert fit.classify(need, int(20.5 * 1024)) == "fits"


def test_auto_fit_prefers_8bit_cache_then_smaller_context():
    from burrow import fit
    size, kv = 15 * 1024 ** 3, 256 * 1024
    full = fit.estimate_mb(size, 16384, kv)
    q8 = fit.estimate_mb(size, 16384, kv, "q8_0")
    assert q8 < full
    a = fit.auto_fit(size, 16384, kv, q8 + 10)
    assert a and a["ctx"] == 16384 and a["kv_cache"] == "q8_0"
    b = fit.auto_fit(size, 16384, kv, q8 - 300)
    assert b and b["ctx"] < 16384 and b["ctx"] in fit.AUTO_CTX_STEPS and b["kv_cache"] == "q8_0"
    assert fit.auto_fit(size, 16384, kv, 1000) is None  # nothing fits: still refuses


def test_load_fits_itself_instead_of_refusing(client, monkeypatch):
    from burrow import config, gpu
    # Test model: 128 KB/token, so 32K at f16 needs ~6.2 GB but 8-bit needs ~4.3 GB. Budget: 5 GB.
    monkeypatch.setattr(gpu, "status", lambda max_age=0: {
        "available": True, "name": "RTX 3090", "total_mb": 24576, "used_mb": 18040, "free_mb": 6536})
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Fit-GGUF")
    assert model["fit"] in ("fits", "tight")
    r = client.post(f"/api/models/{model['id']}/load", json={"ctx": 32768})
    assert r.status_code == 200, r.text
    st = r.json()
    assert st["state"] == "ready" and st["ctx"] == 32768 and st["kv_cache"] == "q8_0"
    assert "8-bit" in st["fit_note"]
    log = (config.LOG_DIR / "llama-server.log").read_text()
    assert "-ctk q8_0" in log and "-fa on" in log
    client.post("/api/models/unload")


def test_negative_stays_empty_except_adults_only():
    from burrow.families import ADULT_ONLY_NEGATIVE, compose_prompt
    _, neg = compose_prompt(None, "a fox", "", [])
    assert neg == ""
    _, neg = compose_prompt("anime", "1girl", "", [])
    assert neg == ", ".join(ADULT_ONLY_NEGATIVE)  # nothing else hidden
    _, neg = compose_prompt("anime", "1girl", "blurry", [], tamer=True)
    assert neg.endswith("blurry, lazynsfw") and neg.startswith("child")


def test_helper_keeps_every_person_line():
    from burrow.image_tools import clean_helper_reply
    reply = ("Tags:\n2girls, multiple girls, masterpiece\n- long hair, black hair, red bikini\n"
             "- short_hair, blonde hair, white sundress\nbeach, sunset, cowboy shot")
    out = clean_helper_reply(reply, True)
    assert out == ("2girls, multiple girls, long hair, black hair, red bikini, short hair, blonde hair, "
                   "white sundress, beach, sunset, cowboy shot")


def test_helper_context_mentions_people_and_saved_characters():
    from burrow.image_tools import HelperIn, helper_context
    assert helper_context(HelperIn(text="hi there"), True) == ""
    ctx = helper_context(HelperIn(text="hi there", people="2girls"), True)
    assert '"2girls"' in ctx
