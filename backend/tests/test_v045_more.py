"""v0.45.0: graphics card watcher, listen to anything, character share packs, ask your folder."""
import base64
import io
import json
import subprocess
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from conftest import write_gguf
from test_images import SDXL, SDXL_LORA
from test_video import put


@pytest.fixture(scope="module")
def client(_env):
    from burrow import config, main
    write_gguf(config.LLM_DIR / "fo__Test-GGUF" / "fo-Q4_K_M.gguf")
    put("checkpoints", "share-base.safetensors", SDXL)
    put("loras", "mara-trained.safetensors", SDXL_LORA)
    put("loras", "soft-light.safetensors", SDXL_LORA)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        from burrow import llm  # let background jobs (chat titles) finish before the next test file
        deadline = time.time() + 60
        while (llm.manager.active > 0 or any(not t.done() for t in config._background)) and time.time() < deadline:
            time.sleep(0.2)


def test_gpu_watcher_reads_heat_and_power(monkeypatch):
    from burrow import gpu
    monkeypatch.setattr(gpu.shutil, "which", lambda x: "/usr/bin/nvidia-smi")
    calls = []

    def run(exe, fields):
        calls.append(fields)
        if "power.draw" in fields and len(calls) == 1:
            raise subprocess.CalledProcessError(6, "nvidia-smi")  # an old driver that doesn't know the extra fields
        return ["NVIDIA GeForce RTX 3090, 24576, 9000, 15576, 97, 86" + (", 341.5, 350.0, 78, 1890" if "power" in fields else "")]
    monkeypatch.setattr(gpu, "_run", run)
    monkeypatch.setattr(gpu, "_extra_ok", True)
    gpu.history.clear()
    gpu.invalidate()
    s = gpu.status(0)
    assert s["temp_c"] == 86 and s["hot"] and s["power_w"] == 0 and len(calls) == 2  # asked again without the extras
    monkeypatch.setattr(gpu, "_extra_ok", True)
    gpu.invalidate()
    s = gpu.status(0)
    assert s["power_w"] == 341.5 and s["power_limit_w"] == 350 and s["fan_pct"] == 78 and s["clock_mhz"] == 1890
    w = gpu.watch()
    assert w["hot_c"] == gpu.HOT_C and len(w["history"]) >= 2 and w["history"][-1]["power_w"] == 341.5
    gpu.invalidate()


def test_listen_to_anything(client, monkeypatch):
    from burrow import voice_plus, websearch
    t = voice_plus.clean_for_listening("# Title\n\nThe fox ran ac-\nross the field\nand stopped.\n\n12\n\nSee https://x.org [here](https://y.org).")
    assert t == "Title\n\nThe fox ran across the field and stopped.\n\nSee here."
    started = []

    async def fake_start(b):
        started.append((b.kind, b.id, b.feeling))
        voice_plus.books["b1"] = {"id": "b1", "state": "working", "status": "", "created_at": 1.0}
        return voice_plus.books["b1"]
    monkeypatch.setattr(voice_plus, "start_book", fake_start)
    r = client.post("/api/audiobooks/listen", json={"text": "A long enough text to read aloud for the test.", "title": "Note"})
    assert r.status_code == 200 and started[-1][0] == "text"
    assert voice_plus.docs[started[-1][1]] == ("Note", "A long enough text to read aloud for the test.")
    from docx import Document
    d = Document()
    d.add_paragraph("Chapter one. It was a cold morning in the hills.")
    buf = io.BytesIO()
    d.save(buf)
    r = client.post("/api/audiobooks/listen", json={"file_name": "Hills.docx", "file_b64": base64.b64encode(buf.getvalue()).decode()})
    assert r.status_code == 200 and voice_plus.docs[started[-1][1]][0] == "Hills"

    async def fake_read(url, limit=12000):
        return {"url": url, "title": "An article", "text": "Paragraph one of a good article about foxes and hills."}
    monkeypatch.setattr(websearch, "read", fake_read)
    r = client.post("/api/audiobooks/listen", json={"url": "https://example.org/a"})
    assert r.status_code == 200 and voice_plus.docs[started[-1][1]][0] == "An article"
    assert client.post("/api/audiobooks/listen", json={"text": "short"}).status_code == 400
    assert any(b["id"] == "b1" for b in client.get("/api/audiobooks").json())
    voice_plus.books.pop("b1", None)


