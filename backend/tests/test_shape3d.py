"""v0.99.0 picture to 3D: TRELLIS.2 from the engine's template, model choice, 3MF files."""
import io
import zipfile

INFO = {
    "UNETLoader": {"input": {"required": {"unet_name": [["t.safetensors"]], "weight_dtype": [["default"]]}}, "output": ["MODEL"]},
    "PrimitiveBoolean": {"input": {"required": {"value": ["BOOLEAN", {}]}}, "output": ["BOOLEAN"]},
    "ComfySwitchNode": {"input": {"required": {"switch": ["BOOLEAN", {}], "on_false": ["*", {}], "on_true": ["*", {}]}}, "output": ["*"]},
    "LoadImage": {"input": {"required": {"image": [["x.png"], {}]}}, "output": ["IMAGE", "MASK"]},
    "LoadBackgroundRemovalModel": {"input": {"required": {"bg_removal_name": [["birefnet.safetensors"]]}}, "output": ["BG"]},
    "RemoveBackground": {"input": {"required": {"bg_removal_model": ["BG"], "image": ["IMAGE"]}}, "output": ["MASK"]},
    "VAELoader": {"input": {"required": {"vae_name": [["a"]]}}, "output": ["VAE"]},
    "CLIPVisionLoader": {"input": {"required": {"clip_name": [["d"]]}}, "output": ["CLIP_VISION"]},
    "Trellis2Conditioning": {"input": {"required": {"clip_vision_model": ["CLIP_VISION"], "image": ["IMAGE"], "mask": ["MASK"]}},
                             "output": ["CONDITIONING", "CONDITIONING"]},
    "Pixal3DConditioning": {"input": {"required": {"image": ["IMAGE"], "fov": ["FLOAT", {}]}}, "output": ["CONDITIONING", "CONDITIONING"]},
    "KSampler": {"input": {"required": {"model": ["MODEL"], "seed": ["INT", {"control_after_generate": True}],
                                        "positive": ["CONDITIONING"]}}, "input_order": {"required": ["model", "seed", "positive"]},
                 "output": ["LATENT"]},
    "VaeDecodeShapeTrellis": {"input": {"required": {"samples": ["LATENT"], "vae": ["VAE"]}}, "output": ["MESH"]},
    "MeshToFile3D": {"input": {"required": {"mesh": ["MESH"]}}, "output": ["FILE3D"]},
    "Save3DAdvanced": {"input": {"required": {"model_3d": ["FILE3D"], "filename_prefix": ["STRING", {}]}}, "output_node": True},
    "Preview3DAdvanced": {"input": {"required": {"model_3d": ["FILE3D"]}}, "output_node": True},
}
UI = {"nodes": [
    {"id": 316, "type": "PrimitiveBoolean", "title": "Boolean (Switch to Trellis2)", "widgets_values": [False]},
    {"id": 40, "type": "UNETLoader", "widgets_values": ["trellis_2_int8_convrot.safetensors", "default"]},
    {"id": 319, "type": "UNETLoader", "widgets_values": ["pixal3d_int8_convrot.safetensors", "default"]},
    {"id": 318, "type": "ComfySwitchNode", "widgets_values": [False], "inputs": [
        {"name": "switch", "link": 1, "widget": {"name": "switch"}}, {"name": "on_false", "link": 2}, {"name": "on_true", "link": 3}]},
    {"id": 122, "type": "LoadImage", "widgets_values": ["axe.png", "image"]},
    {"id": 193, "type": "LoadBackgroundRemovalModel", "widgets_values": ["birefnet.safetensors"]},
    {"id": 192, "type": "RemoveBackground", "inputs": [{"name": "bg_removal_model", "link": 4}, {"name": "image", "link": 5}]},
    {"id": 15, "type": "CLIPVisionLoader", "widgets_values": ["dino_v3_L_naf_fp32.safetensors"]},
    {"id": 299, "type": "Trellis2Conditioning", "inputs": [{"name": "clip_vision_model", "link": 6}, {"name": "image", "link": 7},
                                                          {"name": "mask", "link": 8}]},
    {"id": 298, "type": "Pixal3DConditioning", "widgets_values": [49.13], "inputs": [{"name": "image", "link": 9}]},
    {"id": 314, "type": "ComfySwitchNode", "widgets_values": [False], "inputs": [
        {"name": "switch", "link": 10, "widget": {"name": "switch"}}, {"name": "on_false", "link": 11}, {"name": "on_true", "link": 12}]},
    {"id": 3, "type": "KSampler", "widgets_values": [56, "fixed"], "inputs": [{"name": "model", "link": 13}, {"name": "positive", "link": 14}]},
    {"id": 117, "type": "VAELoader", "widgets_values": ["trellis_2_shape_vae_bf16.safetensors"]},
    {"id": 118, "type": "VAELoader", "widgets_values": ["trellis_2_texture_vae_bf16.safetensors"]},
    {"id": 92, "type": "VaeDecodeShapeTrellis", "inputs": [{"name": "samples", "link": 15}, {"name": "vae", "link": 16}]},
    {"id": 285, "type": "MeshToFile3D", "inputs": [{"name": "mesh", "link": 17}]},
    {"id": 322, "type": "Save3DAdvanced", "widgets_values": ["3d/ComfyUI"], "inputs": [{"name": "model_3d", "link": 18}]},
    {"id": 323, "type": "Preview3DAdvanced", "inputs": [{"name": "model_3d", "link": 19}]},
], "links": [[1, 316, 0, 318, 0, "BOOLEAN"], [2, 319, 0, 318, 1, "MODEL"], [3, 40, 0, 318, 2, "MODEL"],
             [4, 193, 0, 192, 0, "BG"], [5, 122, 0, 192, 1, "IMAGE"], [6, 15, 0, 299, 0, "CLIP_VISION"],
             [7, 122, 0, 299, 1, "IMAGE"], [8, 192, 0, 299, 2, "MASK"], [9, 122, 0, 298, 0, "IMAGE"],
             [10, 316, 0, 314, 0, "BOOLEAN"], [11, 298, 0, 314, 1, "CONDITIONING"], [12, 299, 0, 314, 2, "CONDITIONING"],
             [13, 318, 0, 3, 0, "MODEL"], [14, 314, 0, 3, 1, "CONDITIONING"], [15, 3, 0, 92, 0, "LATENT"],
             [16, 117, 0, 92, 1, "VAE"], [17, 92, 0, 285, 0, "MESH"], [18, 285, 0, 322, 0, "FILE3D"], [19, 285, 0, 323, 0, "FILE3D"]]}
