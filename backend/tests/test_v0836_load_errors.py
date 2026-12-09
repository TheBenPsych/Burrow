"""v0.83.6 (Ben, 2026-12-09): a model-load error that was a wall of engine log, a "Strata" model the chat engine can't
run offered in search, and a false "This chat is too long" (plus the same message saved twice)."""
import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    import shutil
    from burrow import config, db, main
    dirs = [config.LLM_DIR / "someone__Ctx-GGUF", config.LLM_DIR / "strata-engine__Qwen4-Strata"]
    write_gguf(dirs[0] / "ctx-Q4_K_M.gguf")
    write_gguf(dirs[1] / "Qwen4-35B-A3B-PLE-strata-Q8_0.gguf")
    with TestClient(main.app) as c:
        yield c
        for m in c.get("/api/models").json():  # leave the model list as the other test files expect it
            if m["repo"] in ("someone/Ctx-GGUF", "strata-engine/Qwen4-Strata"):
                db.delete_model(m["id"])
    for d in dirs:
        shutil.rmtree(d, ignore_errors=True)


def sse(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


# ---------------------------------------------------------------------------------------------------- kinds of model
def test_known_kinds_follow_the_engine_build():
    from burrow import archs, desktop
    assert archs.BUILD == desktop.LLAMA_BUILD, "engine moved: refresh archs.KNOWN from that build's llama-arch.cpp"
    assert archs.runs("qwen4exp") is True and archs.runs("llama") is True and archs.runs("gemma4") is True
    assert archs.runs("strata-ple") is False
    assert archs.runs("") is None


def test_load_reason_is_one_plain_sentence():
    from burrow import archs, db, llm
    db.set_setting(archs.LEARNED_KEY, [])
    tail = ("0.00.174.309 I srv    load_model: loading model 'C:\\models\\x.gguf'\n"
            "0.00.174.683 E llama_model_load: error loading model: unknown model architecture: 'futurekind'\n")
    reason, code = llm.load_reason("Big Model", tail)
    assert code == "unsupported" and "\n" not in reason and "futurekind" in reason
    assert "0.00" not in reason  # the log stays out of the message
    assert archs.runs("futurekind") is False  # learned, so search marks it from now on
    # a kind Burrow's engine knows: this PC just has an older engine, so don't mark the kind as unusable
    reason, code = llm.load_reason("Qwen4", tail.replace("futurekind", "qwen4exp"))
    assert code == "engine_old" and archs.runs("qwen4exp") is True
    reason, code = llm.load_reason("M", "E ggml_backend_cuda_buffer_type_alloc_buffer: out of memory")
    assert "graphics memory" in reason
    db.set_setting(archs.LEARNED_KEY, [])


def test_engine_failure_gives_short_reason_and_log_details(client):
    from burrow import archs, db
    strata = next(m for m in client.get("/api/models").json() if "Strata" in m["repo"] or "strata" in m["repo"])
    r = client.post(f"/api/models/{strata['id']}/load", json={"ctx": 2048})
    assert r.status_code == 409
    j = r.json()
    assert j["code"] == "unsupported" and "can't run in Burrow" in j["detail"]
    assert "unknown model architecture" in j["details"]["log"] and "0.00." not in j["detail"]
    assert "strata-ple" in db.get_setting(archs.LEARNED_KEY, [])
    client.post("/api/models/unload")
    db.set_setting(archs.LEARNED_KEY, [])


def test_installed_model_of_unknown_kind_is_marked_and_refused(client, monkeypatch):
    from burrow import llm
    real = llm.model_info

    def info(m):
        got = dict(real(m))
        if "Strata" in m["repo"] or "strata" in m["repo"]:
            got["architecture"] = "strata-ple"
        return got
    monkeypatch.setattr(llm, "model_info", info)
    strata = next(m for m in client.get("/api/models").json() if "strata" in m["repo"].lower())
    assert strata["unsupported"] is True and "different program" in strata["unsupported_text"]
    r = client.post(f"/api/models/{strata['id']}/load", json={"ctx": 2048})
    assert r.status_code == 409 and r.json()["code"] == "unsupported"
    assert client.get("/api/system").json()["llm"]["state"] != "loading"  # nothing was started or closed


def test_search_and_repo_mark_kinds_that_cant_run(monkeypatch):
    from burrow import hf
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p == "/api/models":
            seen["expand"] = req.url.params.get_list("expand[]")
            return httpx.Response(200, json=[
                {"id": "strata-engine/Qwen4-35B-A3B-Strata", "downloads": 1_000_000, "likes": 619, "tags": ["gguf"],
                 "gguf": {"architecture": "strata-ple"}},
                {"id": "alesha-pro/Looped-Qwen3.8-Flash-Next", "downloads": 50, "likes": 1, "tags": ["gguf", "vllm"],
                 "siblings": [{"rfilename": "README.md"}, {"rfilename": "ckpt_final.safetensors"}]},
                {"id": "unsloth/Qwen4-35B-A3B-GGUF", "downloads": 9, "likes": 3, "tags": ["gguf"],
                 "gguf": {"architecture": "qwen4exp"},
                 "siblings": [{"rfilename": "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf"}]}])
        if p == "/api/models/strata-engine/Qwen4-35B-A3B-Strata":
            return httpx.Response(200, json={"id": "x", "tags": ["gguf"], "gguf": {"architecture": "strata-ple"}})
        if p == "/api/models/strata-engine/Qwen4-35B-A3B-Strata/tree/main":
            return httpx.Response(200, json=[
                {"type": "file", "path": "Qwen4-35B-A3B-PLE-Q4.gguf", "lfs": {"size": 6 * 1024 ** 3, "oid": "a"}},
                {"type": "file", "path": "Qwen4-35B-A3B-PLE-Q8_0.gguf", "lfs": {"size": 11 * 1024 ** 3, "oid": "b"}},
                {"type": "file", "path": "Qwen4-35B-A3B-Balanced.strata", "lfs": {"size": 9 * 1024 ** 3, "oid": "c"}}])
        return httpx.Response(404)

    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(hf.gpu, "status", lambda *a, **k: {"available": True, "total_mb": 24576, "name": "RTX 3090"})
    res = asyncio.run(hf.search("Qwen4"))
    assert "gguf" in seen["expand"] and "downloads" in seen["expand"]
    assert res[0]["repo"] == "unsloth/Qwen4-35B-A3B-GGUF" and not res[0].get("unsupported")
    assert {r["repo"] for r in res[1:]} == {"strata-engine/Qwen4-35B-A3B-Strata", "alesha-pro/Looped-Qwen3.8-Flash-Next"}
    assert all(r["unsupported"] for r in res[1:])
    assert "no GGUF" in next(r for r in res if "Looped" in r["repo"])["unsupported_text"]

    repo = asyncio.run(hf.repo_files("strata-engine/Qwen4-35B-A3B-Strata"))
    assert repo["unsupported"] and "strata-ple" in repo["unsupported_text"]
    assert repo["files"] and all(f["unsupported"] for f in repo["files"])
    assert not any(f.get("recommended") or f.get("ram_recommended") for f in repo["files"])  # no star on these


def test_search_still_works_on_a_hub_without_expand(monkeypatch):
    from burrow import hf

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.params.get_list("expand[]"):
            return httpx.Response(400, json={"error": "unknown expand"})
        return httpx.Response(200, json=[{"id": "a/b-GGUF", "downloads": 1, "likes": 1, "tags": ["gguf"]}])
    monkeypatch.setattr(hf, "transport", httpx.MockTransport(handler))
    assert [r["repo"] for r in asyncio.run(hf.search("b"))] == ["a/b-GGUF"]


# ---------------------------------------------------------------------------------------------------- full memory
def test_ctx_full_reads_the_engines_numbers():
    from burrow import llm
    text = json.dumps({"error": {"code": 400, "type": "exceed_context_size_error", "n_prompt_tokens": 9000,
                                 "n_ctx": 8192, "message": "the request exceeds the available context size"}})
    e = llm.ctx_full(text)
    assert e is not None and e.code == "ctx_full" and e.details == {"n_prompt_tokens": 9000, "n_ctx": 8192}
    assert llm.ctx_full('{"error": "something else"}') is None


def test_fit_system_keeps_the_start():
    from burrow import context as ctxm
    rules = "RULES. " * 20
    long = rules + "web page text " * 5000
    cut = ctxm.fit_system(long, 4096, 0.3)
    assert cut.startswith(rules) and len(cut) < len(long) and cut.endswith("memory.]")
    assert ctxm.fit_system("short", 4096) == "short"


def test_too_big_turn_is_trimmed_and_answered(client, monkeypatch):
    from burrow import db
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Ctx-GGUF")
    monkeypatch.setenv("FAKE_LLAMA_NCTX_CHARS", "6000")  # the engine has less room than Burrow thinks
    assert client.post(f"/api/models/{model['id']}/load", json={"ctx": 8192}).json()["state"] == "ready"
    conv = client.post("/api/conversations", json={}).json()
    for i in range(8):
        db.add_message(conv["id"], "user" if i % 2 == 0 else "assistant", f"older message {i} " + "words " * 250)
    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "and now?"}))
    kinds = [e["type"] for e in events]
    assert "error" not in kinds, events[-1]
    assert kinds[-1] == "done"
    assert any(e["type"] == "step" and e.get("id") == "trim" for e in events)
    client.post("/api/models/unload")


def test_same_message_after_a_failed_send_isnt_saved_twice(client):
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Ctx-GGUF")
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Help me with a portal block"})
    assert r.status_code == 409  # no model loaded yet: refused before anything is saved
    from burrow import db
    db.add_message(conv["id"], "user", "Help me with a portal block")  # what an error after saving leaves behind
    assert client.post(f"/api/models/{model['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
    events = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Help me with a portal block"}))
    assert events[-1]["type"] == "done"
    roles = [m["role"] for m in client.get(f"/api/conversations/{conv['id']}").json()["messages"]]
    assert roles.count("user") == 1 and roles[-1] == "assistant"
    client.post("/api/models/unload")
