"""v0.87.0 Pixel Designer: drawing steps (textures, block models, buildings), safe block names, previews, exports, the
memory check, and a whole design run with a stand-in chat model."""

import asyncio
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient


def test_texture_steps():
    from burrow import designer as dz
    g = dz.blank(16)
    dz.apply_texture_op(g, {"op": "rows", "x": 2, "y": 3, "rows": ["aab", ".a_"], "key": {"a": "#ff0000", "b": "00f"}})
    assert g[3][2] == (255, 0, 0, 255) and g[3][4] == (0, 0, 255, 255) and g[4][2] is None and g[4][4] is None
    dz.apply_texture_op(g, {"op": "rect", "x": 0, "y": 0, "w": 2, "h": 2, "c": "#00ff00"})
    assert g[1][1] == (0, 255, 0, 255)
    dz.apply_texture_op(g, {"op": "line", "x1": 0, "y1": 15, "x2": 15, "y2": 15, "c": "#ffffff"})
    assert all(g[15][x] == (255, 255, 255, 255) for x in range(16))
    dz.apply_texture_op(g, {"op": "fill", "x": 8, "y": 8, "c": "#101010"})  # the see-through area fills
    assert g[8][8] == (16, 16, 16, 255) and g[3][2] == (255, 0, 0, 255)
    dz.apply_texture_op(g, {"op": "recolor", "from": "#101010", "to": "none"})
    assert g[8][8] is None
    dz.apply_texture_op(g, {"op": "outline"})
    assert g[15][0][0] < 255  # the white line's edge got darker
    dz.apply_texture_op(g, {"op": "mirror"})
    assert g[1][14] == g[1][1]
    dz.apply_texture_op(g, {"op": "palette", "n": 3})
    assert len({c for row in g for c in row if c}) <= 3
    with pytest.raises(ValueError):
        dz.apply_texture_op(g, {"op": "explode"})
    with pytest.raises(ValueError):
        dz.apply_texture_op(g, {"op": "px", "x": 1, "y": 1, "c": "purple"})
    dz.apply_texture_op(g, {"op": "clear"})
    assert dz.texture_checks(g, "item") == ["The canvas is empty."]


def test_texture_text_and_checks_round_trip():
    from burrow import designer as dz
    g = dz.blank(16)
    dz.apply_texture_op(g, {"op": "rect", "x": 0, "y": 0, "w": 16, "h": 16, "c": "#808080"})
    dz.apply_texture_op(g, {"op": "rect", "x": 15, "y": 0, "w": 1, "h": 16, "c": "#000000"})
    t = json.loads(dz.texture_text(g))
    assert len(t["rows"]) == 16 and t["rows"][0].endswith("b") and t["key"]["a"] == "#808080"
    g2 = dz.blank(16)
    dz.apply_texture_op(g2, {"op": "rows", "rows": t["rows"], "key": t["key"]})
    assert g2 == g
    notes = dz.texture_checks(g, "block")
    assert any("seam" in n for n in notes)
    assert dz.grid_from_png(dz.grid_png(g), 16) == g


def test_block_names_are_made_safe():
    from burrow import designer as dz
    assert dz.clean_block("minecraft:oak_planks") == ("oak_planks", None)
    assert dz.clean_block("oak_stairs[facing=north,half=top,waterlogged=true]") == ("oak_stairs[facing=north,half=top]", None)
    assert dz.clean_block("stone_brick_slab[type=double]") == ("stone_brick_slab[type=double]", None)
    assert dz.clean_block("spruce_log[axis=x]") == ("spruce_log[axis=x]", None)
    assert dz.clean_block("glass[axis=x]") == ("glass", None)  # glass has no axis
    name, note = dz.clean_block("unobtainium_block")
    assert name == "stone" and "isn't a block" in note
    assert dz.clean_block("cobblestone_wall")[0] == "cobblestone_wall"
    assert dz.block_color("oak_stairs[facing=east]") == dz.block_color("oak_planks")


