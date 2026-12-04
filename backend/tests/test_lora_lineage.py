"""v0.51: LoRAs and image models are matched by family tree (Illustrious / Pony / regular SDXL / other families)."""
import uuid


def _m(kind, name, family="sdxl", **meta):
    return {"id": f"t-{uuid.uuid4().hex[:8]}", "kind": kind, "repo": "local", "name": name,
            "files": [f"{uuid.uuid4().hex[:8]}.safetensors"], "size_bytes": 1000,
            "meta": {"family": family, **meta}}


def _add(m):
    from burrow import db
    db.upsert_model(m)
    return db.get_model(m["id"])


def test_trees_from_names_and_base_models():
    from burrow import lineage
    assert lineage.tree(_m("checkpoint", "JANKU v7")) == "illustrious"
    assert lineage.tree(_m("checkpoint", "Some merge", base_model="NoobAI")) == "illustrious"
    assert lineage.tree(_m("checkpoint", "WAI-illustrious-SDXL")) == "illustrious"
    assert lineage.tree(_m("checkpoint", "Some model", base_model="Pony")) == "pony"
    assert lineage.tree(_m("checkpoint", "Juggernaut XL")) == "sdxl"
    assert lineage.tree(_m("checkpoint", "Mystery")) == ""
    assert lineage.tree(_m("diffusion_model", "Z-Image Turbo", family="zimage")) == "zimage"


def test_fit_levels():
    from burrow import lineage
    janku = _m("checkpoint", "JANKU v7")
    wai = _m("checkpoint", "WAI-illustrious-SDXL")
    pony = _m("checkpoint", "Pony Diffusion V6 XL")
    real = _m("checkpoint", "Big Lust v1.6")
    flux = _m("checkpoint", "Flux dev", family="flux")
    il_lora = _m("lora", "Cafe girl", base_model="Illustrious")
    assert lineage.fit(il_lora, janku) == "good"
    assert lineage.fit(il_lora, wai) == "good"
    assert lineage.fit(il_lora, pony) == "weak"
    assert lineage.fit(il_lora, real) == "weak"
    assert lineage.fit(il_lora, flux) == "no"
    assert lineage.fit(_m("lora", "Mystery"), janku) == "unknown"
    assert "weakly" in lineage.note(il_lora, pony) and "left out" in lineage.note(il_lora, flux)
    assert lineage.note(il_lora, janku) == ""


def test_trained_look_fits_its_own_model_best():
    from burrow import db, lineage, training
    janku = _add(_m("checkpoint", "JANKU v7"))
    wai = _add(_m("checkpoint", "WAI-illustrious-SDXL"))
    real = _add(_m("checkpoint", "Juggernaut XL"))
    lora = _add(_m("lora", "Rin (trained look)", source="trained", base_model=janku["name"],
                   base_model_id=janku["id"], trained_words=["rin_burrow"]))
    assert lineage.fit(lora, janku) == "exact"
    assert lineage.fit(lora, wai) == "good"
    assert lineage.fit(lora, real) == "weak"
    # an older trained look that only remembered the model's name
    old = _add(_m("lora", "Old look", source="trained", base_model=janku["name"]))
    assert lineage.fit(old, janku) == "exact"
    c = db.create_character({"name": "Rin", "look": "adult, young woman, red hair"})
    c = db.update_character(c["id"], {"trained": {"lora_id": lora["id"], "trigger": "rin_burrow", "strength": 0.8}})
    assert training.trained_lora(c, janku["id"])["fit"] == "exact"
    assert training.trained_lora(c, wai["id"]) is not None
    assert training.trained_lora(c, real["id"]) is None  # not put on a model where it barely works
    assert training.look_model(c)["id"] == janku["id"]


def test_chat_pictures_go_to_a_model_the_trained_look_fits():
    from burrow import db, pictures
    janku = _add(_m("checkpoint", "JANKU v7 route"))
    real = _add(_m("checkpoint", "Juggernaut XL route"))
    lora = _add(_m("lora", "Kai (trained look)", source="trained", base_model=janku["name"], base_model_id=janku["id"]))
    c = db.create_character({"name": "Kai", "look": "adult, young man, black hair"})
    db.update_character(c["id"], {"trained": {"lora_id": lora["id"], "trigger": "kai_burrow", "strength": 0.8}})
    # the chat was set to the realistic model, but Kai's trained look wouldn't show there
    conv = {"settings": {"picture_model": real["id"]}}
    assert pictures.pick_model(conv, [c["id"]], "a photo of Kai")["id"] == janku["id"]
    # without Kai in the picture the chat's own pick still wins
    assert pictures.pick_model(conv, [], "a photo of a lake")["id"] == real["id"]
    # the trained-on model was removed: another model from the same family is used
    db.delete_model(janku["id"])
    wai = _add(_m("checkpoint", "WAI-illustrious route"))
    assert pictures.pick_model({"settings": {}}, [c["id"]], "Kai at the beach")["id"] == wai["id"]


def test_wrong_family_lora_is_left_out_with_a_note():
    from fastapi.testclient import TestClient
    from conftest import write_safetensors
    from test_images import SDXL
    from burrow import config, images, main, pictures
    write_safetensors(config.IMAGE_DIR / "checkpoints" / "lineage-janku-test.safetensors", SDXL)
    with TestClient(main.app) as c:
        c.post("/api/image-models/scan")
        model = next(m for m in pictures.image_models() if "lineage-janku" in m["files"][0])
        flux_lora = _add(_m("lora", "Some Flux style", family="flux"))
        pony_lora = _add(_m("lora", "Some Pony style", base_model="Pony"))
        p = {"model_id": model["id"], "prompt": "1girl", "loras": [
            {"id": flux_lora["id"], "strength": 0.8, "enabled": True},
            {"id": pony_lora["id"], "strength": 0.8, "enabled": True}]}
        plan = images.manager.plan(p)
        assert [lo["id"] for lo in plan["loras"]] == [pony_lora["id"]]  # the Flux one is left out
        assert p["loras"][0]["enabled"] is False
        assert len(plan["lora_notes"]) == 2
        listed = {m["id"]: m for m in c.get("/api/image-models").json()}
        assert listed[pony_lora["id"]]["tree"] == "pony" and listed[pony_lora["id"]]["tree_label"] == "Pony"


def test_recommendations_say_which_models_fit_trained_looks():
    from burrow import recommend
    picks = [{"slot": "image", "soon": False, "name": "JANKU", "tree": "illustrious"},
             {"slot": "image", "soon": False, "name": "Big Lust", "tree": "sdxl"}]
    notes = recommend._trained_notes(picks, {"illustrious": ["Rin"]})
    assert picks[0]["trained_fit"] == 1 and picks[1]["trained_fit"] == 0
    assert "works with your trained looks" in notes[0] and "won't show" in notes[1]
    assert recommend._trained_notes(picks, {}) == []
    data = recommend.bundled()
    assert data["models"]["janku"]["tree"] == "illustrious" and not recommend.validate(data)
