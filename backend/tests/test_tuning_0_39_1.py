"""v0.39.1: each picture model starts with the settings it was made for."""


def _m(name, family="sdxl", **meta):
    return {"name": name, "files": [name.replace(" ", "_") + ".safetensors"], "meta": {"family": family, **meta}}


def test_few_step_models_get_few_step_settings():
    from burrow import families
    d = families.defaults_for(_m("Juggernaut XL Lightning"))
    assert d["steps"] == 8 and d["cfg"] <= 2 and d["sampler"] == "euler"
    assert families.defaults_for(_m("Some Model DMD2"))["sampler"] == "lcm"
    assert families.defaults_for(_m("cool mix 4steps"))["steps"] == 8
    normal = families.defaults_for(_m("JANKU v7", base_model="Illustrious"))
    assert normal["steps"] == 28 and normal["sampler"] == "euler_ancestral"
    # Z-Image Turbo has its own (already few-step) settings: the word "turbo" doesn't change them
    z = families.defaults_for(_m("Z-Image Turbo", family="zimage"))
    assert z["sampler"] == "res_multistep"
    # words inside other words don't count
    assert families.defaults_for(_m("Hyperrealism XL"))["steps"] == 28


def test_maker_settings_from_example_pictures():
    from burrow import civitai, families
    imgs = [{"meta": {"steps": 30, "cfgScale": 4.5, "sampler": "Euler a"}},
            {"meta": {"steps": 25, "cfgScale": 5, "sampler": "Euler a"}},
            {"meta": {"steps": 40, "cfgScale": 7, "sampler": "DPM++ 2M", "Schedule type": "Karras"}},
            {"meta": None}, {}]
    ms = civitai.maker_settings(imgs)
    assert ms == {"steps": 30, "cfg": 5.0, "sampler": "euler_ancestral", "scheduler": "normal"}
    assert civitai.maker_settings([{"meta": {"steps": 20, "cfgScale": 3}}]) is None  # one example isn't enough
    d = families.defaults_for(_m("Fancy XL", maker_settings=ms))
    assert (d["steps"], d["cfg"], d["sampler"]) == (30, 5.0, "euler_ancestral")
    # strange values are ignored
    d = families.defaults_for(_m("Odd XL", maker_settings={"steps": 500, "cfg": 99, "sampler": "made_up"}))
    assert d["steps"] == 28 and d["cfg"] == 6.0 and d["sampler"] == "dpmpp_2m"


def test_story_chats_search_when_asked_and_answer_real_tasks():
    from burrow import modes
    ask = "Check online for the latest Fabric 1.21 setup, then build the Glowcap block with its loot table"
    assert modes.web_now({"settings": {}}, ask, True) == "must" or not modes.online_allowed()
    assert modes.real_task(ask)
    for line in ("They search the ruins for clues", "look it up in the old book", "We set up camp by the river"):
        assert not modes.asked_for_web(line, story=True) and not modes.real_task(line), line
    assert modes.asked_for_web("search the ruins", story=False)  # plain chats keep the wider check
    note = modes.web_note({"settings": {}}, "must")
    assert "notes for this reply" in note and "check online" in note


def test_story_chat_check_online_runs_a_search(monkeypatch):
    from fastapi.testclient import TestClient

    from burrow import config, db, main, websearch
    from conftest import write_gguf
    seen = []

    async def search(q, n=6):
        seen.append(q)
        return [{"title": "Fabric docs", "url": "https://docs.fabricmc.net/", "snippet": "Loom"}]

    async def read(url, limit=12000):
        return {"url": url, "title": "Page", "text": "Loom is current."}
    monkeypatch.setattr(websearch, "search", search)
    monkeypatch.setattr(websearch, "read", read)
    write_gguf(config.LLM_DIR / "someone__Tune-GGUF" / "tune-Q4_K_M.gguf")
    with TestClient(main.app) as client:
        main.scan_local_models()
        m = next(x for x in db.list_models() if x["repo"] == "someone/Tune-GGUF")
        r = client.post(f"/api/models/{m['id']}/load", json={"ctx": 8192}).json()
        assert r.get("state") == "ready", r
        st = next(c for c in client.get("/api/characters").json() if c["name"] == "Storyteller")
        conv = client.post("/api/conversations", json={"character_id": st["id"]}).json()
        client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "They search the ruins for clues."})
        assert not seen  # part of the story: no web
        r = client.post(f"/api/conversations/{conv['id']}/chat",
                        json={"content": "Check online for the latest Fabric 1.21 setup, then build the block."})
        assert seen and "Web search" in r.text
        seen.clear()  # a chat inside a project too
        p = client.post("/api/projects", json={"name": "Mods"}).json()
        pc = client.post("/api/conversations", json={"project_id": p["id"]}).json()
        r = client.post(f"/api/conversations/{pc['id']}/chat",
                        json={"content": "Check online for the latest Fabric 1.21 setup, then build the block."})
        assert seen and "Web search" in r.text, r.text[:1500]
        client.post("/api/models/unload")


