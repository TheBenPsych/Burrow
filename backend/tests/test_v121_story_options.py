"""v1.2.1 (batch 27, release 4): instant-pictures story setup (an option), planner + writer blind test (a test only)."""
import asyncio
import random


def test_instant_pictures_is_offered_beside_the_story_setup():
    from burrow import config, fit, recommend
    data = recommend.current()
    assert not recommend.validate(data)
    story = next(s for s in data["setups"] if s["project"] == "story" and s["tier"] == "24" and s["variant"] == "uncensored")
    inst = recommend.instant_of(story)
    assert inst["mode"] == "together" and recommend.setup_id(inst) == "story.24.uncensored.instant"
    assert recommend.find_setup("story.24.uncensored.instant")["picks"] == inst["picks"]
    assert story["mode"] == "swap" and story["picks"][0]["model"] == "qwen4-35b-unc"  # the default is unchanged
    # the writer really leaves room for the picture model on a 24 GB card
    budget = 24 * 1024 - config.VRAM_SAFETY_MB
    chat = data["models"][inst["picks"][0]["model"]]
    need = fit.estimate_mb(int(chat["size_gb"] * 1024 ** 3), inst["chat"]["ctx"], chat["kv_kb_per_token"] * 1024)
    assert need <= budget - fit.IMAGE_RESERVE_MB
    d = recommend.describe_setup(story, data, budget)
    assert d["instant"]["id"] == "story.24.uncensored.instant" and d["instant"]["instant"] is None


def test_blind_test_hides_who_until_picked(tmp_path, monkeypatch):
    from burrow import config, db, storytest
    monkeypatch.setattr(config, "LOG_DIR", tmp_path)
    rng = random.Random(1)
    pairs = [storytest.pair_up(f"idea {i}", f"alone {i}", f"split {i}", rng) for i in range(2)]
    db.set_setting(storytest.KEY, {"planner": "Qwen4", "writer": "Gemma", "pairs": pairs, "at": 1})
    v = storytest.view()
    assert "who" not in v["pairs"][0] and sorted(v["pairs"][0]["versions"]) == ["alone 0", "split 0"]
    split_at = [x["who"] for x in pairs[0]["versions"]].index("split")
    v = storytest.pick(0, split_at)
    assert v["pairs"][0]["who"][split_at] == "split" and v["score"]["split"] == 1
    assert not (tmp_path / "storytest-latest.md").exists()  # written once every pair is picked
    storytest.pick(1, "same")
    md = (tmp_path / "storytest-latest.md").read_text()
    assert "planner + writer 1, one model alone 0, about the same 1" in md


def test_blind_test_run_with_two_models(monkeypatch):
    from burrow import db, llm, modeltest, storytest
    from burrow.vram import swapper
    loads, asked = [], []
    monkeypatch.setattr(db, "get_model", lambda mid: {"id": mid, "name": mid.title(), "kind": "llm"})
    monkeypatch.setattr(llm.manager, "status", lambda: {"state": "ready", "model_id": "planner", "ctx": 16384})

    async def load_chat(mid, ctx, a, b):
        loads.append(mid)
    monkeypatch.setattr(swapper, "load_chat", load_chat)

    async def put_back(before, ctx):
        loads.append(("back", before["model_id"]))
    monkeypatch.setattr(modeltest, "put_back", put_back)

    async def write(msgs, model, max_tokens):
        asked.append((model["id"], msgs[0]["content"][:20]))
        return f"{model['id']} text"
    monkeypatch.setattr(storytest, "write", write)
    asyncio.run(storytest.run("planner", "writer"))
    assert loads == ["writer", ("back", "planner")]  # two swaps: to the writer and back
    assert [a[0] for a in asked].count("writer") == len(storytest.PROMPTS)
    r = storytest.results()
    assert len(r["pairs"]) == len(storytest.PROMPTS) and not storytest.state["error"]
    assert {v["who"] for v in r["pairs"][0]["versions"]} == {"alone", "split"}
