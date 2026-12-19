import json

import httpx
import pytest
from fastapi.testclient import TestClient

GPU_3090 = {"available": True, "name": "NVIDIA GeForce RTX 3090", "total_mb": 24576, "used_mb": 1000,
            "free_mb": 23576, "util_pct": 0, "temp_c": 40}


@pytest.fixture()
def client(monkeypatch):
    from burrow import gpu, main, recommend
    monkeypatch.setattr(gpu, "status", lambda max_age=0: dict(GPU_3090))
    # no real GitHub in tests: pretend it's unreachable unless a test says otherwise
    monkeypatch.setattr(recommend, "transport", httpx.MockTransport(lambda r: httpx.Response(503)))
    recommend._state.update(data=None, source="", checked_at=0.0, error="")
    with TestClient(main.app) as c:
        yield c
    recommend._state.update(data=None, source="", checked_at=0.0, error="")


def test_bundled_file_is_valid_and_complete():
    from burrow import families, recommend
    data = recommend.bundled()
    assert recommend.validate(data) == []
    tiers = {t["id"] for t in data["tiers"]}
    # every project has a setup on every tier, and the picture models are types Burrow can run
    for p in data["projects"]:
        for t in tiers:
            assert any(s["project"] == p["id"] and s["tier"] == t for s in data["setups"]), (p["id"], t)
    for key, m in data["models"].items():
        if m["role"] in ("image", "lora"):
            assert families.family_info(m["family"]), key
    assert data["projects"][0]["id"] == "allround" and data["projects"][0].get("default")


def test_every_setup_fits_its_tier():
    from burrow import config, recommend
    data = recommend.bundled()
    tiers = {t["id"]: t for t in data["tiers"]}
    for s in data["setups"]:
        budget = int(tiers[s["tier"]]["min_gb"] * 1024) - config.VRAM_SAFETY_MB
        ctx = (s.get("chat") or {}).get("ctx", 8192)
        for p in s["picks"]:
            level = recommend._fit(data["models"][p["model"]], ctx, budget)
            assert level in ("fits", "tight", "soon"), (recommend.setup_id(s), p["model"], level)


def test_validate_catches_mistakes():
    from burrow import recommend
    good = recommend.bundled()
    bad = json.loads(json.dumps(good))
    bad["setups"][0]["picks"][0]["model"] = "nope"
    assert recommend.validate(bad)
    bad = json.loads(json.dumps(good))
    bad["schema"] = 99
    assert recommend.validate(bad)
    assert recommend.validate([]) == ["not an object"]


def test_tier_detection():
    from burrow import recommend
    data = recommend.bundled()
    assert recommend.tier_for(GPU_3090, data)["id"] == "24"
    assert recommend.tier_for({"available": True, "total_mb": 8188}, data)["id"] == "8"
    assert recommend.tier_for({"available": True, "total_mb": 12282}, data)["id"] == "12"
    assert recommend.tier_for({"available": True, "total_mb": 16376}, data)["id"] == "16"
    assert recommend.tier_for({"available": True, "total_mb": 4096}, data)["id"] == "8"
    assert recommend.tier_for({"available": False}, data) is None


def test_overview_for_3090(client):
    r = client.get("/api/recommendations", params={"uncensored": True}).json()
    assert r["tier"] == "24" and r["detected_tier"] == "24"
    assert "GitHub" in r["error"] or r["error"].startswith("Couldn't")
    story = next(p for p in r["projects"] if p["id"] == "story")
    s = story["setup"]
    assert s["variant"] == "uncensored" and s["mode"] == "swap"
    assert [p["slot"] for p in s["picks"]] == ["chat", "image"]
    assert any(p["key"] == "janku" for p in s["picks"])
    std = client.get("/api/recommendations", params={"uncensored": False}).json()
    s2 = next(p for p in std["projects"] if p["id"] == "story")["setup"]
    assert s2["variant"] == "standard"
    # coding has no uncensored pick: falls back to standard
    code = next(p for p in r["projects"] if p["id"] == "coding")["setup"]
    assert code["variant"] == "standard"
    small = client.get("/api/recommendations", params={"tier": "8"}).json()
    assert small["tier"] == "8" and small["budget_mb"] == 8 * 1024 - 1536


