#!/usr/bin/env python3
"""A pretend ComfyUI for tests: same API shape, checks every workflow strictly, "draws" a tiny PNG."""
import argparse
import json
import os
import struct
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

# Required inputs of the real ComfyUI 0.46 nodes Burrow uses (from nodes.py / comfy_extras).
NODES = {
    "CheckpointLoaderSimple": {"ckpt_name"},
    "UNETLoader": {"unet_name", "weight_dtype"},
    "UnetLoaderGGUF": {"unet_name"},  # ComfyUI-GGUF (bundled in backend/comfy_nodes)
    "DualCLIPLoader": {"clip_name1", "clip_name2", "type"},
    "CLIPLoader": {"clip_name", "type"},
    "VAELoader": {"vae_name"},
    "LoraLoader": {"model", "clip", "lora_name", "strength_model", "strength_clip"},
    "CLIPSetLastLayer": {"clip", "stop_at_clip_layer"},
    "ModelSamplingAuraFlow": {"model", "shift"},
    "CLIPTextEncode": {"text", "clip"},
    "FluxGuidance": {"conditioning", "guidance"},
    "EmptyLatentImage": {"width", "height", "batch_size"},
    "EmptySD3LatentImage": {"width", "height", "batch_size"},
    "LoadImage": {"image"},
    "LoadImageMask": {"image", "channel"},
    "GrowMask": {"mask", "expand", "tapered_corners"},
    "SetLatentNoiseMask": {"samples", "mask"},
    "RepeatImageBatch": {"image", "amount"},
    "ImageCompositeMasked": {"destination", "source", "x", "y", "resize_source", "mask"},
    "ImageCrop": {"image", "width", "height", "x", "y"},
    "SolidMask": {"value", "width", "height"},
    "FeatherMask": {"mask", "left", "top", "right", "bottom"},
    "MaskComposite": {"destination", "source", "x", "y", "operation"},
    "ConditioningSetMask": {"conditioning", "mask", "strength", "set_cond_area"},
    "ConditioningCombine": {"conditioning_1", "conditioning_2"},
    "ImageScale": {"image", "upscale_method", "width", "height", "crop"},
    "VAEEncode": {"pixels", "vae"},
    "RepeatLatentBatch": {"samples", "amount"},
    "KSampler": {"model", "seed", "steps", "cfg", "sampler_name", "scheduler", "positive", "negative",
                 "latent_image", "denoise"},
    "VAEDecode": {"samples", "vae"},
    "SaveImage": {"images", "filename_prefix"},
    "ControlNetLoader": {"control_net_name"},
    "ControlNetApplyAdvanced": {"positive", "negative", "control_net", "image", "strength", "start_percent",
                                "end_percent"},
    # video (Stage 5)
    "LoraLoaderModelOnly": {"model", "lora_name", "strength_model"},
    "ModelSamplingSD3": {"model", "shift"},
    "WanImageToVideo": {"positive", "negative", "vae", "width", "height", "length", "batch_size"},
    "Wan22ImageToVideoLatent": {"vae", "width", "height", "length", "batch_size"},
    "EmptyHunyuanLatentVideo": {"width", "height", "length", "batch_size"},
    "KSamplerAdvanced": {"model", "add_noise", "noise_seed", "steps", "cfg", "sampler_name", "scheduler", "positive",
                         "negative", "latent_image", "start_at_step", "end_at_step", "return_with_leftover_noise"},
    "SaveWEBM": {"images", "filename_prefix", "codec", "fps", "crf"},
    # longer clips and MP4 (v0.37.0), as in ComfyUI's comfy_extras/nodes_video.py and nodes_images.py
    "ImageFromBatch": {"image", "batch_index", "length"},
    "ImageBatch": {"image1", "image2"},
    "CreateVideo": {"images", "fps"},
    "SaveVideo": {"video", "filename_prefix", "format", "codec"},
    "LoadVideo": {"file"},
    "GetVideoComponents": {"video"},
    # picture editor (v0.35.0), as the ComfyUI Qwen-Image-2.1 templates use it; reference pictures are a growing list
    "TextEncodeQwenImage21": {"clip", "prompt"},
    "ConditioningZeroOut": {"conditioning"},
    # music and sound effects (v0.39.0), as in comfy_extras/nodes_ace.py and nodes_audio.py
    "TextEncodeAceStepAudio1.5": {"clip", "tags", "lyrics", "seed", "bpm", "duration", "timesignature", "language",
                                  "keyscale"},
    "EmptyAceStep1.5LatentAudio": {"seconds", "batch_size"},
    "EmptyLatentAudio": {"seconds", "batch_size"},
    "VAEDecodeAudio": {"samples", "vae"},
    "SaveAudioMP3": {"audio", "filename_prefix", "quality"},
    "LoadAudio": {"audio"},
    # talking characters (v0.39.0), as in comfy_extras/nodes_wan.py, nodes_model_patch.py, nodes_audio_encoder.py
    "ModelPatchLoader": {"name"},
    "AudioEncoderLoader": {"audio_encoder_name"},
    "AudioEncoderEncode": {"audio_encoder", "audio"},
    "WanInfiniteTalkToVideo": {"mode", "model", "model_patch", "positive", "negative", "vae", "width", "height",
                               "length", "audio_encoder_output_1", "motion_frame_count", "audio_scale"},
    "KSamplerSelect": {"sampler_name"},
    "CFGGuider": {"model", "positive", "negative", "cfg"},
    "BasicScheduler": {"model", "scheduler", "steps", "denoise"},
    "RandomNoise": {"noise_seed"},
    "SamplerCustomAdvanced": {"noise", "guider", "sampler", "sigmas", "latent_image"},
    "CLIPVisionLoader": {"clip_name"},
    # 3D figures (v0.39.0), as in comfy_extras/nodes_hunyuan3d.py and nodes_save_3d.py
    "ImageOnlyCheckpointLoader": {"ckpt_name"},
    "CLIPVisionEncode": {"clip_vision", "image", "crop"},
    "Hunyuan3Dv2Conditioning": {"clip_vision_output"},
    "EmptyLatentHunyuan3Dv2": {"resolution", "batch_size"},
    "VAEDecodeHunyuan3D": {"samples", "vae", "num_chunks", "octree_resolution"},
    "VoxelToMesh": {"voxel", "algorithm", "threshold"},
    "SaveGLB": {"mesh", "filename_prefix"},
    # Manga Colorizer (v0.90.0), FLUX.2 Klein as in comfy_extras/nodes_flux.py and nodes_edit_model.py (ComfyUI 0.46)
    "ReferenceLatent": {"conditioning", "latent"},
    "Flux2Scheduler": {"steps", "width", "height"},
    "EmptyFlux2LatentImage": {"width", "height", "batch_size"},
    "BasicGuider": {"model", "conditioning"},
    # v0.99.0 Ideogram 4.6 (one class renamed on purpose: Burrow finds it by its shown name)
    "Ideogram46MagicPrompt": {"clip", "prompt", "seed"},
    "Ideogram4Scheduler": {"steps", "width", "height", "mu", "std"},
    "ReferenceMultiLatentSet": {"conditioning", "vae", "mode"},
    "Ideogram46Snapback": {"image", "reference"},
}
IDEOGRAM_INFO = {
    "Ideogram46MagicPrompt": {"display_name": "Ideogram 4.6 Magic Prompt", "input": {
        "required": {"clip": ["CLIP"], "prompt": ["STRING", {}], "seed": ["INT", {}]},
        "optional": {"width": ["INT", {}], "height": ["INT", {}], "images": ["COMFY_AUTOGROW_V3", {}]}},
        "output": ["STRING"]},
    "Ideogram4Scheduler": {"display_name": "Ideogram 4 Scheduler", "input": {
        "required": {"steps": ["INT", {}], "width": ["INT", {}], "height": ["INT", {}], "mu": ["FLOAT", {}],
                     "std": ["FLOAT", {}]}, "optional": {"alpha": ["FLOAT", {}]}}, "output": ["SIGMAS"]},
    "ReferenceMultiLatentSet": {"display_name": "Set Reference Multi Latent", "input": {
        "required": {"conditioning": ["CONDITIONING"], "vae": ["VAE"], "mode": [["new resolution", "keep resolution"]]},
        "optional": {"images": ["COMFY_AUTOGROW_V3", {}]}}, "output": ["CONDITIONING", "LATENT"]},
    "Ideogram46Snapback": {"display_name": "Ideogram 4.6 Snapback", "input": {
        "required": {"image": ["IMAGE"], "reference": ["IMAGE"]},
        "optional": {"change_threshold": ["INT", {}], "blur": ["INT", {}], "feather": ["INT", {}],
                     "shade_match": ["BOOLEAN", {}]}}, "output": ["IMAGE"]},
}
# optional inputs (may be given or left out)
OPTIONAL = {"TextEncodeAceStepAudio1.5": {"generate_audio_codes", "cfg_scale", "temperature", "top_p", "top_k", "min_p"},
            "WanInfiniteTalkToVideo": {"clip_vision_output", "start_image", "previous_frames", "audio_encoder_output_2",
                                       "mask_1", "mask_2", "mode.audio_encoder_output_2", "mode.mask_1", "mode.mask_2"},
            "ModelSamplingAuraFlow": {"sampling"},
            "CreateVideo": {"audio"}, "WanImageToVideo": {"start_image", "clip_vision_output", "ref_pad_image"},
            "Wan22ImageToVideoLatent": {"start_image"}, "CLIPLoader": {"device"},
            "TextEncodeQwenImage21": {"vae", "negative_prompt", "resolution", *(f"images.image_{i}" for i in range(1, 11))},
            "Ideogram46MagicPrompt": {"width", "height", *(f"images.image_{i}" for i in range(1, 11))},
            "Ideogram4Scheduler": {"alpha"},
            "ReferenceMultiLatentSet": {f"images.image_{i}" for i in range(1, 11)},
            "Ideogram46Snapback": {"change_threshold", "blur", "feather", "shade_match"}}
