"""v0.53.0: adult models are searched and downloaded from Civitai Red, with civitai.com as the fallback."""
import asyncio

import httpx


def _setup(monkeypatch, handler):
    from burrow import civitai, config
    monkeypatch.setattr(config, "CIVITAI_ENDPOINT", "https://main.test")
    monkeypatch.setattr(config, "CIVITAI_RED_ENDPOINT", "https://red.test")
    monkeypatch.setattr(civitai, "transport", httpx.MockTransport(handler))
    return civitai


def test_red_first_when_adult_results_are_on(monkeypatch):
    from burrow import db
    hosts = []

    def handler(req):
        hosts.append(req.url.host)
        return httpx.Response(200, json={"items": [], "metadata": {}})

    civitai = _setup(monkeypatch, handler)
    db.set_setting("civitai_nsfw", True)
    res = asyncio.run(civitai.search("girl", "lora", base="Illustrious,NoobAI"))
    assert hosts == ["red.test"] and res["site"] == "Civitai Red"
    db.set_setting("civitai_nsfw", False)
    hosts.clear()
    res = asyncio.run(civitai.search("girl", "lora"))
    assert hosts == ["main.test"] and res["site"] == "Civitai"
    db.set_setting("civitai_nsfw", True)


def test_falls_back_to_main_site_and_retries_without_key(monkeypatch):
    from burrow import db
    seen = []

    def handler(req):
        seen.append((req.url.host, req.headers.get("authorization")))
        if req.url.host == "red.test":
            return httpx.Response(403 if req.headers.get("authorization") else 503)
        return httpx.Response(200, json={"items": [], "metadata": {}})

    civitai = _setup(monkeypatch, handler)
    db.set_setting("civitai_token", "k-123")
    try:
        res = asyncio.run(civitai.search())
    finally:
        db.set_setting("civitai_token", "")
    # Red refused the key, then was down without it: the main site answered
    assert seen == [("red.test", "Bearer k-123"), ("red.test", None), ("main.test", "Bearer k-123")]
    assert res["site"] == "Civitai"


def test_search_sends_family_and_every_level(monkeypatch):
    params = {}

    def handler(req):
        params.update({"bases": req.url.params.get_list("baseModels"), "level": req.url.params.get("browsingLevel")})
        return httpx.Response(200, json={"items": [], "metadata": {}})

    civitai = _setup(monkeypatch, handler)
    asyncio.run(civitai.search("", "lora", base="Illustrious,NoobAI"))
    assert params == {"bases": ["Illustrious", "NoobAI"], "level": "31"}


def test_key_goes_to_both_civitai_sites_only():
    from burrow import civitai, config
    assert civitai.homes() == {httpx.URL(config.CIVITAI_ENDPOINT).host, httpx.URL(config.CIVITAI_RED_ENDPOINT).host}


def test_lora_strength_from_examples():
    from burrow import civitai
    ims = [{"meta": {"resources": [{"type": "lora", "weight": w}]}} for w in (0.6, 0.7, 0.9)]
    assert civitai.lora_strength(ims) == 0.7
    assert civitai.lora_strength(ims[:1]) is None
    assert civitai.lora_strength([{"meta": {"resources": [{"type": "lora", "weight": 9}]}}] * 3) is None


def test_strength_test_draws_one_picture_per_strength(monkeypatch):
    import uuid
    from fastapi.testclient import TestClient
    from burrow import db, images, main
    lora = {"id": f"st-{uuid.uuid4().hex[:6]}", "kind": "lora", "repo": "local", "name": "Style", "files": ["s.safetensors"],
            "size_bytes": 1, "meta": {"family": "sdxl"}}
    started = []

    def fake_start(p):
        started.append(p)
        return {"id": f"j{len(started)}", "state": "queued"}

    monkeypatch.setattr(images.manager, "start", fake_start)
    with TestClient(main.app) as c:
        db.upsert_model(lora)  # after start-up, which forgets models whose files are gone
        assert c.post("/api/images/strength-test", json={"job": {"model_id": "m", "prompt": "x"},
                                                          "lora_id": "missing"}).status_code == 404
        r = c.post("/api/images/strength-test", json={"job": {"model_id": "m", "prompt": "1girl", "seed": -1},
                                                      "lora_id": lora["id"]}).json()
    assert "jobs" in r, r
    assert [j["strength"] for j in r["jobs"]] == [0.5, 0.7, 0.9, 1.1]
    assert len({p["seed"] for p in started}) == 1 and started[0]["seed"] >= 0  # the same picture each time
    assert [p["loras"][-1]["strength"] for p in started] == [0.5, 0.7, 0.9, 1.1]


def test_pony_models_get_the_pony_style_and_setups_list_other_picks():
    from burrow import families, pictures, recommend
    pony = {"id": "p", "name": "Pony Diffusion V6 XL", "files": ["p.safetensors"], "kind": "checkpoint",
            "meta": {"family": "sdxl", "base_model": "Pony"}}
    assert "pony" in families.STYLES and pictures.pick_style(pony) == "pony"
    data = recommend.bundled()
    assert not recommend.validate(data)
    s = next(x for x in data["setups"] if x["project"] == "anime" and x["variant"] == "uncensored" and x["tier"] == "24")
    out = recommend.describe_setup(s, data, 22000)
    assert [a["key"] for a in out["alternatives"]] == ["pony-v6"]