def test_building_steps_and_pack():
    from burrow import designer as dz, mc
    v: dict = {}
    notes: list[str] = []
    ops = [
        {"op": "box", "x1": 0, "y1": 0, "z1": 0, "x2": 6, "y2": 0, "z2": 4, "block": "cobblestone"},
        {"op": "walls", "x1": 0, "y1": 1, "z1": 0, "x2": 6, "y2": 3, "z2": 4, "block": "oak_planks"},
        {"op": "clear", "x1": 3, "y1": 1, "z1": 0, "x2": 3, "y2": 2, "z2": 0},
        {"op": "roof", "x1": -1, "z1": -1, "x2": 7, "z2": 5, "y": 4, "block": "dark_oak_planks"},
        {"op": "cylinder", "cx": 10, "cz": 2, "r": 2, "y1": 0, "y2": 6, "block": "stone_bricks"},
        {"op": "layers", "x": 20, "y": 0, "z": 0, "layers": [["ab", "b."]], "key": {"a": "glass", "b": "air"}},
        {"op": "place", "pts": [[1, 1, 1]], "block": "made_up_block"},
    ]
    for op in ops:
        dz.apply_build_op(v, op, notes)
    assert v[(0, 0, 0)] == "cobblestone" and v[(0, 2, 0)] == "oak_planks" and (3, 1, 0) not in v
    assert v[(-1, 4, -1)] == "dark_oak_planks" and v[(0, 5, 0)] == "dark_oak_planks"  # overhang, then a step in
    assert v[(20, 0, 0)] == "glass" and (21, 0, 0) not in v
    assert v[(1, 1, 1)] == "stone" and any("made_up_block" in n for n in notes)
    assert (10, 3, 2) not in v and v[(12, 3, 2)] == "stone_bricks"  # towers are hollow
    with pytest.raises(ValueError):
        dz.apply_build_op(v, {"op": "teleport"}, notes)
    text = dz.build_text(v)
    assert "Size:" in text and "cobblestone" in text
    files = mc.build_pack("cottage", v, mc.NEWEST)
    cmds = next(b for k, b in files.items() if k.endswith(".mcfunction")).decode()
    assert "minecraft:oak_planks" in cmds and "made_up" not in cmds
    im = dz.render_build(v, 256, turn=1)
    assert im.size == (256, 256) and len(set(im.getdata())) > 4


def test_block_model_and_its_files():
    from burrow import designer as dz
    els: list = []
    dz.apply_model_op(els, {"op": "cube", "name": "seat", "from": [2, 6, 2], "to": [14, 8, 14], "c": "#8a5a2b", "top": "#a0703a"})
    dz.apply_model_op(els, {"op": "cube", "name": "leg", "from": [2, 0, 2], "to": [4, 6, 4], "c": "#5a3a1e"})
    dz.apply_model_op(els, {"op": "move", "name": "leg", "by": [1, 0, 0]})
    assert els[1]["from"] == [3, 0, 2]
    with pytest.raises(ValueError):
        dz.apply_model_op(els, {"op": "cube", "from": [1, 1, 1], "to": [1, 5, 5]})  # no thickness
    with pytest.raises(ValueError):
        dz.apply_model_op(els, {"op": "remove", "name": "nope"})
    assert dz.model_checks(els) == []
    d = {"id": "0" * 16, "kind": "model", "elements": els}
    files = dz.model_files(d, "chair", "mymod")
    model = json.loads(files["assets/mymod/models/block/chair.json"])
    assert len(model["elements"]) == 2 and model["textures"]["palette"] == "mymod:block/chair"
    up = model["elements"][0]["faces"]["up"]["uv"]
    side = model["elements"][0]["faces"]["north"]["uv"]
    assert up != side  # the seat's top has its own colour
    assert "assets/mymod/blockstates/chair.json" in files and "assets/mymod/textures/block/chair.png" in files
    pack = dz.model_files(d, "chair", "mymod", replace="oak_planks")
    assert "pack.mcmeta" in pack and "assets/minecraft/models/block/oak_planks.json" in pack
    assert dz.render_model(els, 200).size == (200, 200)


