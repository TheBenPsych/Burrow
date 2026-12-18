"""v0.99.0 ComfyUI page-format workflows turned into the engine format (templates.py)."""
import pytest

INFO = {
    "UNETLoader": {"input": {"required": {"unet_name": [["a.safetensors", "b.safetensors"]], "weight_dtype": [["default"]]}},
                   "output": ["MODEL"]},
    "LoadImage": {"input": {"required": {"image": [["x.png"], {"image_upload": True}]}}, "output": ["IMAGE", "MASK"]},
    "PrimitiveFloat": {"input": {"required": {"value": ["FLOAT", {}]}}, "output": ["FLOAT"]},
    "PrimitiveBoolean": {"input": {"required": {"value": ["BOOLEAN", {}]}}, "output": ["BOOLEAN"]},
    "PrimitiveStringMultiline": {"input": {"required": {"value": ["STRING", {"multiline": True}]}}, "output": ["STRING"]},
    "ComfySwitchNode": {"input": {"required": {"switch": ["BOOLEAN", {}], "on_false": ["*", {"lazy": True}],
                                               "on_true": ["*", {"lazy": True}]}}, "output": ["*"]},
    "KSampler": {"input": {"required": {"model": ["MODEL"], "seed": ["INT", {"control_after_generate": True}],
                                        "steps": ["INT", {}], "cfg": ["FLOAT", {}], "sampler_name": [["euler"]],
                                        "scheduler": [["simple", "normal"]], "positive": ["CONDITIONING"],
                                        "negative": ["CONDITIONING"], "latent_image": ["LATENT"],
                                        "denoise": ["FLOAT", {}]}},
                 "input_order": {"required": ["model", "seed", "steps", "cfg", "sampler_name", "scheduler",
                                              "positive", "negative", "latent_image", "denoise"]},
                 "output": ["LATENT"]},
    "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {"multiline": True}], "clip": ["CLIP"]}},
                       "output": ["CONDITIONING"]},
    "CLIPLoader": {"input": {"required": {"clip_name": [["t.safetensors"]], "type": [["pan2"]]},
                             "optional": {"device": [["default"]]}}, "output": ["CLIP"]},
    "RegexReplace": {"input": {"required": {"string": ["STRING", {}], "regex_pattern": ["STRING", {}],
                                            "replace": ["STRING", {}]}}, "output": ["STRING"]},
    "SaveVideo": {"input": {"required": {"video": ["VIDEO"], "filename_prefix": ["STRING", {}]}}, "output": [],
                  "output_node": True},
    "PreviewAny": {"input": {"required": {"source": ["*"]}}, "output": [], "output_node": True},
    "MakeVideo": {"input": {"required": {"samples": ["LATENT"]}}, "output": ["VIDEO"]},
}