FOLDERS = {"ckpt_name": "checkpoints", "unet_name": "diffusion_models", "clip_name": "text_encoders",
           "clip_name1": "text_encoders", "clip_name2": "text_encoders", "vae_name": "vae", "lora_name": "loras",
           "control_net_name": "controlnet", "name": "model_patches", "audio_encoder_name": "audio_encoders"}
CLIP_TYPES = {"DualCLIPLoader": {"flux", "sdxl", "sd3"}, "CLIPLoader": {"chroma", "lumina2", "stable_diffusion", "wan", "qwen_image", "stable_audio", "flux2", "ideogram4"}}

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8188)
ap.add_argument("--listen", default="127.0.0.1")
ap.add_argument("--extra-model-paths-config")
ap.add_argument("--output-directory")
ap.add_argument("--input-directory")
ap.add_argument("--temp-directory")
ap.add_argument("--user-directory")
ap.add_argument("--reserve-vram")
ap.add_argument("--preview-method")
ap.add_argument("--disable-auto-launch", action="store_true")
ap.add_argument("--disable-partner-nodes", action="store_true")
ap.add_argument("--fast-disk", action="store_true")
for _flag in ("--offline", "--disable-metadata", "--disable-all-custom-nodes", "--disable-product-tips"):
    ap.add_argument(_flag, action="store_true")