def test_memory_check_without_a_graphics_card(monkeypatch):
    """No models at all: the designer says so in words, and never claims both models will run."""
    from burrow import designer as dz, startup
    monkeypatch.setattr(startup, "pick", lambda: (None, 0, None))
    out = dz.check("texture")
    assert out["verdict"] == "none" and out["chat"]["reason"]
    assert set(out) >= {"notes", "suggest", "gpu", "ram", "chat", "image"}


def test_memory_check_ram_short(monkeypatch):
    """Both models fit on the card, but there's not enough RAM to swap them: chat only, with the reason."""
    from burrow import designer as dz, warm
    monkeypatch.setattr(dz, "_chat_part", lambda b, r: {"ok": True, "name": "Chat", "need_mb": 18000, "ram_mb": 9000,
                                                        "sees": True})
    monkeypatch.setattr(dz, "_image_part", lambda b: {"ok": True, "name": "Pic", "id": "x", "need_mb": 7000,
                                                      "min_mb": 5000, "ram_mb": 6500, "tree": "illustrious",
                                                      "lora": None, "family": "sdxl"})
    monkeypatch.setattr(dz, "_engine_rss", lambda: 0)
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 16000, "available_mb": 9000})
    out = dz.check("texture")
    assert out["verdict"] == "chat" and not out["ram"]["ok"]
    assert any("RAM" in n for n in out["notes"])
    monkeypatch.setattr(warm, "ram", lambda: {"total_mb": 65536, "available_mb": 40000})
    out = dz.check("texture")
    assert out["verdict"] == "both" and out["ram"]["ok"]
    assert any(s["key"] == "pixel-ill" for s in out["suggest"])  # sized to the picture model's family


def test_pixel_addons_are_in_the_recommendations():
    from burrow import designer as dz, recommend
    data = recommend.current()
    assert not recommend.validate(data)
    for key in dz.PIXEL_LORAS.values():
        assert data["models"][key]["role"] == "lora"
    assert dz.IMAGE_SUGGESTION in data["models"]


@pytest.fixture()
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def test_a_design_run_with_look_and_fix(client, monkeypatch):
    """Chat only (no picture model here): two rounds, the second one sees the first result and says done."""
    from burrow import designer as dz, goals
    seen: list = []

    async def ask(system, user, images):
        seen.append((system, user, images))
        if len(seen) == 1:
            return {"say": "Drew a red gem", "ops": [{"op": "rows", "x": 6, "y": 6, "rows": ["aa", "aa"],
                                                      "key": {"a": "#cc2244"}}, {"op": "outline"}, {"op": "bogus"}]}
        return {"say": "Looks right", "ops": [], "done": True}

    async def ready():
        return None

    async def see():
        return True
    monkeypatch.setattr(dz, "_ask", ask)
    monkeypatch.setattr(dz, "_see", see)
    monkeypatch.setattr(goals, "_ensure_model", ready)
    monkeypatch.setattr(dz, "_chat_part", lambda b, r: {"ok": True, "name": "Chat", "need_mb": 5000, "ram_mb": 3000,
                                                        "sees": True})
    r = client.post("/api/designer", json={"kind": "texture", "what": "a red gem", "tex_kind": "item", "mode": "auto"})
    assert r.status_code == 200, r.text
    did = r.json()["id"]
    for _ in range(200):
        d = client.get(f"/api/designer/{did}").json()
        if d["state"] in ("done", "error") and not d["working"]:
            break
        asyncio.run(asyncio.sleep(0.05))
    assert d["state"] == "done", d
    assert d["grid"][6][6] is not None and d["say"] == "Looks right"
    assert len(seen) == 2 and seen[1][2] and seen[1][2][0].startswith("data:image/png;base64,")
    assert "Step 3 skipped" in seen[1][1]  # the bad step was reported back
    assert "16x16 Minecraft item texture" in seen[0][0]
    assert any("Memory check" in x["text"] for x in d["log"])
    # follow-up change, undo, previews and exports
    assert client.post(f"/api/designer/{did}/say", json={"text": "make it blue"}).status_code == 200
    for _ in range(200):
        d = client.get(f"/api/designer/{did}").json()
        if d["state"] in ("done", "error") and not d["working"]:
            break
        asyncio.run(asyncio.sleep(0.05))
    assert d["history"] == ["a red gem", "make it blue"]
    assert client.post(f"/api/designer/{did}/undo").status_code == 200
    png = client.get(f"/api/designer/{did}/preview.png").content
    assert png[:4] == b"\x89PNG"
    assert client.get(f"/api/designer/{did}/export").content[:4] == b"\x89PNG"
    art = client.post(f"/api/designer/{did}/to-gameart").json()
    assert client.get(f"/api/gameart/{art['id']}").json()["state"] == "done"
    assert any(x["id"] == did for x in client.get("/api/designer").json())
    assert client.get("/api/designer/../etc").status_code == 404
    assert client.post("/api/designer/get/qwen38-27b").status_code == 404  # only the designer's own suggestions
    assert client.delete(f"/api/designer/{did}").status_code == 200
    assert client.get(f"/api/designer/{did}").status_code == 404


