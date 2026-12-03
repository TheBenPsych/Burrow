"""v0.35.0 picture suite: the words pick the anime or the real-looking model."""
from fastapi.testclient import TestClient

from conftest import write_safetensors
from test_images import SDXL




def test_kind_and_auto_pick():
    from burrow import pictures
    anime = {"id": "a", "name": "JANKU v7", "files": ["janku.safetensors"], "meta": {"family": "sdxl"}}
    real = {"id": "r", "name": "Z-Image Turbo", "files": ["z.safetensors"], "meta": {"family": "zimage"}}
    other = {"id": "o", "name": "Some model", "files": ["x.safetensors"], "meta": {"family": "sdxl"}}
    assert [pictures.model_kind(m) for m in (anime, real, other)] == ["anime", "real", ""]
    ok = {m["id"]: m for m in (anime, real, other)}
    assert pictures.auto_pick("a manga panel of two friends", ok)["id"] == "a"
    assert pictures.auto_pick("a photo of a misty lake at dawn", ok)["id"] == "r"
    assert pictures.auto_pick("she smiles at him", ok) is None  # the words don't say
    assert pictures.auto_pick("anime photo", ok) is None  # both: don't guess
    assert pictures.auto_pick("a manga panel", {"a": anime, "o": other}) is None  # needs both kinds


def test_chat_pick_and_switch():
    from burrow import config, db, main, pictures
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "suite-janku-test.safetensors", SDXL)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        ms = pictures.image_models()
        anime = next(m for m in ms if "suite-janku" in m["files"][0])
        real = {"id": "fake-real", "name": "Realistic Vision", "files": ["rv.safetensors"], "meta": {"family": "sdxl"}}
        orig = pictures.image_models
        pictures.image_models = lambda: [*orig(), real]  # type: ignore[assignment]
        try:
            conv = {"settings": {}}
            # other tests may have installed more models: check the kind that was picked
            assert pictures.model_kind(pictures.pick_model(conv, [], "a photo of the beach at sunset")) == "real"
            assert pictures.model_kind(pictures.pick_model(conv, [], "anime girl on the beach")) == "anime"
            assert pictures.pick_model({"settings": {"picture_model": anime["id"]}}, [], "a photo")["id"] == anime["id"]
            db.set_setting("auto_picture_model", False)
            assert pictures.auto_pick("a photo of the beach", {m["id"]: m for m in pictures.image_models()}) is None
        finally:
            db.set_setting("auto_picture_model", True)
            pictures.image_models = orig  # type: ignore[assignment]