ap.add_argument("--whitelist-custom-nodes", nargs="+", default=[])
args = ap.parse_args()

# Like the real engine: the GGUF loader only exists when its add-on folder is listed and allowed (v0.88)
_nodes_dir = next((ln.split(":", 1)[1].strip().strip("'").replace("''", "'")
                   for ln in Path(args.extra_model_paths_config).read_text().splitlines()
                   if ln.strip().startswith("custom_nodes:")), "")
if "ComfyUI-GGUF" not in args.whitelist_custom_nodes or not (Path(_nodes_dir) / "ComfyUI-GGUF" / "nodes.py").is_file():
    NODES.pop("UnetLoaderGGUF", None)

base = None
for line in Path(args.extra_model_paths_config).read_text().splitlines():
    if line.strip().startswith("base_path:"):
        raw = line.split(":", 1)[1].strip()
        if raw.startswith("'") and raw.endswith("'"):  # single-quoted YAML, as Burrow writes it (v0.33.5)
            raw = raw[1:-1].replace("''", "'")
        base = Path(raw)
OUT = Path(args.output_directory)
INP = Path(args.input_directory)
history: dict = {}
interrupted: set = set()
vram = {"held": 0}  # bytes PyTorch "holds": a model after a picture, nothing after /free


OLD_ENGINE = bool(os.environ.get("FAKE_OLD_ENGINE"))


