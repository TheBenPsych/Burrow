"""v0.11.0: each model's recommended settings, stop repeating phrases, faster replies."""
import json
import struct

import pytest
from fastapi.testclient import TestClient


def _gguf(path, arch="qwen35", name="Qwen3.6 27B", extra=()):
    def s(x):
        b = x.encode()
        return struct.pack("<Q", len(b)) + b
    kvs = [
        s("general.architecture") + struct.pack("<I", 8) + s(arch),
        s("general.name") + struct.pack("<I", 8) + s(name),
        s(f"{arch}.block_count") + struct.pack("<I", 4) + struct.pack("<I", 32),
        s(f"{arch}.context_length") + struct.pack("<I", 4) + struct.pack("<I", 32768),
        s(f"{arch}.embedding_length") + struct.pack("<I", 4) + struct.pack("<I", 4096),
        s(f"{arch}.attention.head_count") + struct.pack("<I", 4) + struct.pack("<I", 32),
        s(f"{arch}.attention.head_count_kv") + struct.pack("<I", 4) + struct.pack("<I", 8),
        s("tokenizer.ggml.tokens") + struct.pack("<I", 9) + struct.pack("<I", 8) + struct.pack("<Q", 5000)
        + b"".join(s(f"t{i}") for i in range(5000)),
        *extra,
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 0) + struct.pack("<Q", len(kvs)))
        for kv in kvs:
            f.write(kv)


def _f32(key, v):
    b = key.encode()
    return struct.pack("<Q", len(b)) + b + struct.pack("<I", 6) + struct.pack("<f", v)


def _u32(key, v):
    b = key.encode()
    return struct.pack("<Q", len(b)) + b + struct.pack("<I", 4) + struct.pack("<I", v)


def test_gguf_reads_sampling_mtp_and_vocab(tmp_path):
    from burrow import gguf
    p = tmp_path / "m.gguf"
    _gguf(p, extra=[_f32("general.sampling.temp", 0.6), _u32("general.sampling.top_k", 20),
                    _u32("qwen35.nextn_predict_layers", 1)])
    info = gguf.summarize(gguf.read_metadata(p))
    assert info["sampling"]["top_k"] == 20 and abs(info["sampling"]["temp"] - 0.6) < 1e-6
    assert info["mtp_layers"] == 1 and info["vocab_size"] == 5000


@pytest.mark.parametrize("name,think,temp,top_k,label", [
    ("Qwen3.6-27B-Instruct", True, 0.6, 20, "Qwen"),
    ("Qwen3.6-27B-Instruct", False, 0.7, 20, "Qwen"),
    ("gemma-4-31b-it-abliterated", False, 1.0, 64, "Gemma"),
    ("Mistral-Small-3.2-24B", False, 0.15, 0, "Mistral"),
    ("Cydonia-24B-v4", False, 0.8, 0, "standard"),        # a story fine-tune: standard story settings
    ("Qwen3-27B-RP-Storyweaver", False, 0.8, 0, "standard"),
    ("SomeUnknownModel-12B", False, 0.8, 0, "standard"),
])
def test_recommended_by_family(name, think, temp, top_k, label):
    from burrow import sampling
    rec = sampling.recommended(name, {"architecture": "x"}, think)
    assert rec["temperature"] == temp and rec.get("top_k", 0) == top_k
    assert label.lower() in rec["label"].lower()


def test_model_file_settings_win():
    from burrow import sampling
    rec = sampling.recommended("Qwen3.6", {"sampling": {"temp": 0.55, "top_k": 30}}, True)
    assert rec["source"] == "file" and rec["temperature"] == 0.55 and rec["top_k"] == 30


def test_resolve_story_floor_custom_and_no_repeat():
    from burrow import sampling
    base = dict(info={}, think=False, global_gen={"temperature": 1.3, "top_p": 0.9, "min_p": 0.1}, chat_gen={})
    r = sampling.resolve(model_name="Mistral-Small-3.2", story=True, mode="model", no_repeat=True, **base)
    assert r["temperature"] == sampling.STORY_MIN_TEMP and "warmed up" in r["label"]
    assert r["extra"]["dry_multiplier"] > 0 and "<" in r["extra"]["dry_sequence_breakers"]
    r = sampling.resolve(model_name="Mistral-Small-3.2", story=False, mode="model", no_repeat=False, **base)
    assert r["temperature"] == 0.15 and "extra" not in r
    r = sampling.resolve(model_name="Mistral-Small-3.2", story=False, mode="mine", no_repeat=False, **base)
    assert r["temperature"] == 1.3 and r["min_p"] == 0.1
    base["chat_gen"] = {"temperature": 0.4, "custom": 1}
    r = sampling.resolve(model_name="Qwen3", story=True, mode="model", no_repeat=False, **base)
    assert r["temperature"] == 0.4 and r["source"] == "chat"