UI = {
    "nodes": [
        {"id": 1, "type": "UNETLoader", "widgets_values": ["a.safetensors", "default"], "outputs": [{"type": "MODEL"}]},
        {"id": 2, "type": "UNETLoader", "widgets_values": ["b.safetensors", "default"], "outputs": [{"type": "MODEL"}]},
        {"id": 3, "type": "PrimitiveBoolean", "widgets_values": [True], "outputs": [{"type": "BOOLEAN"}]},
        {"id": 4, "type": "ComfySwitchNode", "widgets_values": [False],
         "inputs": [{"name": "switch", "link": 3, "widget": {"name": "switch"}}, {"name": "on_false", "link": 2},
                    {"name": "on_true", "link": 1}], "outputs": [{"type": "*"}]},
        {"id": 5, "type": "MarkdownNote", "widgets_values": ["read me"]},
        {"id": 6, "type": "CLIPLoader", "widgets_values": ["t.safetensors", "pan2", "default"], "outputs": [{"type": "CLIP"}]},
        {"id": 7, "type": "PrimitiveStringMultiline", "title": "Prompt", "widgets_values": ["a walk"], "outputs": [{"type": "STRING"}]},
        {"id": 8, "type": "sub-1", "inputs": [{"name": "string", "link": 7}], "outputs": [{"type": "STRING"}]},
        {"id": 9, "type": "CLIPTextEncode", "title": "Encode positive", "widgets_values": [""],
         "inputs": [{"name": "text", "link": 8, "widget": {"name": "text"}}, {"name": "clip", "link": 6}],
         "outputs": [{"type": "CONDITIONING"}]},
        {"id": 10, "type": "KSampler", "widgets_values": [43, "fixed", 8, 1, "euler", "simple", 1],
         "inputs": [{"name": "model", "link": 4}, {"name": "positive", "link": 9}, {"name": "negative", "link": 9}],
         "outputs": [{"type": "LATENT"}]},
        {"id": 11, "type": "MakeVideo", "inputs": [{"name": "samples", "link": 10}], "outputs": [{"type": "VIDEO"}]},
        {"id": 12, "type": "SaveVideo", "widgets_values": ["video/x"], "inputs": [{"name": "video", "link": 11}]},
        {"id": 13, "type": "PreviewAny", "inputs": [{"name": "source", "link": 12}]},
        {"id": 14, "type": "UNETLoader", "mode": 4, "widgets_values": ["a.safetensors", "default"]},
    ],
    "links": [[1, 1, 0, 4, 2, "MODEL"], [2, 2, 0, 4, 1, "MODEL"], [3, 3, 0, 4, 0, "BOOLEAN"], [4, 4, 0, 10, 0, "MODEL"],
              [6, 6, 0, 9, 1, "CLIP"], [7, 7, 0, 8, 0, "STRING"], [8, 8, 0, 9, 0, "STRING"],
              [9, 9, 0, 10, 1, "CONDITIONING"], [10, 10, 0, 11, 0, "LATENT"], [11, 11, 0, 12, 0, "VIDEO"],
              [12, 8, 0, 13, 0, "STRING"]],
    "definitions": {"subgraphs": [{
        "id": "sub-1", "name": "Tidy", "inputs": [{"name": "string", "linkIds": [56]}],
        "outputs": [{"name": "STRING", "linkIds": [57]}],
        "nodes": [{"id": 37, "type": "RegexReplace", "widgets_values": ["", "x", "y"],
                   "inputs": [{"name": "string", "link": 56, "widget": {"name": "string"}}], "outputs": [{"type": "STRING"}]}],
        "links": [{"id": 56, "origin_id": -10, "origin_slot": 0, "target_id": 37, "target_slot": 0, "type": "STRING"},
                  {"id": 57, "origin_id": 37, "origin_slot": 0, "target_id": -20, "target_slot": 0, "type": "STRING"}]}]},
}


def test_page_format_to_engine_format():
    from burrow import templates
    api = templates.to_api(UI, INFO, keep=["SaveVideo"])
    by = {n["class_type"]: (nid, n["inputs"]) for nid, n in api.items()}
    assert "MarkdownNote" not in by and "PreviewAny" not in by and "ComfySwitchNode" not in by
    assert by["KSampler"][1]["model"] == ["1", 0]  # the switch said yes: the "true" model, "b" never loads
    assert list(api).count("2") == 0
    ks = by["KSampler"][1]
    assert (ks["seed"], ks["steps"], ks["cfg"], ks["sampler_name"], ks["scheduler"], ks["denoise"]) == (43, 8, 1, "euler", "simple", 1)
    enc = by["CLIPTextEncode"][1]
    assert enc["text"] == ["8:37", 0]  # through the sub-graph's inner node
    assert api["8:37"]["inputs"]["string"] == ["7", 0] and api["8:37"]["inputs"]["regex_pattern"] == "x"
    assert by["CLIPLoader"][1] == {"clip_name": "t.safetensors", "type": "pan2", "device": "default"}
    # change inputs by title, then cut the caption steps away by giving the text directly
    assert templates.set_input(api, "a long caption", "text", title="encode positive") == 1
    api = templates.prune(api, templates.find(api, "SaveVideo"))
    assert "8:37" not in api and "7" not in api
    assert templates.page_text(UI, "^prompt$") == "a walk"
    assert all(set(n) == {"class_type", "inputs"} for n in templates.strip_meta(api).values())


def test_missing_template_says_update():
    import asyncio
    from burrow import templates
    with pytest.raises(templates.TemplateError, match="Update"):
        asyncio.run(templates.load("no_such_template.json"))