def png(w, h):
    raw = b"".join(b"\0" + b"\x80\x40\x20" * w for _ in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def validate(prompt):
    errors = []
    for nid, node in prompt.items():
        cls, inputs = node.get("class_type"), node.get("inputs", {})
        if cls not in NODES:
            errors.append(f"{nid}: unknown node {cls}")
            continue
        if not (NODES[cls] <= set(inputs) <= NODES[cls] | OPTIONAL.get(cls, set())):
            errors.append(f"{nid}: {cls} inputs {sorted(inputs)} != {sorted(NODES[cls])}")
        for k, v in inputs.items():
            if isinstance(v, list):
                if len(v) != 2 or str(v[0]) not in prompt:
                    errors.append(f"{nid}: bad link {k}={v}")
            if k in FOLDERS and not (base / FOLDERS[k] / v).exists():
                errors.append(f"{nid}: {FOLDERS[k]}/{v} not found")
            if k in ("image", "file") and cls in ("LoadImage", "LoadImageMask", "LoadVideo") and not (INP / v).exists():
                errors.append(f"{nid}: input {v} not found")
            if k == "audio" and cls == "LoadAudio" and not (INP / v).exists():
                errors.append(f"{nid}: input {v} not found")
        if cls in CLIP_TYPES and inputs.get("type") not in CLIP_TYPES[cls]:
            errors.append(f"{nid}: bad clip type {inputs.get('type')}")
    return errors


def run(pid, prompt):
    time.sleep(0.2)
    save = next(n for n in prompt.values() if n["class_type"] in ("SaveImage", "SaveWEBM", "SaveVideo", "SaveAudioMP3",
                                                                   "SaveGLB"))
    edit = next((n for n in prompt.values() if n["class_type"] == "TextEncodeQwenImage21"), None)
    if edit and not edit["inputs"].get("prompt", "").strip():
        history[pid] = {"outputs": {}, "status": {"status_str": "error", "completed": False, "messages": []}}
        return
    if save["class_type"] in ("SaveAudioMP3", "SaveGLB"):  # one sound or one 3D file
        audio = save["class_type"] == "SaveAudioMP3"
        prefix = save["inputs"]["filename_prefix"]
        sub, stem = (prefix.rsplit("/", 1) if "/" in prefix else ("", prefix))
        (OUT / sub).mkdir(parents=True, exist_ok=True)
        name = f"{stem}_00001_.mp3" if audio else f"{stem}_00001_.glb"
        (OUT / sub / name).write_bytes(b"ID3fake-mp3" if audio else b"glTF\x02\x00\x00\x00fake-glb")
        (OUT.parent / "last_prompt.json").write_text(json.dumps(prompt))
        history[pid] = {"outputs": {"9": {"audio" if audio else "3d": [{"filename": name, "subfolder": sub,
                                                                         "type": "output"}]}},
                        "status": {"status_str": "success", "completed": True, "messages": []}}
        return
    video = save["class_type"] in ("SaveWEBM", "SaveVideo")
    ext = ".mp4" if save["class_type"] == "SaveVideo" else ".webm"
    lat = next((n for n in prompt.values() if n["class_type"].startswith("Empty")
                and "length" not in n["inputs"]), None)
    w, h, b = ((lat["inputs"]["width"], lat["inputs"]["height"], lat["inputs"]["batch_size"]) if lat else (64, 64, 1))
    text = " ".join(t for n in prompt.values() if n["class_type"] == "CLIPTextEncode"
                    for t in [n["inputs"].get("text", "")] if isinstance(t, str))  # a linked text is a list
    if "TRIGGER_OOM" in text:
        history[pid] = {"outputs": {}, "status": {"status_str": "error", "completed": False, "messages": [
            ["execution_error", {"exception_type": "torch.OutOfMemoryError", "exception_message": "CUDA out of memory"}]]}}
        return
    for _ in range(10):
        if pid in interrupted:
            history[pid] = {"outputs": {}, "status": {"status_str": "error", "completed": False, "messages": []}}
            return
        time.sleep(0.03)
    vram["held"] = 2 * 1024 ** 3
    prefix = save["inputs"]["filename_prefix"]
    sub, stem = (prefix.rsplit("/", 1) if "/" in prefix else ("", prefix))
    (OUT / sub).mkdir(parents=True, exist_ok=True)
    imgs = []
    for i in range(1 if video else b):
        name = f"{stem}_{i:05d}_{ext}" if video else f"{stem}_{i:05d}_.png"
        (OUT / sub / name).write_bytes(b"\x1aE\xdf\xa3fake-webm" if video else png(min(w, 64), min(h, 64)))
        imgs.append({"filename": name, "subfolder": sub, "type": "output"})
    (OUT.parent / "last_prompt.json").write_text(json.dumps(prompt))
    history[pid] = {"outputs": {"9": {"images": imgs}}, "status": {"status_str": "success", "completed": True,
                                                                   "messages": []}}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/system_stats":
            return self._json({"devices": [{"name": "fake", "torch_vram_total": vram["held"]}]})
        if p.startswith("/history/"):
            pid = p.split("/")[-1]
            return self._json({pid: history[pid]} if pid in history else {})
        if p == "/object_info":  # the whole list (only what Burrow asks the whole list for)
            return self._json({} if OLD_ENGINE else IDEOGRAM_INFO)
        if p == "/object_info/KSampler":
            return self._json({"KSampler": {"input": {"required": {"sampler_name": [["euler", "dpmpp_2m"]],
                                                                    "scheduler": [["normal", "karras"]]}}}})
        if p == "/object_info/SaveVideo" and not OLD_ENGINE:
            return self._json({"SaveVideo": {"input": {"required": {
                "video": ["VIDEO"], "filename_prefix": ["STRING", {}], "format": [["auto", "mp4"], {}],
                "codec": [["auto", "h264"], {}]}}}})
        if p == "/object_info/ImageBatch" and not OLD_ENGINE:
            return self._json({"ImageBatch": {"input": {"required": {"image1": ["IMAGE"], "image2": ["IMAGE"]}}}})
        if p == "/object_info/ImageFromBatch" and not OLD_ENGINE:
            return self._json({"ImageFromBatch": {"input": {"required": {
                "image": ["IMAGE"], "batch_index": ["INT", {}], "length": ["INT", {}]}}}})
        if p == "/object_info/GetVideoComponents" and not OLD_ENGINE:
            return self._json({"GetVideoComponents": {"input": {"required": {"video": ["VIDEO"]}}}})
        if p == "/object_info/TextEncodeQwenImage21":
            return self._json({"TextEncodeQwenImage21": {
                "input": {"required": {"clip": ["CLIP"], "prompt": ["STRING", {"multiline": True}]},
                          "optional": {"vae": ["VAE"], "negative_prompt": ["STRING", {}], "resolution": ["INT", {}],
                                       "images": ["COMFY_AUTOGROW_V3", {}]}},
                "output": ["CONDITIONING", "CONDITIONING", "LATENT"]}})
        self._json({}, 404)

    def do_POST(self):
        p = urlparse(self.path).path
        body = self._body()
        if p == "/prompt":
            errs = validate(body["prompt"])
            if errs:
                return self._json({"error": {"message": "Prompt outputs failed validation"},
                                   "node_errors": {"x": {"errors": [{"message": e, "details": ""} for e in errs]}}}, 400)
            pid = body["prompt_id"]
            threading.Thread(target=run, args=(pid, body["prompt"]), daemon=True).start()
            return self._json({"prompt_id": pid, "number": 1, "node_errors": {}})
        if p == "/interrupt":
            interrupted.add(body.get("prompt_id"))
            return self._json({})
        if p == "/free":
            if body.get("unload_models") or body.get("free_memory"):
                vram["held"] = 0
            return self._json({})
        if p == "/queue":
            return self._json({})
        self._json({}, 404)


ThreadingHTTPServer((args.listen, args.port), H).serve_forever()