def test_character_share_pack_round_trip(client):
    from burrow import config, db, voice_plus
    models = {m["files"][0].split("/")[-1]: m for m in db.list_models()}
    base, trained, look_lora = models["share-base.safetensors"], models["mara-trained.safetensors"], models["soft-light.safetensors"]
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    Image.new("RGB", (64, 96), (200, 100, 50)).save(config.GALLERY_DIR / "mara-portrait.png")
    img = db.add_image("mara-portrait.png", 64, 96, "portrait", {})
    voice_plus.SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    (voice_plus.SAMPLES_DIR / "0123456789abcdef.wav").write_bytes(b"RIFF fake wav")
    c = db.create_character({"name": "Mara", "description": "A fox ranger.", "look": "1girl, red hair, green eyes"})
    db.update_character(c["id"], {"portrait": img["id"],
                                  "look_recipe": {"model_id": base["id"], "steps": 28, "loras": [{"id": look_lora["id"], "strength": 0.6}]},
                                  "trained": {"lora_id": trained["id"], "trigger": "mara_rgr", "strength": 0.9},
                                  "wardrobe": {"outfits": [{"name": "Ranger", "tags": "green cloak"}]},
                                  "voice": {"feeling": {"sample": "0123456789abcdef.wav", "sample_text": "Hello"}}})
    info = client.get(f"/api/characters/{c['id']}/pack").json()
    assert {lo["role"] for lo in info["loras"]} == {"trained", "look"} and info["voice_clip"] and info["outfits"] == 1
    r = client.get(f"/api/characters/{c['id']}/pack/file")
    assert r.status_code == 200 and "Mara.burrowchar" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert {"character.json", "portrait.png", "loras/mara-trained.safetensors", "voice/0123456789abcdef.wav"} <= set(z.namelist())
    data = json.loads(z.read("character.json"))
    assert data["base_model"]["file"] == "share-base.safetensors"
    small = client.get(f"/api/characters/{c['id']}/pack/file?loras=false").content
    assert len(small) < len(r.content) and not any(n.startswith("loras/") for n in zipfile.ZipFile(io.BytesIO(small)).namelist())

    out = client.post("/api/characters/pack", content=r.content).json()
    n = out["character"]
    assert n["id"] != c["id"] and n["name"] == "Mara (shared)" and out["loras"] == 2 and out["voice_clip"]
    assert n["trained"]["lora_id"] == trained["id"] and n["trained"]["trigger"] == "mara_rgr"  # same file: reused
    assert n["look_recipe"]["model_id"] == base["id"] and n["look_recipe"]["loras"][0]["id"] == look_lora["id"]
    assert n["voice"]["feeling"]["sample"] != "0123456789abcdef.wav"
    assert (voice_plus.SAMPLES_DIR / n["voice"]["feeling"]["sample"]).exists()
    assert n["wardrobe"]["outfits"][0]["name"] == "Ranger" and n["portrait"]
    assert client.post("/api/characters/pack", content=b"not a zip").status_code == 400


def _last_system(path):
    msgs = json.loads(path.read_text().splitlines()[-1])["messages"]
    last = msgs[-1]["content"]
    if isinstance(last, list):
        last = " ".join(p.get("text", "") for p in last if p.get("type") == "text")
    return msgs[0]["content"] + "\n\n" + (last if msgs[-1]["role"] == "user" else "")


def test_ask_your_folder(client, monkeypatch, tmp_path):
    from burrow import folder
    p = client.post("/api/projects", json={"name": "Garden"}).json()
    enc = lambda s: base64.b64encode(s.encode()).decode()  # noqa: E731
    r = client.post(f"/api/projects/{p['id']}/folder", json={"files": [
        {"path": "garden/plan.md", "data": enc("# Plan\n\nTomatoes go in the sunny south corner, basil next to them.")},
        {"path": "garden/costs.csv", "data": enc("item,cost\nseeds,12\nsoil,30\n")},
        {"path": "garden/.git/config", "data": enc("[core]")},
        {"path": "garden/photo.jpg", "data": enc("not text")}]}).json()
    assert r["added"] == 2 and r["skipped_count"] == 2
    listed = client.get(f"/api/projects/{p['id']}/folder").json()["files"]
    assert [f["path"] for f in listed] == ["garden/costs.csv", "garden/plan.md"]
    hits = folder.search(p["id"], "where do the tomatoes go?", 2000)
    assert hits and hits[0]["path"] == "garden/plan.md"

    bodies = tmp_path / "b.jsonl"
    monkeypatch.setenv("FAKE_LLAMA_BODIES", str(bodies))
    m = next(x for x in client.get("/api/models").json() if x["repo"] == "fo/Test-GGUF")
    client.post(f"/api/models/{m['id']}/load", json={"ctx": 8192})
    conv = client.post("/api/conversations", json={"project_id": p["id"]}).json()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={"content": "Where should the tomatoes go?"})
    assert "Found it in: plan.md" in r.text
    system = _last_system(bodies)
    assert "FROM THE USER'S FOLDER" in system and "[File: garden/plan.md]" in system and "sunny south corner" in system
    # Same path again replaces the file; removing works; deleting the project removes the folder too.
    client.post(f"/api/projects/{p['id']}/folder", json={"files": [{"path": "garden/plan.md", "data": enc("Tomatoes: north side now.")}]})
    assert "north side" in folder.search(p["id"], "tomatoes", 2000)[0]["text"]
    fid = client.get(f"/api/projects/{p['id']}/folder").json()["files"][0]["id"]
    client.delete(f"/api/projects/{p['id']}/folder/{fid}")
    assert len(client.get(f"/api/projects/{p['id']}/folder").json()["files"]) == 1
    client.delete(f"/api/projects/{p['id']}")
    assert not folder.has_files(p["id"])