def test_remote_update_is_used_only_when_valid_and_newer(client, monkeypatch):
    from burrow import recommend
    newer = recommend.bundled()
    newer["revision"] += 1
    newer["updated"] = "2099-01-01"
    monkeypatch.setattr(recommend, "transport", httpx.MockTransport(lambda r: httpx.Response(200, json=newer)))
    r = client.get("/api/recommendations", params={"refresh": True}).json()
    assert r["revision"] == newer["revision"] and r["source"] == "downloaded" and r["error"] == ""
    assert recommend.CACHE_FILE.exists()
    # a broken file on GitHub is ignored and the good copy is kept
    monkeypatch.setattr(recommend, "transport", httpx.MockTransport(lambda r: httpx.Response(200, json={"schema": 1})))
    r = client.get("/api/recommendations", params={"refresh": True}).json()
    assert r["revision"] == newer["revision"] and "problem" in r["error"]
    # an older file on GitHub never replaces a newer one
    older = recommend.bundled()
    older["revision"] = 0
    monkeypatch.setattr(recommend, "transport", httpx.MockTransport(lambda r: httpx.Response(200, json=older)))
    r = client.get("/api/recommendations", params={"refresh": True}).json()
    assert r["revision"] == newer["revision"]
    recommend.CACHE_FILE.unlink()


def test_one_click_install(client, monkeypatch):
    from burrow import db, downloads, hf, main, recommend
    started = []

    async def fake_repo_files(repo, ctx=8192):
        return {"files": [
            {"key": "Qwen4-35B-A3B-Uncensored-Q4_K_S", "files": ["Qwen4-35B-A3B-Uncensored-Q4_K_S.gguf"],
             "size_bytes": 35 * 1024 ** 3, "oids": {}, "quant": "Q4_K_S"},
            {"key": "Qwen4-35B-A3B-Uncensored-IQ4_XS", "files": ["Qwen4-35B-A3B-Uncensored-IQ4_XS.gguf"],
             "size_bytes": 32 * 1024 ** 3, "oids": {}, "quant": "IQ4_XS"},
        ]}

    def fake_start(repo, key, files, size_bytes, oids, quant=""):
        started.append(("llm", repo, quant))
        return {"id": downloads.model_id_for(repo, key)}

    async def fake_image(d):
        started.append(("image", d.source, d.civitai_model))
        return {"id": f"civitai__{d.civitai_model}"}

    monkeypatch.setattr(hf, "repo_file_list", fake_repo_files)
    monkeypatch.setattr(downloads.manager, "start", fake_start)
    monkeypatch.setattr(main, "start_image_download", fake_image)

    async def slow_path(*a, **k):  # v1.2.2: rating every size on the Hub took minutes; installs must not use it
        raise AssertionError("install used the slow repo_files()")

    monkeypatch.setattr(hf, "repo_files", slow_path)
    db.set_setting("applied_setups", {})

    r = client.post("/api/recommendations/story.24.uncensored/install", json={"apply_settings": True}).json()
    assert r["ok"], r
    assert ("llm", "bartowski/OpenUncensored_Qwen4-35B-A3B-Uncensored-GGUF", "IQ4_XS") in started
    assert ("image", "civitai", 1277670) in started
    assert db.get_setting("default_ctx") == 32768
    assert db.get_setting("generation")["temperature"] == 0.9
    assert client.get("/api/recommendations").json()["newer"] == []

    # later the list recommends a different chat model: Burrow says a newer setup is available
    applied = db.get_setting("applied_setups")
    applied["story"]["picks"] = ["old-model", "janku"]
    db.set_setting("applied_setups", applied)
    newer = client.get("/api/recommendations").json()["newer"]
    assert newer and newer[0]["project"] == "story"

    # a model that vanished from Hugging Face falls back to its listed alternative
    started.clear()

    async def gone(repo, ctx=8192):
        if repo.startswith(("bartowski/", "OpenUncensored/")):
            raise hf.HubError("Not found on Hugging Face.")
        return {"files": [{"key": "Qwen3.8-27B-abliterated.Q4_K_M", "files": ["Qwen3.8-27B-abliterated.Q4_K_M.gguf"],
                           "size_bytes": 1, "oids": {}, "quant": "Q4_K_M"}]}
    monkeypatch.setattr(hf, "repo_file_list", gone)
    r = client.post("/api/recommendations/story.24.uncensored/install", json={"apply_settings": False}).json()
    chat = next(x for x in r["results"] if x["slot"] == "chat")
    assert chat["state"] == "started" and chat["model"] == "qwen38-27b-abl"

    # video picks are previews until Stage 5
    r = client.post("/api/recommendations/video.24.standard/install", json={}).json()
    assert not r["ok"] and all(x["state"] == "soon" for x in r["results"])
    assert client.post("/api/recommendations/nope/install", json={}).status_code == 400
    db.set_setting("applied_setups", {})
    db.set_setting("default_ctx", 8192)
    db.set_setting("generation", {})


