"""v0.43.0: Minecraft textures, game sprite sheets and the crash log fixer."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from test_images import SDXL
from test_video import put

FABRIC_CRASH = """---- Minecraft Crash Report ----
// Who set us up the TNT?

Time: 2026-12-04 10:00:00
Description: Initializing game

java.lang.RuntimeException: Could not execute entrypoint stage 'main' due to errors, provided by 'glowcap'!
\tat net.fabricmc.loader.impl.FabricLoaderImpl.lambda$invokeEntrypoints$2(FabricLoaderImpl.java:388)
\tat com.ben.glowcap.GlowcapMod.onInitialize(GlowcapMod.java:21)
\tat com.ben.glowcap.registry.ModBlocks.register(ModBlocks.java:40)
Caused by: java.lang.NullPointerException: Registry key is null
\tat com.ben.glowcap.registry.ModBlocks.register(ModBlocks.java:40)
\tat net.minecraft.core.Registry.register(Registry.java:12)
"""

MISSING_DEP = """[main/ERROR]: Incompatible mods found!
net.fabricmc.loader.impl.FormattedException: Some of your mods are incompatible with the game or each other!
A potential solution has been determined:
\t - Install fabric-api, any version.
Unmet dependency listing:
\t - Mod 'Glowcap' (glowcap) 1.0.0 requires any version of fabric-api, which is missing!
\tat net.fabricmc.loader.impl.FabricLoaderImpl.load(FabricLoaderImpl.java:190)
\tat net.fabricmc.loader.impl.launch.knot.Knot.init(Knot.java:146)
"""

JAVA = """Exception in thread "main" java.lang.UnsupportedClassVersionError: com/ben/Main has been compiled by a more
recent version of the Java Runtime (class file version 65.0), this version of the Java Runtime only recognizes class file versions up to 61.0
\tat java.base/java.lang.ClassLoader.defineClass1(Native Method)
\tat java.base/java.lang.ClassLoader.defineClass(ClassLoader.java:1012)
"""


def test_crash_logs_are_read():
    from burrow import crashlog
    assert crashlog.looks_like(FABRIC_CRASH) and crashlog.looks_like(MISSING_DEP) and crashlog.looks_like(JAVA)
    assert not crashlog.looks_like("How do I make a Minecraft mod with a glowing mushroom?")
    assert not crashlog.looks_like("Write a story where the server crashed and everyone panicked.")
    r = crashlog.read(FABRIC_CRASH)
    assert r["kind"] == "crash report" and r["title"] == "Initializing game"
    assert "NullPointerException" in r["caused_by"] and r["mods"][0] == "com.ben.glowcap"
    r = crashlog.read(MISSING_DEP)
    assert any("Install fabric-api" in f for f in r["fixes"]) and "glowcap" in r["mods"]
    r = crashlog.read(JAVA)
    assert any("Java 21" in f and "Java 17" in f for f in r["fixes"])
    note = crashlog.note(MISSING_DEP)
    assert note.startswith("CRASH LOG CHECK") and "numbered steps" in note
    big = FABRIC_CRASH + ("[Render thread/INFO]: fine\n" * 3000) + "[main/ERROR]: Mixin apply failed x.mixins.json from mod oops\n"
    t = crashlog.trim(big, 6000)
    assert len(t) < 8000 and "Initializing game" in t and "Mixin apply failed" in t


def test_pixel_art_helpers(tmp_path):
    from PIL import Image, ImageDraw

    from burrow import gameart
    im = Image.new("RGB", (512, 512), (250, 250, 250))
    ImageDraw.Draw(im).ellipse((150, 120, 360, 400), fill=(200, 30, 40))
    src = tmp_path / "item.png"
    im.save(src)
    import io
    item = Image.open(io.BytesIO(gameart.make_texture(src, "item", 16, 8)))
    assert item.size == (16, 16) and item.mode == "RGBA"
    assert item.getpixel((0, 0))[3] == 0 and item.getpixel((8, 8))[3] == 255  # see-through around, solid middle
    assert len({px[:3] for px in item.getdata() if px[3]}) <= 8
    block = Image.open(io.BytesIO(gameart.make_texture(src, "block", 32, 16)))
    assert block.size == (32, 32) and all(px[3] == 255 for px in block.getdata())
    frames = []
    for h in (300, 260):
        f = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
        ImageDraw.Draw(f).rectangle((150, 380 - h, 250, 380), fill=(20, 90, 200, 255))
        frames.append(f)
    sheet, cells, info = gameart.pack_sheet(frames, 64, pixel=True)
    assert sheet.size == (128, 64) and info["columns"] == 2 and len(info["frames"]) == 2
    bottoms = [c.getchannel("A").getbbox()[3] for c in cells]
    assert bottoms[0] == bottoms[1]  # feet on one line


def test_mod_id(tmp_path):
    from burrow import gameart
    res = tmp_path / "src" / "main" / "resources"
    res.mkdir(parents=True)
    (res / "fabric.mod.json").write_text(json.dumps({"id": "glowcap"}))
    assert gameart.mod_id(tmp_path) == "glowcap"
    (res / "fabric.mod.json").unlink()
    (res / "META-INF").mkdir()
    (res / "META-INF" / "neoforge.mods.toml").write_text('[[mods]]\nmodId="${mod_id}"\n')
    (tmp_path / "gradle.properties").write_text("mod_id=rubies\n")
    assert gameart.mod_id(tmp_path) == "rubies"
    assert gameart.mod_id(tmp_path / "nothing") == ""


@pytest.fixture(scope="module")
def client():
    from burrow import main
    put("checkpoints", "gameart.safetensors", SDXL)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        yield c
        from burrow import busy  # leave nothing running for the next test files (slow Windows runners)
        deadline = time.time() + 60
        while busy.gpu_jobs() and time.time() < deadline:
            time.sleep(0.2)
        c.post("/api/images/stop-engine")


def _wait(client, aid):
    deadline = time.time() + 60
    art = {}
    while time.time() < deadline:
        art = client.get(f"/api/gameart/{aid}").json()
        if art["state"] in ("done", "error"):
            return art
        time.sleep(0.2)
    return art


def test_texture_into_a_mod_project(client):
    from burrow import coder
    art = client.post("/api/gameart/texture", json={"what": "ruby ore", "kind": "block", "size": 16, "tries": 2}).json()
    assert art["state"] == "drawing" and art["title"] == "ruby ore"
    art = _wait(client, art["id"])
    assert art["state"] == "done", art
    assert art["files"] == ["try1.png", "try2.png"]
    r = client.get(f"/api/gameart/{art['id']}/file/try1.png")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert client.get(f"/api/gameart/{art['id']}/file/..%2Fx.png").status_code == 404
    proj = coder.new_project("Rubies")
    root = coder.project_root(proj["id"])
    (root / "src" / "main" / "resources").mkdir(parents=True, exist_ok=True)
    (root / "src" / "main" / "resources" / "fabric.mod.json").write_text(json.dumps({"id": "rubies"}))
    out = client.post(f"/api/gameart/{art['id']}/to-project",
                      json={"project_id": proj["id"], "pick": "try2.png", "name": "Ruby Ore"}).json()
    assert out["path"] == "src/main/resources/assets/rubies/textures/block/ruby_ore.png"
    assert (root / out["path"]).read_bytes()[:4] == b"\x89PNG"
    assert client.delete(f"/api/gameart/{art['id']}").json()["ok"]
    assert client.get(f"/api/gameart/{art['id']}").status_code == 404


def test_sprite_sheet(client):
    from burrow import images
    art = client.post("/api/gameart/sprites", json={"look": "a knight in blue armour", "poses": ["idle", "jumping", "attacking"],
                                                    "cell": 32}).json()
    assert len(art["jobs"]) == 3
    seeds = {images.manager.jobs[j]["params"]["seed"] for j in art["jobs"]}
    assert len(seeds) == 1  # every frame the same seed
    art = _wait(client, art["id"])
    assert art["state"] == "done", art
    assert {"sheet.png", "sheet.json", "frame1.png", "frame3.png"} <= set(art["files"])
    meta = client.get(f"/api/gameart/{art['id']}/file/sheet.json").json()
    assert meta["columns"] == 3 and [f["name"] for f in meta["frames"]] == ["idle", "jumping", "attacking"]
    assert client.post("/api/gameart/sprites", json={"poses": ["idle"]}).status_code == 400


def test_crash_log_in_chat_and_api(client):
    r = client.post("/api/crashlog/read", json={"text": MISSING_DEP}).json()
    assert r["looks_like"] and r["mods"] and r["fixes"]