def test_old_chats_with_untouched_temperature():
    from burrow import sampling
    assert sampling.old_chat_custom({"temperature": 0.8})["custom"] is False
    assert sampling.old_chat_custom({"temperature": 1.1})["custom"] is True
    assert sampling.old_chat_custom({"temperature": 0.8, "custom": 1})["custom"] == 1


@pytest.fixture(scope="module")
def client(_env):
    from burrow import config, main
    _gguf(config.LLM_DIR / "q__Qwen-MTP" / "Qwen3.6-27B-Q4_K_M.gguf", extra=[_u32("qwen35.nextn_predict_layers", 1)])
    _gguf(config.LLM_DIR / "g__Gemma" / "gemma-4-31b-nospec-Q4_K_M.gguf", arch="gemma4", name="Gemma 4 31B")
    with TestClient(main.app) as c:
        yield c


def _load(client, repo, monkeypatch, tmp_path):
    args = tmp_path / "args.json"
    monkeypatch.setenv("FAKE_LLAMA_ARGS", str(args))
    model = next(m for m in client.get("/api/models").json() if m["repo"] == repo)
    st = client.post(f"/api/models/{model['id']}/load", json={"ctx": 4096}).json()
    return model, st, json.loads(args.read_text())


def test_mtp_model_loads_with_look_ahead_and_story_settings(client, monkeypatch, tmp_path):
    bodies = tmp_path / "bodies.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))  # before loading: the engine reads it at start
    model, st, argv = _load(client, "q/Qwen-MTP", monkeypatch, tmp_path)
    assert st["state"] == "ready" and st["speed_up"] == "mtp"
    assert argv[argv.index("--spec-type") + 1] == "draft-mtp"

    story = next(c for c in client.get("/api/characters").json() if c["name"] == "Storyteller")
    conv = client.post("/api/conversations", json={"character_id": story["id"]}).json()
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Once upon a time"})
    body = json.loads(bodies.read_text().splitlines()[-1])
    assert body["top_k"] == 20 and body["temperature"] == 0.7  # Qwen, thinking off for the Storyteller
    assert body["dry_multiplier"] == 0.8  # story chat: stop repeating phrases

    plain = client.post("/api/conversations", json={}).json()
    client.post(f"/api/conversations/{plain['id']}/chat", json={"content": "hello"})
    body = json.loads(bodies.read_text().splitlines()[-1])
    assert body["chat_template_kwargs"]["enable_thinking"] is False  # automatic: small talk is answered fast
    client.post(f"/api/conversations/{plain['id']}/chat", json={"content": "Why is the sky blue? Explain it step by step."})
    body = json.loads(bodies.read_text().splitlines()[-1])
    assert "dry_multiplier" not in body and body["temperature"] == 0.6  # a hard question thinks: Qwen's thinking settings
    client.post(f"/api/conversations/{plain['id']}/chat", json={"content": "Why does my Python code crash?"})
    body = [json.loads(x) for x in bodies.read_text().splitlines()][-1]
    assert body["temperature"] == 0.3 and "chat_template_kwargs" not in body  # v0.41.0 coding mode: thinks, calm

    s = client.get("/api/settings").json()
    assert s["sampling_mode"] == "model" and s["sampling_now"]["label"].startswith("Qwen")


def test_unsupported_speed_up_falls_back_and_is_remembered(client, monkeypatch, tmp_path):
    model, st, argv = _load(client, "g/Gemma", monkeypatch, tmp_path)
    assert st["state"] == "ready" and st["speed_up"] == "" and "--spec-type" not in argv
    from burrow import db
    assert model["id"] in db.get_setting("spec_off_models", [])
    _m, st, argv = _load(client, "g/Gemma", monkeypatch, tmp_path)
    assert st["state"] == "ready" and "--spec-type" not in argv  # not tried again


def test_settings_round_trip(client):
    s = client.put("/api/settings", json={"sampling_mode": "mine", "no_repeat": "off", "fast_replies": False}).json()
    assert s["sampling_mode"] == "mine" and s["no_repeat"] == "off" and s["fast_replies"] is False
    assert client.put("/api/settings", json={"no_repeat": "sometimes"}).status_code == 422
    s = client.put("/api/settings", json={"sampling_mode": "model", "no_repeat": "stories", "fast_replies": True}).json()
    from burrow import db
    assert db.get_setting("spec_off_models") == []