def test_too_big_is_refused(client, monkeypatch):
    from burrow import gpu
    monkeypatch.setattr(gpu, "status", lambda max_age=0: {**GPU_3090, "total_mb": 8192, "free_mb": 8000})
    r = client.post("/api/recommendations/realistic.24.uncensored/install", json={}).json()
    assert not r["ok"] and "Too big" in r["results"][0]["error"]


def test_chat_setup_brings_its_small_helper(client, monkeypatch):
    # v0.33.8: start_helper used a module it never imported, so the helper was silently never downloaded
    import asyncio
    from burrow import db, recommend
    old = db.get_setting("helper_model", "")
    db.set_setting("helper_model", "")
    monkeypatch.setattr(db, "list_models", lambda kind=None: [{"id": "unsloth/Qwen3.5-2B-GGUF:Q4_K_M",
                                                                 "repo": "unsloth/Qwen3.5-2B-GGUF"}])
    try:
        got = asyncio.run(recommend.start_helper())
        assert got and got["state"] == "installed" and db.get_setting("helper_model") == got["model"]
        assert asyncio.run(recommend.start_helper()) is None  # one is picked now: nothing more to do
    finally:
        db.set_setting("helper_model", old)


def test_uncensored_qwen4_and_chat_alternatives(client, monkeypatch):
    # v0.55.0: the 24 GB uncensored setups use an uncensored Qwen4 and list other chat models with a Get button
    from burrow import downloads, hf, recommend
    r = client.get("/api/recommendations", params={"uncensored": True}).json()
    for pid in ("allround", "story"):
        s = next(p for p in r["projects"] if p["id"] == pid)["setup"]
        chat = next(p for p in s["picks"] if p["slot"] == "chat")
        assert chat["key"] == "qwen4-35b-unc" and chat["fit"] in ("fits", "tight")
        alts = [a for a in s["alternatives"] if a["slot"] == "chat"]
        assert [a["key"] for a in alts] == ["qwen4-35b-heretic", "qwen38-27b-abl"]
    story = next(p for p in r["projects"] if p["id"] == "story")["setup"]
    assert any(a["slot"] == "image" for a in story["alternatives"])  # picture alternatives are still there
    bad = recommend.bundled()
    bad["setups"][0]["chat_alternatives"] = ["janku"]  # a picture model can't be a chat alternative
    assert recommend.validate(bad)

    started = []

    async def fake_repo_files(repo, ctx=8192):
        return {"files": [{"key": "Heretic-IQ4_XS", "files": ["Qwen4-35B-A3B-Heretic-IQ4_XS.gguf"],
                           "size_bytes": 33 * 1024 ** 3, "oids": {}, "quant": "IQ4_XS"}],
                "vision": {"path": "mmproj-Qwen4-35B-A3B-Heretic-BF16.gguf"}}

    def fake_start(repo, key, files, size_bytes, oids, quant="", extras=None):
        started.append((repo, quant, extras))
        return {"id": downloads.model_id_for(repo, key)}

    monkeypatch.setattr(hf, "repo_file_list", fake_repo_files)
    monkeypatch.setattr(downloads.manager, "start", fake_start)
    got = client.post("/api/recommendations/models/qwen4-35b-heretic/get").json()
    assert got["state"] == "started" and got["model"] == "qwen4-35b-heretic"
    assert started == [("synthetic0x/Qwen4-35B-A3B-Heretic-GGUF", "IQ4_XS", ["mmproj-Qwen4-35B-A3B-Heretic-BF16.gguf"])]
    assert client.post("/api/recommendations/models/nope/get").status_code == 400


