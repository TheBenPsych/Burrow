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


def _pic(name="mc-test.png"):
    from PIL import Image, ImageDraw

    from burrow import config, db
    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((8, 8, 56, 56), fill=(200, 30, 30, 255))
    d.rectangle((24, 24, 40, 40), fill=(240, 240, 240, 255))
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    im.save(config.GALLERY_DIR / name)
    return db.add_image(name, 64, 64, "test", {})["id"]


def _z(r):
    assert r.status_code == 200, r.text
    return zipfile.ZipFile(io.BytesIO(r.content))


def test_mcmeta_and_blocks():
    from burrow import mc
    m = json.loads(mc.mcmeta("1.21.1", "x", True))["pack"]
    assert m["pack_format"] == 48 and m["supported_formats"]["max_inclusive"] == 999
    assert json.loads(mc.mcmeta("1.21.11", "x", True))["pack"]["min_format"] == [94, 1]
    assert mc.nearest_blocks(np.array([[200, 30, 30], [250, 250, 250]], np.uint8))[0].startswith("red")
    cmds = mc._fill_cmds({(0, 0, 0): "stone", (1, 0, 0): "stone", (2, 0, 0): "stone", (4, 0, 0): "dirt"})
    assert cmds == ["fill ~0 ~0 ~0 ~2 ~0 ~0 minecraft:stone", "setblock ~4 ~0 ~0 minecraft:dirt"]
    v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], np.float32)
    t = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    blocks = mc.voxelize(v, t, None, 8)
    assert len(blocks) > 10 and max(k[1] for k in blocks) == 7


def test_builds_and_packs(client):
    iid = _pic()
    z = _z(client.post("/api/mc/build/pixel", json={"image_id": iid, "width": 16, "version": "1.20.1"}))
    fn = z.read("data/burrow/functions/pixel_art.mcfunction").decode()
    assert "minecraft:red" in fn and "fill" in fn
    z = _z(client.post("/api/mc/world", json={"name": "Glow Lands", "version": "1.21.1", "biomes": [
        {"name": "Pink Woods", "grass": "#ff88cc", "features": ["ores", "cherry trees"], "mobs": ["fox", "zombie"]}]}))
    b = json.loads(z.read("data/glow_lands/worldgen/biome/pink_woods.json"))
    assert b["effects"]["grass_color"] == 0xFF88CC and b["carvers"]["air"] and "minecraft:trees_cherry" in b["features"][9]
    assert "data/glow_lands/dimension/glow_lands.json" in z.namelist()
    assert client.post("/api/mc/world", json={"name": "x", "version": "1.21.11", "biomes": [{"name": "a"}]}).status_code == 400
    z = _z(client.post("/api/mc/quests", json={"name": "Starter", "version": "1.21.1", "quests": [
        {"title": "Wood", "task": "get", "target": "oak_log", "count": 8, "reward_item": "bread", "reward_count": 4},
        {"title": "Hunt", "task": "kill", "target": "zombie"}, {"title": "Sand", "task": "visit", "target": "desert"}]}))
    a = json.loads(z.read("data/starter/advancement/q01_wood.json"))
    assert a["criteria"]["done"]["conditions"]["items"][0]["items"] == "minecraft:oak_log"
    assert json.loads(z.read("data/starter/advancement/q02_hunt.json"))["parent"] == "starter:q01_wood"
    assert "written_book" in z.read("data/starter/function/book.mcfunction").decode()
    z = _z(client.post("/api/mc/mob/java", json={"name": "Big Bob", "base": "zombie", "health": 60, "size": 2}))
    s = z.read("data/burrow/function/summon_big_bob.mcfunction").decode()
    assert "minecraft:scale" in s and "minecraft:max_health" in s and "generic." not in s


def test_bedrock_addon(client):
    iid = _pic("mc-bedrock.png")
    r = client.post("/api/mc/bedrock", json={"name": "Ruby Stuff", "things": [
        {"name": "Ruby", "kind": "item", "image_id": iid}, {"name": "Ruby Block", "kind": "block", "image_id": iid, "light": 5}],
        "mobs": [{"name": "Glimmer", "image_id": iid, "shape": "four_legs", "hostile": True}]})
    z = _z(r)
    names = z.namelist()
    assert {"behavior_pack/manifest.json", "resource_pack/manifest.json", "behavior_pack/entities/glimmer.json",
            "resource_pack/models/entity/glimmer.geo.json", "resource_pack/textures/items/ruby_stuff_ruby.png"} <= set(names)
    bp = json.loads(z.read("behavior_pack/manifest.json"))
    rp = json.loads(z.read("resource_pack/manifest.json"))
    assert bp["dependencies"][0]["uuid"] == rp["header"]["uuid"]
    geo = json.loads(z.read("resource_pack/models/entity/glimmer.geo.json"))
    assert len(geo["minecraft:geometry"][0]["bones"]) == 6
    assert "entity.ruby_stuff:glimmer.name=Glimmer" in z.read("resource_pack/texts/en_US.lang").decode()


def test_translate_keeps_codes(client, monkeypatch):
    from burrow import everyday

    async def fake(system, user, images=None, max_tokens=2000, temp=0.5):
        lines = [ln.split(". ", 1) for ln in user.splitlines()]
        return "\n".join(f"{n}. {'DE ' + t if '%s' not in t else 'kaputt'}" for n, t in lines)
    monkeypatch.setattr(everyday, "ask", fake)
    src = {"item.x.ruby": "Ruby", "msg.x.hi": "Hello %s"}
    z = _z(client.post("/api/mc/translate", json={"lang_json": json.dumps(src), "languages": ["de_de"], "bedrock": True}))
    de = json.loads(z.read("de_de.json"))
    assert de["item.x.ruby"] == "DE Ruby" and de["msg.x.hi"] == "Hello %s"  # broken line kept in English
    assert "bedrock/de_DE.lang" in z.namelist()


def test_server_props(tmp_path):
    from burrow import mcserver
    (tmp_path / "server.properties").write_text("#x\nmotd=old\npvp=true\n")
    mcserver.write_props(tmp_path, {"motd": "new", "max-players": "4"})
    p = mcserver.read_props((tmp_path / "server.properties").read_text())
    assert p == {"motd": "new", "pvp": "true", "max-players": "4"}
    from burrow import warm
    import pytest as _p
    mp = _p.MonkeyPatch()
    mp.setattr(warm, "ram", lambda: {"total_mb": 32768, "available_mb": 9000})
    try:
        assert mcserver.ram_plan(4096) == (4096, "")
        ram, note = mcserver.ram_plan(8192)
        assert ram == 5632 and note
        mp.setattr(warm, "ram", lambda: {"total_mb": 32768, "available_mb": 3500})
        with _p.raises(Exception):
            mcserver.ram_plan(2048)
    finally:
        mp.undo()
