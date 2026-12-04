"""v0.45.1: cut-off pages finish in the same file, the self-check reads HTML/JS pages, and chats only become stories
when they are clearly asked to."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf

CAVE = """<!DOCTYPE html>
<html><head><title>Cave</title></head><body>
<script type="module">
import * as THREE from 'three';
const scene = new THREE.Scene();
const lights = [];
for (let i = 0; i < 4; i++) {
  lights.push({
    speed: 1 + Math.random(),
    phase: Math.random() * Math.PI * 2),
  });
}
</script>
</body></html>"""


def sse(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


# ---------------------------------------------------------------- JavaScript checks

def test_js_balance_finds_the_stray_paren_from_bens_cave():
    from burrow import coding
    why = coding.js_balance("const a = {\n  phase: Math.random() * Math.PI * 2),\n};")
    assert "extra or wrong `)`" in why and "line 2" in why


@pytest.mark.parametrize("code", [
    "const s = 'a ) b'; const t = `x ${y({a: 1})} )`; // )\n/* ] */ const r = /[)\\]]/g;",
    "const a = b / c; const d = (e) => { return [1, 2, 3].map((x) => x * 2); };",
    "if (a) { b(); } else { c(\")\"); }",
])
def test_js_balance_quiet_on_good_code(code):
    from burrow import coding
    assert coding.js_balance(code) == ""


def test_js_balance_spots_a_cut_off_script():
    from burrow import coding
    assert "never closed" in coding.js_balance("function go() {\n  const geo = new THREE.Mesh(geo")


def test_lint_reads_artifact_pages():
    from burrow import coding
    text = f'Here is the cave.\n<artifact id="cave" type="html" title="Cave">\n{CAVE}\n</artifact>'
    blocks = coding.code_blocks(text)
    assert blocks and blocks[0].get("artifact") and blocks[0]["lang"] == "html"
    probs = coding.lint(text)
    assert any("syntax error" in p and "page line 11" in p for p in probs), probs
    # three.js from a CDN is fine (Burrow has its own), other CDN links are flagged, cut-off pages too
    assert not any("three" in p for p in coding.js_problems('<script src="https://unpkg.com/three@0.156.0/build/three.module.js"></script>', "html"))
    assert any("internet" in p for p in coding.js_problems('<script src="https://code.jquery.com/jquery.js"></script>', "html"))
    assert any("cut off" in p for p in coding.js_problems("<html><body><p>hi", "html"))


# ---------------------------------------------------------------- finishing a cut-off page

def test_open_block_and_continue_prompt():
    from burrow import coding
    cut = 'Sure!\n<artifact id="cave" type="html" title="Cave">\n<html>\nconst m = new THREE.Mesh(geo'
    assert coding.open_block(cut) == "artifact"
    assert coding.open_block("```python\nprint(1)") == "fence"
    assert coding.open_block("all done") == ""
    p = coding.continue_prompt(cut, "PLAIN")
    assert "new THREE.Mesh(geo" in p and "do NOT start a new <artifact>" in p
    assert coding.continue_prompt("The end of the chapter", "PLAIN") == "PLAIN"


def test_join_continuation_drops_repeats():
    from burrow import coding
    old = '<artifact id="c" type="html" title="C">\n<html>\nconst a = 1;\nconst m = new THREE.Mesh(geo'
    # the model starts again with the opener and the last line
    new = '<artifact id="c" type="html" title="C">\nconst m = new THREE.Mesh(geo, mat);\n</html>\n</artifact>'
    joined = coding.join_continuation(old, new)
    assert joined.count("<artifact") == 1 and "new THREE.Mesh(geo, mat);" in joined
    assert joined.count("THREE.Mesh") == 1
    # a clean continuation is glued on without a space
    assert coding.join_continuation(old, ", mat);\n</html>\n</artifact>").endswith("Mesh(geo, mat);\n</html>\n</artifact>")
    # plain text still gets its space
    assert coding.join_continuation("She ran", "into the night.") == "She ran into the night."


def test_web_pages_and_3d_count_as_coding():
    from burrow import coding
    assert coding.wants("make me an interactive 3d scene of a glowing cave in three.js")
    assert coding.wants("Build a web page that shows a clock")


# ---------------------------------------------------------------- story or assistant

@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Kinds-GGUF" / "kinds-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        m = next(x for x in c.get("/api/models").json() if x["repo"] == "someone/Kinds-GGUF")
        assert c.post(f"/api/models/{m['id']}/load", json={"ctx": 8192}).json()["state"] == "ready"
        yield c


@pytest.mark.parametrize("text", [
    "Write a story about a dragon who lost her hoard",
    "Let's do a role-play where you are a pirate captain",
    "Once upon a time, a fox lived in a burrow.",
    "tell me a bedtime tale about the moon",
])
def test_story_requests(text):
    from burrow import modes
    assert modes.story_request(text)


@pytest.mark.parametrize("text", [
    "Make an interactive 3d cave in three.js",
    "write a python script that sorts my photos",
    "What's the weather like on Mars?",
    "Build a web app for writing stories",
    "hello",
])
def test_not_story_requests(text):
    from burrow import modes
    assert not modes.story_request(text)


def test_auto_project_picks_from_first_message(client):
    from burrow import db
    p = client.post("/api/projects", json={"name": "Mixed", "kind": "auto"}).json()
    assert p["kind"] == "auto" and p["character_id"] is None

    code = client.post("/api/conversations", json={"project_id": p["id"]}).json()
    assert client.get(f"/api/conversations/{code['id']}").json()["story"] is False  # nothing said yet: assistant
    client.post(f"/api/conversations/{code['id']}/chat", json={"content": "What is a good name for a cat?"})
    c = client.get(f"/api/conversations/{code['id']}").json()
    assert c["settings"]["kind"] == "assistant" and c["character_id"] is None and c["story"] is False

    tale = client.post("/api/conversations", json={"project_id": p["id"]}).json()
    client.post(f"/api/conversations/{tale['id']}/chat", json={"content": "Write a story about a lighthouse keeper"})
    t = client.get(f"/api/conversations/{tale['id']}").json()
    teller = next(x for x in db.list_characters() if x["name"] == "Storyteller")
    assert t["settings"]["kind"] == "story" and t["character_id"] == teller["id"] and t["story"] is True

    # decided once: a later story-ish message doesn't flip the assistant chat
    client.post(f"/api/conversations/{code['id']}/chat", json={"content": "Write a story about that cat"})
    assert client.get(f"/api/conversations/{code['id']}").json()["settings"]["kind"] == "assistant"


def test_project_kinds_and_old_projects(client):
    old = client.post("/api/projects", json={"name": "Old world"}).json()  # made the old way: still stories
    assert old["kind"] == ""
    conv = client.post("/api/conversations", json={"project_id": old["id"]}).json()
    assert client.get(f"/api/conversations/{conv['id']}").json()["story"] is True

    client.patch(f"/api/projects/{old['id']}", json={"kind": "assistant"})
    assert client.get(f"/api/conversations/{conv['id']}").json()["story"] is False
    assert client.patch(f"/api/projects/{old['id']}", json={"kind": "nonsense"}).status_code == 422

    plain = client.post("/api/conversations", json={}).json()
    assert client.get(f"/api/conversations/{plain['id']}").json()["story"] is False


def test_cut_off_page_finishes_in_the_same_artifact_even_in_a_story_chat(client):
    from burrow import artifacts, db
    story = next(c for c in client.get("/api/characters").json() if c["name"] == "Storyteller")
    conv = client.post("/api/conversations", json={"character_id": story["id"]}).json()
    evs = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "cut page please"}))
    assert any(e["type"] == "step" and e["id"] == "more" for e in evs)
    saved = db.list_messages(conv["id"])[-1]["content"]
    assert saved.count("<artifact") == 1 and saved.count("new Mesh") == 1, saved
    page = artifacts.parse(saved)
    assert page["artifacts"] and "new Mesh(geo, mat);" in page["artifacts"][0]["content"]