FILES = {"model": "trellis_2_int8_convrot.safetensors", "shape_vae": "trellis_2_shape_vae_bf16.safetensors",
         "texture_vae": "trellis_2_texture_vae_bf16.safetensors", "dino": "dino_v3_L_naf_fp32.safetensors",
         "cut": "birefnet_v2_dis5k_bf16.safetensors"}


def test_trellis_from_the_template():
    from burrow import shape3d
    api = shape3d.build_trellis(UI, INFO, {"files": FILES, "image": "fig-1.png", "seed": 5, "prefix": "burrow-3d/j"})
    classes = [n["class_type"] for n in api.values()]
    assert "Pixal3DConditioning" not in classes and "Preview3DAdvanced" not in classes and "ComfySwitchNode" not in classes
    assert [n["inputs"]["unet_name"] for n in api.values() if n["class_type"] == "UNETLoader"] == [FILES["model"]]
    assert next(n for n in api.values() if n["class_type"] == "LoadBackgroundRemovalModel")["inputs"]["bg_removal_name"] == FILES["cut"]
    assert next(n for n in api.values() if n["class_type"] == "LoadImage")["inputs"]["image"] == "fig-1.png"
    assert next(n for n in api.values() if n["class_type"] == "Save3DAdvanced")["inputs"]["filename_prefix"] == "burrow-3d/j"
    ks = next(n for n in api.values() if n["class_type"] == "KSampler")["inputs"]
    assert ks["seed"] == 5 and ks["positive"][0] == "299"
    assert UI["nodes"][0]["widgets_values"] == [False]  # the template itself is left as it was


def test_model_choice_and_status():
    from burrow import shape3d
    assert shape3d.pick_model("hunyuan21") == "hunyuan21"
    assert shape3d.pick_model("") == "hunyuan21"  # nothing installed: the old one, as before
    keys = [m["key"] for m in shape3d.models_status()]
    assert keys == ["trellis2", "hunyuan21"]
    assert "licence" in shape3d.models_status()[0] and "MIT" in shape3d.models_status()[0]["licence"]
    assert shape3d.detail_status()["available"] is False  # no engine template here


def test_3mf_opens_as_a_zip_with_millimetres():
    import numpy as np
    from burrow import figure, meshkit
    v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype="float32")
    t = np.array([[0, 1, 2], [0, 1, 3], [0, 2, 3], [1, 2, 3]])
    data = meshkit.write_3mf(figure.printable(v, 50), t, "Ann & Bo")
    z = zipfile.ZipFile(io.BytesIO(data))
    model = z.read("3D/3dmodel.model").decode()
    assert set(z.namelist()) == {"[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model"}
    assert 'unit="millimeter"' in model and model.count("<triangle ") == 4 and "Ann &amp; Bo" in model
    zs = [float(x) for x in __import__("re").findall(r'z="([-0-9.]+)"', model)]
    assert abs(max(zs) - 50) < 1e-3 and abs(min(zs)) < 1e-3
