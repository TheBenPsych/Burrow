import io
import json
import zipfile

import numpy as np
import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def _pic(name, color=(200, 40, 40)):
    from PIL import Image, ImageDraw

    from burrow import config, db
    im = Image.new("RGB", (128, 128), (255, 255, 255))
    ImageDraw.Draw(im).ellipse((24, 24, 104, 104), fill=color)
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    im.save(config.GALLERY_DIR / name)
    return db.add_image(name, 128, 128, "test", {})["id"]


def _z(r):
    assert r.status_code == 200, r.text
    return zipfile.ZipFile(io.BytesIO(r.content))


def test_effects_ui_and_level(client):
    from burrow import gamemaker
    for kind in ("fire", "explosion", "rain", "lightning"):
        fr = gamemaker.effect_frames(gamemaker.EffectIn(kind=kind, frames=4, size=32))
        assert len(fr) == 4 and fr[0].size == (32, 32)
        assert any(f.getbbox() for f in fr)
    z = _z(client.post("/api/games/effect", json={"kind": "magic", "frames": 6, "size": 48}))
    assert json.loads(z.read("sheet.json"))["frames"] == 6
    assert client.post("/api/games/effect/preview", json={"kind": "smoke", "frames": 4, "size": 32}).content[:3] == b"GIF"
    z = _z(client.post("/api/games/ui", json={"style": "scifi", "scale": 1}))
    sl = json.loads(z.read("nine_slice.json"))
    assert "button" in sl and "ui/bar_health.png" in z.namelist()
    big = gamemaker.nine(gamemaker.ui_parts(gamemaker.UiIn(scale=1))["panel"][0], [12, 12, 12, 12], 300, 50)
    assert big.size == (300, 50)
    tiles = [{"name": "floor", "color": "#c8c8c8"}, {"name": "wall", "color": "#202020", "solid": True}]
    grid = [[1, 1, 1, 1], [1, 0, 0, 1], [1, 1, 1, 1]]
    z = _z(client.post("/api/games/level", json={"name": "Room", "tiles": tiles, "grid": grid, "tile_size": 16}))
    tmj = json.loads(z.read("level.tmj"))
    assert tmj["layers"][0]["data"][:5] == [2, 2, 2, 2, 2]
    inner = zipfile.ZipFile(io.BytesIO(z.read("minecraft data pack.zip")))
    assert any(n.endswith(".mcfunction") for n in inner.namelist())
    assert "__LEVEL__" not in z.read("play.html").decode()


def test_loop_and_tiles():
    from PIL import Image

    from burrow import gamemaker
    sr, bpm = 8000, 120
    t = np.arange(sr * 10) / sr
    x = np.vstack([np.sin(2 * np.pi * 220 * t)] * 2).astype(np.float32)
    y = gamemaker.make_loop(x, sr, bpm)
    bar = 4 * 60 // bpm * sr
    assert y.shape[1] % bar == 0 and y.shape[1] >= bar
    a = Image.new("RGBA", (16, 16), (0, 200, 0, 255))
    b = Image.new("RGBA", (16, 16), (120, 80, 40, 255))
    tr = gamemaker.transitions(a, b, 16)
    assert len(tr) == 16
    full = np.asarray(tr[15][1])  # all corners top terrain
    none = np.asarray(tr[0][1])
    assert full[..., 1].mean() > 190 and none[..., 1].mean() < 90


def test_other_games_and_roblox(client, monkeypatch):
    iid = _pic("gm-ruby.png")
    z = _z(client.post("/api/games/othermod", json={"game": "stardew", "name": "Gems", "items": [
        {"name": "Ruby", "image_id": iid, "price": 250}, {"name": "Ruby Pie", "image_id": iid, "kind": "food", "power": 40}]}))
    content = json.loads(z.read("[CP] Gems/content.json"))
    ent = content["Changes"][1]["Entries"]
    assert "{{ModId}}_Ruby" in ent and ent["{{ModId}}_RubyPie"]["Type"] == "Cooking"
    assert content["Changes"][0]["Target"] == "Mods/{{ModId}}/Objects"
    z = _z(client.post("/api/games/othermod", json={"game": "terraria", "name": "Gems", "items": [
        {"name": "Ruby Blade", "image_id": iid, "kind": "weapon", "power": 20}]}))
    cs = z.read("Gems/Content/Items/RubyBlade.cs").decode()
    assert "Item.damage = 20" in cs and "Gems/Content/Items/RubyBlade.png" in z.namelist()
    z = _z(client.post("/api/games/skyrim", json={"name": "Red", "size": 256, "swaps": [{"path": "textures/clutter/test.dds", "image_id": iid}]}))
    assert z.read("textures/clutter/test.dds")[:4] == b"DDS "
    assert client.post("/api/games/skyrim", json={"swaps": [{"path": "../x.dds", "image_id": iid}]}).status_code == 400

    from burrow import everyday

    async def fake(system, user, images=None, max_tokens=2000, temp=0.5):
        return "```lua\nprint('hi')\n```"
    monkeypatch.setattr(everyday, "ask", fake)
    z = _z(client.post("/api/games/roblox", json={"idea": "a lava obby", "stages": 4}))
    place = z.read("game.rbxlx").decode()
    import xml.dom.minidom
    xml.dom.minidom.parseString(place)
    assert "Checkpoint1" in place and "Goal" in place and "print('hi')" in place


def test_cards_and_icons_from_batches(client):
    from burrow import gamemaker
    a, b = _pic("gm-card1.png", (40, 90, 200)), _pic("gm-card2.png", (40, 200, 90))
    cards = [{"name": "Knight", "cost": "3", "type": "Unit", "text": "Guards a friend.", "power": "2", "copies": 2},
             {"name": "Fireball", "cost": "2", "type": "Spell", "text": "Deal 3 damage."}]
    batch = {"id": "testcards01", "kind": "cards", "title": "Duel", "params": {"name": "Duel", "rules": "Win.", "cards": cards, "frame": "#223344"},
             "parts": [{"name": "Knight", "type": "image", "job": "x", "result": a}, {"name": "Fireball", "type": "image", "job": "y", "result": b}]}
    gamemaker._put(batch)
    z = _z(client.get("/api/games/batches/testcards01/zip"))
    assert z.read("print-cards.pdf")[:4] == b"%PDF" and "cards/knight.png" in z.namelist()
    batch = {"id": "testicons01", "kind": "icons", "title": "Gems", "params": {"style": "pixel"},
             "parts": [{"name": "Red gem", "type": "image", "job": "x", "result": a}]}
    gamemaker._put(batch)
    z = _z(client.get("/api/games/batches/testicons01/zip"))
    assert {"icons/32/red_gem.png", "icons/256/red_gem.png", "sheet.png"} <= set(z.namelist())
