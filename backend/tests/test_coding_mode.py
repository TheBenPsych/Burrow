"""v0.41.0: coding mode, starter templates, the self-check and the build-and-fix rules."""
import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf

HERE = Path(__file__).parent
GLOWCAP = (HERE / "fixtures" / "glowcap_reply.md").read_text()


def sse(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


# ---------------------------------------------------------------- spotting a coding request

@pytest.mark.parametrize("text", [
    "Make a Fabric 1.21 mod that adds a glowing mushroom block",
    "write a python script that renames my photos",
    "Why does my code crash? Traceback (most recent call last): ...",
    "fix GlowcapMod.java, it doesn't compile",
    "can you make me a minecraft mod with a ruby block",
    "add a loot table for it",
])
def test_spots_coding_requests(text):
    from burrow import coding
    assert coding.wants(text)


@pytest.mark.parametrize("text", [
    "write a story about a hacker",
    "continue the scene",
    "She opens the door and smiles.",
    "hello there",
    "what should happen in the next chapter?",
])
def test_leaves_stories_and_chat_alone(text):
    from burrow import coding
    assert not coding.wants(text)


def test_short_follow_up_after_code_counts():
    from burrow import coding
    assert coding.wants("now make it glow brighter", last_reply="```java\nclass A {}\n```")
    assert not coding.wants("now make it glow brighter", last_reply="The lantern flickers.")


def test_minecraft_loader_guess():
    from burrow import coding
    assert coding.minecraft("a NeoForge mod with a sword") == "neoforge"
    assert coding.minecraft("a fabric mod") == "fabric"
    assert coding.minecraft("Make a minecraft mod that adds a block") == "fabric"
    assert coding.minecraft("a python script") == ""


def test_tune_is_calm_and_drops_dry():
    from burrow import coding
    gen = {"temperature": 0.8, "top_p": 0.95, "min_p": 0.05, "extra": {"dry_multiplier": 0.8}, "max_tokens": 1024}
    out = coding.tune(gen)
    assert out["temperature"] == coding.CODE_TEMP and "extra" not in out and out["min_p"] == 0.0
    assert out["max_tokens"] >= 3000
    mine = coding.tune({**gen, "temperature": 0.9}, {"custom": True, "temperature": 0.9})
    assert mine["temperature"] == 0.9  # a chat's own setting still wins


# ---------------------------------------------------------------- the quick checker

def test_lint_finds_the_mistakes_from_bens_test():
    from burrow import coding
    starter = {"mojang_names": True, "files": {"src/main/resources/fabric.mod.json": '"java": ">=25"'}}
    probs = "\n".join(coding.lint(GLOWCAP, starter))
    for want in ("glowcat", "glowcup", "glowncap", "GowlcapMod", "mods.toml", "Java 25", "Yarn",
                 "GLOWCAP_SPORE is created but never registered", "models/block", "loot_table", "group("):
        assert want in probs, want
    assert "registry" not in probs.split("Yarn")[0]  # net.minecraft names are not the answer's own typos


def test_lint_quiet_on_good_code():
    from burrow import coding
    good = """`src/main/java/com/example/ruby/RubyMod.java`

```java
package com.example.ruby;

import net.fabricmc.api.ModInitializer;
import net.minecraft.core.Registry;
import net.minecraft.core.registries.BuiltInRegistries;

public class RubyMod implements ModInitializer {
    public static final String MOD_ID = "ruby";
    @Override
    public void onInitialize() {
        ModItems.initialize();
    }
}
```

`src/main/resources/fabric.mod.json`

```json
{"schemaVersion": 1, "id": "ruby", "entrypoints": {"main": ["com.example.ruby.RubyMod"]},
 "depends": {"java": ">=25"}}
```
"""
    assert coding.lint(good, {"mojang_names": True}) == []


def test_apply_edits_exact_and_reindented():
    from burrow import coding
    text = "a\n    int x = 1;\nb"
    out, n = coding.apply_edits(text, "<<<<<<< FIND\nint x = 1;\n=======\nint x = 2;\n>>>>>>> END\n"
                                      "<<<<<<< FIND\nnot there\n=======\nnope\n>>>>>>> END\nSUMMARY: fixed x")
    assert n == 1 and "int x = 2;" in out and "nope" not in out
    assert coding.summary_of("...\nSUMMARY: fixed x") == "fixed x"


def test_review_no_changes():
    from burrow import coding

    async def stream(messages, params):
        assert messages[0]["content"].startswith("You are a strict code reviewer")
        assert params["temperature"] == 0.2
        yield {"type": "content", "text": "NO_CHANGES"}

    out = asyncio.run(coding.review("```py\nprint(1)\n```", [], "", stream, {"think": True}))
    assert out == ("```py\nprint(1)\n```", 0, "")


# ---------------------------------------------------------------- starter templates

def test_starter_note_from_fabric_files():
    from burrow import coding
    java = """package x;
import net.minecraft.core.Registry;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.Level;
// #region mod_items_class
public static Item register(ResourceKey<Item> key) {
    Item item = new Item(new Item.Properties().setId(key));
    return Registry.register(BuiltInRegistries.ITEM, key, item);
}
// #endregion mod_items_class
"""
    body = coding._regions(java, ("mod_items_class",))
    assert "setId(key)" in body and "#region" not in body
    imps = coding._imports(java, body)
    assert "net.minecraft.core.Registry" in imps and "Level" not in imps
    s = {"loader": "fabric", "label": "Fabric for Minecraft 26.3", "mojang_names": True,
         "props": {"minecraft_version": "26.3", "loader_version": "0.20.1", "fabric_api_version": "0.167.0+26.3"},
         "files": {"src/main/resources/fabric.mod.json": '"java": ">=25"'}, "snippets": body}
    note = coding.note_from(s)
    assert "minecraft_version=26.3" in note and "Java 25" in note and "Mojang" in note and "setId" in note
    assert "loot_table/blocks" in note and "NO META-INF/mods.toml" in note


def test_starter_uses_cache_and_respects_offline(monkeypatch):
    from burrow import coding, db
    coding._cache.clear()
    coding._cache["fabric"] = {"loader": "fabric", "label": "Fabric (old)", "at": 0}
    db.set_setting("online_checks", "off")
    try:
        got = asyncio.run(coding.starter("fabric"))
        assert got["label"] == "Fabric (old)"  # offline: the old copy, no network
        step, note = asyncio.run(coding.starter_note("a minecraft mod with a block"))
        assert "Fabric (old)" in step
    finally:
        db.set_setting("online_checks", "updates")
        coding._cache.clear()


# ---------------------------------------------------------------- build and fix helpers

def test_safe_build_only_plain_commands():
    from burrow import coding
    assert coding.safe_build("./gradlew build --console=plain --offline")
    assert coding.safe_build("JAVA_HOME=/opt/jdk21 ./gradlew build --console=plain")
    assert coding.safe_build("npm run build") and coding.safe_build("python3 -m py_compile main.py")
    assert not coding.safe_build("./gradlew build && rm -rf src")
    assert not coding.safe_build("./gradlew build; curl evil")
    assert not coding.safe_build("rm -rf build")
    assert coding.is_build("./gradlew build --console=plain") and not coding.is_build("ls -la")


def test_error_digest_reads_javac_and_gradle():
    from burrow import coding
    out = """> Task :compileJava
/project/src/main/java/com/example/GlowcapMod.java:12: error: cannot find symbol
    Item.Settings s;
/project/src/main/java/com/example/GlowcapBlock.java:3: error: package net.minecraft.block does not exist
2 errors

FAILURE: Build failed with an exception.

* What went wrong:
Execution failed for task ':compileJava'.
> Compilation failed; see the compiler error output for details.

* Try:
"""
    d = coding.error_digest(out)
    assert d.startswith("MAIN ERRORS")
    assert "GlowcapMod.java line 12: cannot find symbol" in d
    assert "package net.minecraft.block does not exist" in d and "Gradle: Execution failed" in d
    assert coding.error_digest("all good") == ""


def test_finish_waits_for_a_passing_build(tmp_path, monkeypatch):
    from burrow import coder
    root = tmp_path / "p"
    root.mkdir()
    (root / "gradlew").write_text("#!/bin/sh\n")
    t = {"id": "t1", "mode": "build", "dirty": True, "events": [], "messages": []}
    monkeypatch.setattr(coder, "save_task", lambda t: None)
    r1, o1 = asyncio.run(coder._tool(t, root, "finish", {"summary": "done"}))
    assert o1 == "ok" and "Run the build" in r1 and t["gate"] == 1
    asyncio.run(coder._tool(t, root, "finish", {"summary": "done"}))
    r3, o3 = asyncio.run(coder._tool(t, root, "finish", {"summary": "done"}))
    assert o3 == "end"  # asked twice at most, then it may finish (and says so itself)
    clean = {"id": "t2", "mode": "build", "dirty": False, "events": [], "messages": []}
    assert asyncio.run(coder._tool(clean, root, "finish", {"summary": "ok"}))[1] == "end"


# ---------------------------------------------------------------- the whole chat

@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Code-GGUF" / "code-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def test_story_chat_coding_question_skips_storyteller_and_self_checks(client, monkeypatch, tmp_path):
    from burrow import coding, db
    bodies = tmp_path / "bodies.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    model = next(m for m in client.get("/api/models").json() if m["repo"] == "someone/Code-GGUF")
    assert client.post(f"/api/models/{model['id']}/load", json={"ctx": 8192}).json()["state"] == "ready"
    monkeypatch.setattr(coding, "online_ok", lambda: False)  # no network in tests
    story = next(c for c in client.get("/api/characters").json() if c["name"] == "Storyteller")
    conv = client.post("/api/conversations", json={"character_id": story["id"]}).json()

    evs = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Write the fake mod code in Java"}))
    reqs = [json.loads(x) for x in bodies.read_text().splitlines()]
    first, check = reqs[-2], reqs[-1]
    sys_prompt = first["messages"][0]["content"]
    assert sys_prompt.startswith("You are Burrow's coding assistant") and story["system_prompt"][:40] not in sys_prompt
    assert first["temperature"] <= 0.3 and "dry_multiplier" not in first
    assert check["messages"][0]["content"].startswith("You are a strict code reviewer")
    assert any(e["type"] == "replace" and "package com.example.glowcap;" in e["text"] for e in evs)
    steps = [e for e in evs if e["type"] == "step" and e["id"] == "check"]
    assert steps[-1]["state"] == "done" and "fixed 1 thing" in steps[-1]["text"]
    saved = db.list_messages(conv["id"])[-1]
    assert "com.example.glowcap;" in saved["content"] and "glowcat" not in saved["content"]

    # a story message right after goes back to the Storyteller
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "She opens the door."})
    last = json.loads(bodies.read_text().splitlines()[-1])
    assert not last["messages"][0]["content"].startswith("You are Burrow's coding assistant")


def test_self_check_can_be_turned_off(client, monkeypatch, tmp_path):
    from burrow import coding
    bodies = tmp_path / "bodies.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    monkeypatch.setattr(coding, "online_ok", lambda: False)
    client.put("/api/code/settings", json={"code_self_check": False})
    try:
        conv = client.post("/api/conversations", json={}).json()
        evs = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "fake mod code in python please"}))
        assert not any(e["type"] == "replace" for e in evs)
        assert client.get("/api/code/settings").json()["code_self_check"] is False
    finally:
        client.put("/api/code/settings", json={"code_self_check": True})
