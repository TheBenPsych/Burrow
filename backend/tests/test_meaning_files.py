"""v0.28.0: past-chat search, meaning search fallbacks, run code for answers, and real Word/Excel/PowerPoint/PDF files."""
import asyncio
import base64
import io
import json

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


@pytest.fixture(scope="module")
def client(_env):
    from burrow import config, main
    write_gguf(config.LLM_DIR / "mf__Test-GGUF" / "mf-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def _load(client):
    m = next(x for x in client.get("/api/models").json() if x["repo"] == "mf/Test-GGUF")
    client.post(f"/api/models/{m['id']}/load", json={"ctx": 8192})


def _last_system(path):
    """The instructions plus the per-message notes in front of the newest message (v0.36.2), as the model reads them."""
    msgs = json.loads(path.read_text().splitlines()[-1])["messages"]
    last = msgs[-1]["content"]
    if isinstance(last, list):
        last = " ".join(p.get("text", "") for p in last if p.get("type") == "text")
    return msgs[0]["content"] + "\n\n" + (last if msgs[-1]["role"] == "user" else "")


def test_word_excel_powerpoint_pdf(client):
    md = "# Plan\n\nSome **bold** text.\n\n- one\n1. first\n\n| Item | Cost |\n|---|---|\n| Rent | $1,200 |\n| Share | 40% |\n"
    for name, magic in (("Plan.docx", b"PK"), ("Plan.xlsx", b"PK"), ("Plan.pptx", b"PK"), ("Plan.pdf", b"%PDF")):
        r = client.post("/api/files/make", json={"name": name, "content": md})
        assert r.status_code == 200 and r.content[:len(magic)] == magic, name
        assert "attachment" in r.headers["content-disposition"]
    from openpyxl import load_workbook
    r = client.post("/api/files/make", json={"name": "Budget.xlsx", "content":
                    "## Money\n| What | Amount |\n|---|---|\n| Rent | 1,200 |\n| Total | =SUM(B2:B2) |"})
    ws = load_workbook(io.BytesIO(r.content))["Money"]
    assert ws["B2"].value == 1200 and ws["B3"].value == "=SUM(B2:B2)" and ws["A1"].font.bold
    from pptx import Presentation
    r = client.post("/api/files/make", json={"name": "Deck.pptx", "content":
                    "# Hello\n\nA talk\n\n# Two\n- a\n- b\nNotes: say hi"})
    deck = Presentation(io.BytesIO(r.content))
    assert len(deck.slides) == 2 and deck.slides[1].notes_slide.notes_text_frame.text == "say hi"
    r = client.post("/api/files/make", json={"name": "../evil.exe", "content": "x"})
    assert r.status_code == 200 and ".exe" in r.headers["content-disposition"] and r.headers["content-disposition"].endswith(".txt")


def test_spreadsheet_and_slides_attach(client):
    from openpyxl import Workbook

    from burrow import attachments
    wb = Workbook()
    wb.active.title = "Scores"
    wb.active.append(["Name", "Score"])
    wb.active.append(["Ann", 7])
    buf = io.BytesIO()
    wb.save(buf)
    text, _ = attachments.extract_text("s.xlsx", buf.getvalue())
    assert "## Sheet: Scores" in text and "Ann,7" in text
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/attachments",
                    json={"name": "s.xlsx", "data": base64.b64encode(buf.getvalue()).decode()})
    assert r.status_code == 200 and r.json()["kind"] == "file"


def test_past_chats_found_and_rules(client, monkeypatch, tmp_path):
    from burrow import db, meaning
    old = client.post("/api/conversations", json={}).json()
    db.update_conversation(old["id"], {"title": "Sister birthday party"})
    db.add_message(old["id"], "user", "Help me plan a birthday party for my sister Emma with a pirate theme")
    db.add_message(old["id"], "assistant", "Pirate party: treasure hunt, eye patches, a ship cake.")
    other = client.post("/api/conversations", json={}).json()
    db.add_message(other["id"], "user", "Fix my gradle build")
    hidden = client.post("/api/conversations", json={"incognito": True}).json()
    db.add_message(hidden["id"], "user", "secret pirate birthday plan")

    conv = client.post("/api/conversations", json={}).json()
    c = db.get_conversation(conv["id"])
    assert meaning.wants_recall("What did we decide for the pirate birthday party last time?")
    assert not meaning.wants_recall("Write a poem about the sea")
    hits = meaning.search_chats("what did we decide about the pirate birthday party?", c)
    assert hits and hits[0]["conversation_id"] == old["id"] and "treasure hunt" in hits[0]["text"]
    assert all(h["conversation_id"] not in (hidden["id"], conv["id"]) for h in hits)

    bodies = tmp_path / "b.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    _load(client)
    client.post(f"/api/conversations/{conv['id']}/chat",
                json={"content": "Remember what we talked about for my sister's pirate birthday party?"})
    system = _last_system(bodies)
    assert "FROM THE USER'S PAST CHATS" in system and "Sister birthday party" in system
    assert "MAKING FILES" not in system
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Make me a Word document with a packing list"})
    assert "MAKING FILES" in _last_system(bodies)
    client.put("/api/meaning", json={"recall": False})
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Remember the pirate party we talked about?"})
    assert "FROM THE USER'S PAST CHATS" not in _last_system(bodies)
    client.put("/api/meaning", json={"recall": True})
    st = client.get("/api/meaning").json()
    assert st["installed"] is False and st["recall"] is True


