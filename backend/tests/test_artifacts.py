"""Artifacts, pick lists and switching to the building model, tested against the stand-in llama-server."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    write_gguf(config.LLM_DIR / "someone__Writer-GGUF" / "writer-Q4_K_M.gguf")
    write_gguf(config.LLM_DIR / "someone__Coder-GGUF" / "coder-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def sse(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


# ---------- the parser ----------

def test_parse_tagged_artifact_and_choices():
    from burrow.artifacts import parse
    r = parse('Here you go.\n<artifact id="todo" type="html" title="To-do">\n<div>hi</div>\n</artifact>\nNext?\n'
              "<choices>\n- Make it blue\n- **Add dark mode**\n1. Add a timer\n</choices>")
    assert [s["kind"] for s in r["segments"]] == ["text", "artifact", "text"]
    a = r["artifacts"][0]
    assert a == {"id": "todo", "type": "html", "title": "To-do", "language": "", "content": "<div>hi</div>", "complete": True}
    assert r["choices"]["options"] == ["Make it blue", "Add dark mode", "Add a timer"]
    assert "<choices>" not in "".join(s.get("text", "") for s in r["segments"])


@pytest.mark.parametrize("raw,kind,ident", [
    ("<artifact identifier=flow type=application/vnd.ant.mermaid title='Flow'>graph TD\nA-->B</artifact>", "mermaid", "flow"),
    ('<artifact type="image/svg+xml" title="Logo">\n```svg\n<svg viewBox="0 0 10 10"></svg>\n```\n</artifact>', "svg", "logo"),
    ('<artifact title="My Plan" type="md"># Plan\n- a</artifact>', "markdown", "my-plan"),
    ('<artifact id="x" title="Script" type="code" language="python">print(1)</artifact>', "code", "x"),
    ('<artifact id="p" title="Page">\n<!doctype html><html></html>', "html", "p"),  # no closing tag, no type
])
def test_parse_forgives_local_model_slipups(raw, kind, ident):
    from burrow.artifacts import parse
    a = parse(raw)["artifacts"][0]
    assert a["type"] == kind and a["id"] == ident
    assert "```" not in a["content"]


def test_parse_promotes_plain_fences():
    from burrow.artifacts import parse
    page = "```html\n<!doctype html>\n<html><head><title>Shop</title></head><body>x</body></html>\n```"
    r = parse("Sure:\n" + page + "\nDone.")
    assert r["artifacts"][0]["type"] == "html" and r["artifacts"][0]["title"] == "Shop"
    assert parse("```mermaid\ngraph TD\nA-->B\n```")["artifacts"][0]["type"] == "mermaid"
    # a small snippet stays an ordinary code block
    assert parse("```html\n<b>bold</b>\n```")["artifacts"] == []
    assert parse("```python\nprint(1)\n```")["artifacts"] == []


def test_wants_builder():
    from burrow.artifacts import wants_builder
    for t in ("Make me an HTML page for my bakery", "can you draw a flowchart of this", "build a little timer app",
              "fix this python bug", "design a pick list of story ideas"):
        assert wants_builder(t), t
    for t in ("hello!", "Continue the story", "What happens when Mira opens the door?", "tell me a joke"):
        assert not wants_builder(t), t


# ---------- the prompt and the setting ----------

def test_prompt_on_by_default_and_switchable(client):
    from burrow import context, db
    conv = client.post("/api/conversations", json={}).json()
    c = db.get_conversation(conv["id"])
    assert "<artifact" in context.compose_system(c, None)
    client.patch(f"/api/conversations/{conv['id']}", json={"settings": {"artifacts": False}})
    assert "<artifact" not in context.compose_system(db.get_conversation(conv["id"]), None)
    assert client.put("/api/settings", json={"artifacts": False}).json()["artifacts"] is False
    other = client.post("/api/conversations", json={}).json()
    assert "<artifact" not in context.compose_system(db.get_conversation(other["id"]), None)
    client.put("/api/settings", json={"artifacts": True})


# ---------- end to end with the stand-in model, including the builder switch ----------

def _model(client, repo):
    return next(m for m in client.get("/api/models").json() if m["repo"] == repo)


def test_builder_switch_and_back(client):
    writer, coder = _model(client, "someone/Writer-GGUF"), _model(client, "someone/Coder-GGUF")
    assert client.post(f"/api/models/{writer['id']}/load", json={"ctx": 4096}).json()["state"] == "ready"
    s = client.put("/api/settings", json={"builder_model": coder["id"], "job_switch": True}).json()
    assert s["builder_model"] == coder["id"]
    conv = client.post("/api/conversations", json={}).json()
    chat = lambda t: sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": t}))  # noqa: E731

    ev = chat("Make me an HTML landing page for a bakery")
    steps = [e for e in ev if e["type"] == "step" and e["id"] == "job"]
    assert steps[0]["text"].startswith("Switching to") and steps[-1]["state"] == "done", steps
    reply = ev[-1]["message"]["content"]
    assert "coder-Q4_K_M.gguf" in reply and '<artifact id="landing-page"' in reply and "<choices>" in reply
    sysinfo = client.get("/api/system").json()
    assert sysinfo["llm"]["model_id"] == coder["id"] and sysinfo["job_switch"]["back_name"]

    # a follow-up on the artifact stays on the builder (and makes version 2)
    ev = chat("Make the header blue")
    assert not [e for e in ev if e["type"] == "step" and e["id"] == "job"]
    assert "#2f6fdf" in ev[-1]["message"]["content"]

    # moving on to something else: first reply is plain, the next message switches back
    chat("thanks! now tell me a joke")
    ev = chat("and another one")
    steps = [e for e in ev if e["type"] == "step" and e["id"] == "job"]
    assert steps and steps[0]["text"].startswith("Switching back"), steps
    assert client.get("/api/system").json()["llm"]["model_id"] == writer["id"]
    assert client.get("/api/system").json()["job_switch"] is None


def test_builder_switch_off_and_button(client):
    writer, coder = _model(client, "someone/Writer-GGUF"), _model(client, "someone/Coder-GGUF")
    client.post(f"/api/models/{writer['id']}/load", json={"ctx": 4096})
    client.put("/api/settings", json={"builder_model": coder["id"], "job_switch": False})
    conv = client.post("/api/conversations", json={}).json()
    ev = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "build a timer app"}))
    assert not [e for e in ev if e["type"] == "step" and e["id"] == "job"]
    assert "writer-Q4_K_M.gguf" in ev[-1]["message"]["content"]

    client.put("/api/settings", json={"job_switch": True})
    ev = sse(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "make another html page"}))
    assert client.get("/api/system").json()["llm"]["model_id"] == coder["id"]
    r = client.post("/api/jobswitch/back").json()
    assert r["switched"] and r["model_id"] == writer["id"]
    client.put("/api/settings", json={"builder_model": "auto"})


def test_auto_builder_needs_recommended_coding_model(client):
    from burrow import jobswitch
    client.put("/api/settings", json={"builder_model": "auto"})
    assert jobswitch.builder() is None  # the test models aren't the recommended ones
    assert client.get("/api/settings").json()["builder_auto"] is None


def test_artifacts_page_lists_newest_version_of_each(client):
    from burrow import db
    conv = db.create_conversation("Timer chat", None, "")
    db.add_message(conv["id"], "assistant", '<artifact id="timer" type="html" title="Timer">\n<html><body>v1</body></html>\n</artifact>')
    db.add_message(conv["id"], "assistant", '<artifact id="timer" type="html" title="Timer">\n<html><body>v2</body></html>\n</artifact>')
    db.add_message(conv["id"], "assistant", "Here's a diagram:\n```mermaid\ngraph TD; A-->B\n```")
    db.add_message(conv["id"], "assistant", '<artifact id="half" type="html" title="Half">\n<html>')  # cut off: not listed
    got = [a for a in client.get("/api/artifacts").json() if a["conversation_id"] == conv["id"]]
    by = {a["id"]: a for a in got}
    assert set(by) == {"timer", by.get("timer") and next(k for k in by if k != "timer")}
    assert by["timer"]["versions"] == 2 and "v2" in by["timer"]["preview"] and by["timer"]["chat_title"] == "Timer chat"
    assert any(a["type"] == "mermaid" and a["preview"] == "" for a in got)


def test_delete_chat_by_post_for_tab_close(client):
    """v0.21.0: closing the tab during the Undo wait sends a POST (sendBeacon can't send DELETE)."""
    from burrow import db
    conv = db.create_conversation("Gone soon", None, "")
    assert client.post(f"/api/conversations/{conv['id']}/delete").json() == {"ok": True, "trash": True}
    assert db.get_conversation(conv["id"])["settings"]["trashed"]  # v0.89.2 in the Trash for a day
