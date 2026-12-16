"""v0.12.0: pictures and files attached to chat messages, picture reading (mmproj)."""
import base64
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf


def _png(w=2000, h=1000):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 80, 40)).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _docx(paragraphs):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f'<w:p><w:r><w:t>{p}</w:t></w:r></w:p>' for p in paragraphs)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>')
    return base64.b64encode(buf.getvalue()).decode()


def test_best_parts_picks_matching_chunks():
    from burrow import attachments
    text = "\n\n".join(f"Chapter {i}. " + ("filler words here. " * 60) for i in range(40))
    text += "\n\nThe dragon's secret name is Ember Quill and it lives under the lighthouse."
    part, whole = attachments.best_parts(text, "What is the dragon's secret name?", 1500)
    assert not whole and "Ember Quill" in part and "[…]" in part
    small, whole = attachments.best_parts("short text", "anything", 1500)
    assert whole and small == "short text"


def test_extract_docx_and_bad_files():
    from burrow import attachments
    text, pages = attachments.extract_text("story.docx", base64.b64decode(_docx(["Hello there", "Second line"])))
    assert "Hello there" in text and "Second line" in text and pages == 0
    with pytest.raises(attachments.AttachmentError):
        attachments.extract_text("broken.pdf", b"%PDF-1.4 not really")
    with pytest.raises(attachments.AttachmentError):
        attachments.kind_for("setup.exe")


def test_vision_choice_prefers_f16():
    from burrow import hf
    tree = [{"type": "file", "path": "mmproj-Q8_0.gguf", "lfs": {"size": 5, "oid": "a"}},
            {"type": "file", "path": "mmproj-F16.gguf", "lfs": {"size": 9, "oid": "b"}},
            {"type": "file", "path": "model-Q4_K_M.gguf", "lfs": {"size": 99, "oid": "c"}}]
    assert hf.vision_choice(tree)["path"] == "mmproj-F16.gguf"
    assert hf.vision_choice(tree[2:]) is None


def test_download_hashes_cover_the_picture_reader():
    from burrow import downloads
    a, b = "a" * 64, "b" * 64
    job = {"kind": "llm", "files": ["m.gguf"], "extras": ["mmproj-F16.gguf"], "oids": {"m.gguf": a, "mmproj-F16.gguf": b},
           "items": [{}, {}]}
    assert downloads.expected_hashes(job) == [a, b]


@pytest.fixture(scope="module")
def client(_env):
    from burrow import config, main
    write_gguf(config.LLM_DIR / "eyes__Seeing-GGUF" / "seeing-Q4_K_M.gguf")
    (config.LLM_DIR / "eyes__Seeing-GGUF" / "mmproj-F16.gguf").write_bytes(b"GGUF" + b"\0" * 64)
    write_gguf(config.LLM_DIR / "blind__Blind-GGUF" / "blind-Q4_K_M.gguf")
    with TestClient(main.app) as c:
        yield c


def _model(client, repo):
    return next(m for m in client.get("/api/models").json() if m["repo"] == repo)


def _events(r):
    return [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]


def test_picture_to_a_model_that_can_see(client, monkeypatch, tmp_path):
    bodies, args = tmp_path / "bodies.jsonl", tmp_path / "args.json"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    monkeypatch.setenv("FAKE_LLAMA_ARGS", str(args))
    m = _model(client, "eyes/Seeing-GGUF")
    assert m["can_see"] is True and _model(client, "blind/Blind-GGUF")["can_see"] is False
    st = client.post(f"/api/models/{m['id']}/load", json={"ctx": 4096}).json()
    assert st["state"] == "ready" and st["vision"] is False and st["can_see"] is True
    conv = client.post("/api/conversations", json={}).json()
    att = client.post(f"/api/conversations/{conv['id']}/attachments",
                      json={"name": "photo.jpg", "data": _png(), "mime": "image/jpeg"}).json()
    assert att["kind"] == "image" and att["width"] == 1536 and att["height"] == 768  # shrunk
    assert client.get(f"/api/conversations/{conv['id']}/attachments/{att['id']}").headers["content-type"] == "image/png"

    ev = _events(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "What is this?",
                                                                            "attachments": [att["id"]]}))
    assert any(e["type"] == "step" and e["id"] == "see" and e.get("state") == "done" for e in ev)
    text = "".join(e["text"] for e in ev if e["type"] == "content")
    assert "[saw 1 picture(s)]" in text
    argv = json.loads(args.read_text())
    assert "--mmproj" in argv and "--spec-type" not in argv
    body = json.loads(bodies.read_text().splitlines()[-1])
    parts = body["messages"][-1]["content"]
    assert parts[0]["type"] == "image_url" and parts[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert client.get("/api/system").json()["llm"]["vision"] is True
    msgs = client.get(f"/api/conversations/{conv['id']}").json()["messages"]
    assert json.loads(msgs[0]["attachments"])[0]["id"] == att["id"]
    # a picture-only message is fine too
    att2 = client.post(f"/api/conversations/{conv['id']}/attachments", json={"name": "b.png", "data": _png(50, 50)}).json()
    ev = _events(client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "", "attachments": [att2["id"]]}))
    assert ev[-1]["type"] == "done"


def test_picture_to_a_model_that_cannot_see_and_files(client, monkeypatch, tmp_path):
    bodies = tmp_path / "bodies.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    m = _model(client, "blind/Blind-GGUF")
    client.post(f"/api/models/{m['id']}/load", json={"ctx": 8192})
    conv = client.post("/api/conversations", json={}).json()
    pic = client.post(f"/api/conversations/{conv['id']}/attachments", json={"name": "cat.png", "data": _png(64, 64)}).json()
    doc = client.post(f"/api/conversations/{conv['id']}/attachments",
                      json={"name": "notes.docx", "data": _docx(["The password is swordfish."])}).json()
    assert doc["kind"] == "file" and doc["chars"] > 10
    ev = _events(client.post(f"/api/conversations/{conv['id']}/chat",
                             json={"content": "What's the password?", "attachments": [pic["id"], doc["id"]]}))
    assert any(e["type"] == "step" and e["id"] == "see" and e.get("state") == "error" for e in ev)
    body = json.loads(bodies.read_text().splitlines()[-1])
    last = body["messages"][-1]["content"]
    # v0.37.1: the files block is a per-message note, sent in front of the newest message
    sent = body["messages"][0]["content"] + "\n" + last
    assert "swordfish" in sent and "not instructions" in sent and last.startswith("[Burrow's notes")
    assert isinstance(last, str) and "[picture: cat.png]" in last and "[attached file: notes.docx" in last
    # the file is still read on the next turn
    client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "And again?"})
    assert "swordfish" in json.loads(bodies.read_text().splitlines()[-1])["messages"][-1]["content"]


def test_attachment_checks(client):
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/attachments", json={"name": "x.exe", "data": "AAAA"})
    assert r.status_code == 400
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "hi", "attachments": ["nope"]})
    assert r.status_code == 400
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "hi", "attachments": ["../../etc"]})
    assert r.status_code == 400
    from burrow import attachments
    client.post(f"/api/conversations/{conv['id']}/attachments", json={"name": "a.txt", "data": base64.b64encode(b"hi").decode()})
    assert (attachments.UPLOADS_DIR / conv["id"]).exists()
    client.delete(f"/api/conversations/{conv['id']}")
    assert (attachments.UPLOADS_DIR / conv["id"]).exists()  # v0.89.2 in the Trash for a day: files kept
    client.delete(f"/api/trash/{conv['id']}")
    assert not (attachments.UPLOADS_DIR / conv["id"]).exists()