def test_helper_folds_long_chats_early_in_the_background(monkeypatch):
    import asyncio

    from fastapi.testclient import TestClient

    from burrow import context, db, helper, main
    asked = []

    async def ensure():
        return True

    async def stream(msgs, params):
        asked.append(len(msgs[-1]["content"]))
        yield {"type": "content", "text": "Earlier: Mara crossed the river and found the key."}
    monkeypatch.setattr(helper.helper, "ensure", ensure)
    monkeypatch.setattr(helper.helper, "stream", stream)
    monkeypatch.setattr(main, "_ctx_now", lambda: (4096, "loaded"))
    with TestClient(main.app) as client:
        c = client.post("/api/conversations", json={"title": "Long one"}).json()
        for i in range(12):
            db.add_message(c["id"], "user", f"Go on {i}. " + "word " * 60)
            db.add_message(c["id"], "assistant", f"Part {i}. " + "story " * 120)
        conv = db.get_conversation(c["id"])
        history = db.list_messages(c["id"])
        early = context.plan_fold(conv, None, history, 4096, 1024, early=True)
        assert early and not context.plan_fold(conv, None, history[:4], 4096, 1024, early=True)
        asyncio.run(main._early_compact(c["id"]))
        conv = db.get_conversation(c["id"])
        assert conv["summary"].startswith("Earlier:") and conv["summary_upto"] == early[-1]["id"]
        assert asked
        recent = context.split_history(conv, db.list_messages(c["id"]))[1]
        assert len([m for m in recent if m["role"] in ("user", "assistant")]) >= context.MIN_RECENT


def test_sound_effects_in_chat_replies(monkeypatch):
    from burrow import main, modes, music
    assert music.asks_for_sound('and a short "glowing hum" sound effect for when it\'s placed')
    assert not music.asks_for_sound("the room was full of sound and light")
    tags = music.sound_tags('Here: <sound seconds="3" title="Glowing hum">a soft, low magical hum that fades</sound> and '
                            '<sound>  </sound><sound seconds="99">a door creaks</sound>')
    assert [t["prompt"] for t in tags] == ["a soft, low magical hum that fades", "a door creaks"]
    assert tags[0]["seconds"] == 3 and tags[0]["title"] == "Glowing hum" and tags[1]["seconds"] == 30
    started = []
    monkeypatch.setattr(music.SFX, "status", lambda: {"ready": True})
    monkeypatch.setattr(music, "start", lambda kind, s: started.append((kind, s)) or {"id": "j"})
    out = music.start_for_message({"id": "c1"}, {"id": "m1", "content": '<sound title="Hum">a hum</sound>'})
    assert out and started[0][0] == "sfx" and started[0][1]["message_id"] == "m1" and started[0][1]["idx"] == 0
    assert "<sound" in music.chat_note() and "Never write code" in music.chat_note()
    monkeypatch.setattr(music.SFX, "status", lambda: {"ready": False})
    assert "Music & sounds" in music.chat_note() and not music.start_for_message({"id": "c1"}, {"id": "m", "content": "<sound>x</sound>"})
    from burrow import pictures
    assert pictures.strip_tags('Hi <sound title="a">a hum</sound> there') == "Hi  there"
    # code in a story chat: no "stop repeating phrases" (it misspells names in code) and steadier settings
    conv = {"id": "x", "character_id": "story", "settings": {}}
    g = main._gen(conv, "Write the Fabric 1.21 GlowcapBlock.java and its loot table json")
    assert "extra" not in g and g["temperature"] <= main.TECH_TEMP
    assert modes.real_task("Write the Fabric 1.21 GlowcapBlock.java")