def test_build_export_is_a_data_pack(client):
    from burrow import designer as dz
    d = dz.new_design(dz.NewIn(kind="build", what="a small hut"))
    v: dict = {}
    dz.apply_build_op(v, {"op": "box", "x1": 0, "y1": 3, "z1": 0, "x2": 2, "y2": 3, "z2": 2, "block": "oak_planks"}, [])
    dz.set_voxels(d, v)
    dz.save(d)
    assert "floats" in " ".join(dz.build_checks(v, []))
    r = client.get(f"/api/designer/{d['id']}/export")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    fn = next(n for n in z.namelist() if n.endswith(".mcfunction"))
    assert "~0 ~0 ~0" in z.read(fn).decode()  # moved down to the ground
    client.delete(f"/api/designer/{d['id']}")


@pytest.mark.parametrize("text,kind,tex", [
    ("I'm working on a Minecraft mod called the Echostar for version 26.1.2. It's a held item that when right-clicked "
     "by the player on a portal frame can light it. Can you make some examples of what that could look like?", "sheet", "item"),
    ("make a minecraft texture for a ruby ore block", "sheet", "block"),
    ("show me 3 designs for a minecraft wand", "sheet", "item"),
    ("build me a cozy cabin in minecraft", "build", ""),
    ("make a 3d chair block model for my minecraft mod", "model", ""),
])
def test_minecraft_look_requests(text, kind, tex):
    from burrow import designer as dz
    got = dz.design_request(text)
    assert got and got["kind"] == kind and got["tex_kind"] == tex
    if "Echostar" in text:
        assert got["name"] == "Echostar" and got["count"] == 4
    if "3 designs" in text:
        assert got["count"] == 3


@pytest.mark.parametrize("text", ["how do I register an item in my fabric mod", "draw a fox in the snow",
                                  "Make a Minecraft mod that adds copper tools with textures",
                                  "why does my minecraft texture show purple and black",
                                  "what is the best minecraft version for mods"])
def test_not_minecraft_look_requests(text):
    from burrow import designer as dz
    assert dz.design_request(text) is None


def _stub_models(monkeypatch, seen):
    from burrow import designer as dz, goals

    async def ask(system, user, images):
        seen.append((system, user, images))
        if "design ideas" in user:
            return {"name": "Echostar", "ideas": [{"title": "Crystal star", "look": "a pale crystal star"},
                                                  {"title": "Gold star", "look": "a gold star with a blue gem"}]}
        return {"say": "Drew it", "ops": [{"op": "rect", "x": 5, "y": 5, "w": 6, "h": 6, "c": "#aa66ff"}], "done": True}

    async def ready():
        return None

    async def see():
        return False  # a chat model that can't see pictures still designs, from a text view
    monkeypatch.setattr(dz, "_ask", ask)
    monkeypatch.setattr(dz, "_see", see)
    monkeypatch.setattr(goals, "_ensure_model", ready)
    monkeypatch.setattr(dz, "_chat_part", lambda b, r: {"ok": True, "name": "Small chat model", "need_mb": 3000,
                                                        "ram_mb": 2000, "sees": False})