def test_big_project_knowledge_and_memories_are_picked():
    from burrow import meaning
    filler = "\n\n".join(f"Paragraph {i} about the weather in the northern valley and its farms." for i in range(200))
    project = {"name": "P", "notes": [
        {"id": "a", "title": "World", "content": filler + "\n\nThe dragon Vorn sleeps under the glass mountain.",
         "enabled": True, "keys": ""},
        {"id": "b", "title": "Lore", "content": "Keyed lore", "enabled": True, "keys": "castle"}]}
    fitted, cut = meaning.fit_project(project, "Where does the dragon Vorn sleep?", 300)
    text = " ".join(n["content"] for n in fitted["notes"])
    assert cut > 0 and "glass mountain" in text and "Keyed lore" in text
    same, cut = meaning.fit_project(project, "x", 10 ** 6)
    assert same is project and cut == 0
    mems = [{"id": str(i), "text": f"Filler memory number {i} about nothing much at all"} for i in range(80)]
    mems.insert(3, {"id": "cat", "text": "The user has a cat called Biscuit."})
    picked = meaning.pick_memories(mems, "what's my cat called?", 120)
    assert any(m["id"] == "cat" for m in picked) and sum(len(m["text"]) // 3 + 3 for m in picked) <= 130


def test_meaning_model_used_when_on(monkeypatch, tmp_path):
    from burrow import meaning
    vocab = ["party", "birthday", "cake", "gradle", "build", "java"]

    def fake_embed(texts, query=False):
        out = []
        for t in texts:
            v = [float(t.lower().count(w)) for w in vocab] + [0.01]
            n = sum(x * x for x in v) ** 0.5
            out.append([x / n for x in v])
        return out
    monkeypatch.setattr(meaning.embedder, "embed", fake_embed)
    monkeypatch.setattr(meaning.Embedder, "on", lambda self: True)
    r = meaning.rank("cake for a birthday", [("x", "a birthday party with cake"), ("y", "gradle java build")])
    assert r[0][1] == "x" and r[0][2] is True and r[0][0] > 0.8
    r2 = meaning.rank("cake for a birthday", [("x", "a birthday party with cake")])  # stored vector reused
    assert abs(r2[0][0] - r[0][0]) < 1e-5


def test_run_code_for_answers(monkeypatch):
    from burrow import calc
    assert calc.wanted("What is 15% of 2,340?", []) and calc.wanted("hi", [{"name": "a.csv"}])
    assert not calc.wanted("Tell me a story about a fox", [])
    seen = {}

    async def fake_tools(msgs, tools, params):
        if any(m["role"] == "tool" for m in msgs):
            return {"content": "done", "tool_calls": []}
        return {"content": "", "tool_calls": [{"id": "c1", "name": "run_python",
                                               "arguments": json.dumps({"code": "print(0.15 * 2340)"})}]}

    async def fake_run(cid, files, code):
        seen["code"] = code
        return "351.0", 0.4, True
    monkeypatch.setattr(calc, "run_code", fake_run)

    async def go():
        return [x async for x in calc.work_out("c", "What is 15% of 2340?", [], [], fake_tools)]
    out = asyncio.run(go())
    assert seen["code"] == "print(0.15 * 2340)"
    assert any(x[0] == "step" and x[2].startswith("Ran code") for x in out)
    assert out[-1][0] == "found" and "351.0" in out[-1][2]

    async def no_calls(msgs, tools, params):
        return {"content": "SKIP", "tool_calls": []}
    assert asyncio.run(_collect(calc.work_out("c", "2+2", [], [], no_calls))) == []


async def _collect(agen):
    return [x async for x in agen]
