import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def _pdf(pages):
    """A tiny real PDF with one line of text per page (fpdf2)."""
    from fpdf import FPDF
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    for t in pages:
        pdf.add_page()
        pdf.multi_cell(0, 8, t)
    return bytes(pdf.output())


def test_tutor_and_teach_start_chats(client):
    from burrow import db
    r = client.post("/api/learn/tutor", json={"language": "spanish", "level": "beginner", "native": "English"}).json()
    c = db.get_conversation(r["conversation"]["id"])
    assert c["title"] == "Learning Spanish" and "Spanish tutor" in c["system_prompt"]
    assert c["settings"]["kind"] == "tutor"
    t = client.post("/api/learn/teach", json={"topic": "how volcanoes work"}).json()
    assert "volcanoes" in t["first"] and db.get_conversation(t["conversation"]["id"])["settings"]["kind"] == "teach"


def test_flashcards_spaced(client):
    from burrow import learning
    n = client.post("/api/learn/cards", json={"deck": "Test deck", "text": "la manzana :: the apple\nel pan :: the bread\nel pan :: dupe"}).json()
    assert n["added"] == 2
    d = next(x for x in client.get("/api/learn/decks").json() if x["deck"] == "Test deck")
    assert d["cards"] == 2 and d["due"] == 2
    cards = client.get("/api/learn/review?deck=Test deck").json()
    g = client.post(f"/api/learn/cards/{cards[0]['id']}/grade", json={"knew": True}).json()
    assert g["box"] == 1
    assert len(client.get("/api/learn/review?deck=Test deck").json()) == 1
    assert learning.pairs_from('[{"front": "a", "back": "b"}]') == [("a", "b")]
    client.delete("/api/learn/decks/Test deck")


def test_read_with_me_picks_pages(client):
    from burrow import db, learning
    pages = ["Welcome to the manual. " * 40, "The boiler pressure should be 1.5 bar. " * 40,
             "Garden hose care and storage. " * 40] + ["Other filler text here. " * 40] * 20
    r = client.post("/api/learn/read?name=Boiler manual.pdf", content=_pdf(pages)).json()
    assert r["pages"] == len(pages) and not r["scanned"]
    conv = db.get_conversation(r["conversation"]["id"])
    note, step = learning.reading_note(conv, "What should the boiler pressure be?")
    assert "[Page 2]" in note and "page 2" in step.lower()
    note, _ = learning.reading_note(conv, "what's on page 3")
    assert "[Page 3]" in note
    f = client.get(f"/api/learn/read/{conv['settings']['reading']}/file")
    assert f.status_code == 200 and f.content.startswith(b"%PDF")
    assert client.post("/api/learn/read", content=b"not a pdf").status_code == 400


def test_cards_from_chat_and_scan(client, monkeypatch):
    from burrow import db, everyday
    c = db.create_conversation("Learn: volcanoes", None, "")
    db.add_message(c["id"], "user", "Teach me volcanoes")
    db.add_message(c["id"], "assistant", "Magma is melted rock under the ground.")

    async def fake_ask(system, user, images=None, max_tokens=2000, temp=0.5):
        if images:
            return "Dear Ben,\nThe text."
        return '[{"front": "What is magma?", "back": "Melted rock under the ground"}]'
    monkeypatch.setattr(everyday, "ask", fake_ask)
    r = client.post(f"/api/learn/cards/from-chat/{c['id']}").json()
    assert r["added"] == 1 and r["deck"] == "Learn: volcanoes"
    s = client.post("/api/learn/scan", json={"images": ["data:image/png;base64,iVBORw0KGgo="]}).json()
    assert s["text"].startswith("Dear Ben")
    client.delete(f"/api/learn/decks/{r['deck']}")


def test_pc_help(client):
    r = client.post("/api/learn/pc-help", json={"problem": "It is slow", "error": "0x80070005"}).json()
    assert "Memory:" in r["facts"] and "0x80070005" in r["first"]