def test_design_sheet_from_a_chat(client, monkeypatch):
    from burrow import db, designer as dz
    seen: list = []
    _stub_models(monkeypatch, seen)
    conv = client.post("/api/conversations", json={}).json()
    r = client.post(f"/api/conversations/{conv['id']}/chat", json={
        "content": "I'm working on a Minecraft mod called the Echostar. Can you make 2 examples of what it could look like?"})
    assert r.status_code == 200
    c = db.get_conversation(conv["id"])
    msg = db.list_messages(conv["id"])[-1]
    did = c["settings"]["designs"][msg["id"]]
    assert "design sheet" in msg["content"] and "Echostar" in msg["content"]
    for _ in range(300):
        d = client.get(f"/api/designer/{did}").json()
        if d["state"] in ("done", "error") and not d["working"]:
            break
        asyncio.run(asyncio.sleep(0.05))
    assert d["state"] == "done", d
    assert d["kind"] == "sheet" and len(d["children"]) == 2 and d["ideas"][1]["title"] == "Gold star"
    kid = client.get(f"/api/designer/{d['children'][1]}").json()
    assert kid["state"] == "done" and kid["parent"] == did and kid["grid"][6][6]
    assert "Gold star" in kid["what"]
    assert all(not s[2] for s in seen)  # no pictures sent to a model that can't see
    png = client.get(f"/api/designer/{did}/preview.png").content
    assert png[:4] == b"\x89PNG"
    listed = [x["id"] for x in client.get("/api/designer").json()]
    assert did in listed and d["children"][0] not in listed  # versions show inside their sheet
    assert client.delete(f"/api/designer/{did}").status_code == 200
    assert client.get(f"/api/designer/{d['children'][0]}").status_code == 404


# ---------------------------------------------------------------- v1.0.3 Ben: "it made an incredibly basic block"

@pytest.mark.parametrize("text", ["Make a minecraft grass block", "make me a minecraft oak log block",
                                  "can you make a minecraft diamond ore block"])
def test_make_a_block_is_one_whole_block(text):
    from burrow import designer as dz
    got = dz.design_request(text)
    assert got and got["kind"] == "texture" and got["tex_kind"] == "block"


def test_a_block_that_does_something_is_a_mod():
    from burrow import designer as dz
    assert dz.design_request("make a minecraft block that explodes when you step on it") is None
    assert dz.design_request("Check online for the latest Fabric 1.21 setup, then build the block.") is None


def test_known_blocks_start_as_real_blocks():
    from burrow import designer as dz, materials
    label, faces = materials.starter("a minecraft grass block", 16, seed=3)
    assert label == "grass block"
    side, top, bottom = faces["side"], faces["top"], faces["bottom"]
    green = lambda c: c[1] > c[0] + 20 and c[1] > c[2] + 20  # noqa: E731
    assert all(green(side[0][x]) for x in range(16))  # grass along the top edge of the side
    assert not any(green(side[15][x]) for x in range(16))  # dirt at the bottom
    assert len({side[y][x] for y in range(16) for x in range(16)}) >= 6  # many shades, not one flat colour
    assert all(green(c) for row in top for c in row) and not any(green(c) for row in bottom for c in row)
    for what in ("diamond ore", "oak log", "oak planks", "bricks", "cobblestone", "sand"):
        lab, f = materials.starter(what, 16, seed=1)
        assert all(c is not None for row in f["side"] for c in row), what
        assert dz.texture_checks(f["side"], "block") == [] or "colours" in " ".join(dz.texture_checks(f["side"], "block"))
    assert materials.starter("a glowing purple crystal block", 16) is None  # something new starts from scratch
    # a known block made as a design starts painted, with its own top and bottom, and skips the blurry draft
    d = dz.new_design(dz.NewIn(kind="texture", what="Make a minecraft grass block", tex_kind="block"))
    assert d["starter"] == "grass block" and set(d["faces"]) == {"top", "bottom"}
    # the material step works for the chat model too
    g = dz.blank(16)
    dz.apply_texture_op(g, {"op": "material", "name": "planks"}, 0)
    assert all(c is not None for row in g for c in row)
    with pytest.raises(ValueError):
        dz.apply_texture_op(g, {"op": "material", "name": "cheese"}, 0)
    dz.api_delete(d["id"])