def test_future_model_kinds_are_skipped_not_fatal():
    """A newer list with a kind this Burrow doesn't know (e.g. picture-to-3D) still loads, minus those entries."""
    import copy

    from burrow import recommend
    data = copy.deepcopy(recommend.bundled())
    first = next(iter(data["models"]))
    data["models"]["trellis2"] = {"role": "3d", "source": "hf", "repo": "Comfy-Org/TRELLIS.2", "path": "x.safetensors"}
    data["models"][first].setdefault("fallbacks", []).append("trellis2")
    s0 = data["setups"][0]
    s0["picks"].append({"slot": "3d", "model": "trellis2"})
    s0.setdefault("alternatives", []).append("trellis2")
    assert recommend.validate(data)  # as it is, an older Burrow would refuse the whole list
    out = recommend.drop_future(data)
    assert recommend.validate(out) == []
    assert "trellis2" not in out["models"] and "trellis2" not in out["models"][first]["fallbacks"]
    assert all(p["slot"] != "3d" for p in out["setups"][0]["picks"])
    assert "trellis2" in data["models"]  # the input is left alone
    # a real mistake is still caught
    bad = copy.deepcopy(recommend.bundled())
    bad["setups"][0]["picks"].append({"slot": "chat", "model": "no-such-model"})
    assert recommend.validate(recommend.drop_future(bad))
    assert recommend.drop_future(recommend.bundled()) is not None


def test_civitai_key_step(client, monkeypatch):
    """v1.2.3: setups with a Civitai pick ask for the key first, and saving it retries refused Civitai downloads."""
    from burrow import db, downloads
    db.set_setting("civitai_token", "")
    setups = [p["setup"] for p in client.get("/api/recommendations", params={"uncensored": True, "tier": "24"}).json()["projects"]
              if p["setup"]]
    civ = [s for s in setups if any(x["source"] == "civitai" and not x["installed"] for x in s["picks"] if not x["soon"])]
    assert civ and all(s["needs_civitai_key"] for s in civ)
    assert client.post("/api/civitai/key", json={"key": "short"}).status_code == 400
    retried = []
    downloads.manager.jobs["civ_x"] = {"id": "civ_x", "source": "civitai", "state": "error",
                                       "error": "Civitai refused the download. Many Civitai models need a free account"}
    monkeypatch.setattr(downloads.manager, "retry", lambda jid: retried.append(jid) or {"id": jid})
    try:
        r = client.post("/api/civitai/key", json={"key": " 0123456789abcdef0123456789abcdef "}).json()
    finally:
        downloads.manager.jobs.pop("civ_x", None)
    assert r == {"ok": True, "retried": 1} and retried == ["civ_x"]
    assert db.get_setting("civitai_token") == "0123456789abcdef0123456789abcdef"
    setups = [p["setup"] for p in client.get("/api/recommendations", params={"uncensored": True, "tier": "24"}).json()["projects"]
              if p["setup"]]
    assert not any(s["needs_civitai_key"] for s in setups)
    db.set_setting("civitai_token", "")


def test_picks_collapsed_is_remembered(client):
    """Folding "Recommended for your PC" in Chat models is saved in Burrow's db, so it lasts through updates."""
    assert client.get("/api/recommendations").json()["picks_collapsed"] is False
    r = client.put("/api/recommendations/prefs", json={"picks_collapsed": True})
    assert r.status_code == 200 and r.json()["picks_collapsed"] is True
    assert client.get("/api/recommendations").json()["picks_collapsed"] is True
    # Changing Standard/Uncensored alone leaves the fold as it was.
    client.put("/api/recommendations/prefs", json={"uncensored": False})
    data = client.get("/api/recommendations").json()
    assert data["picks_collapsed"] is True and data["uncensored"] is False
