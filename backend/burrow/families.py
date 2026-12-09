"""Image model "recipes": good default settings for each kind of model, the helper files it needs, a VRAM
estimate, ready-made styles, and the hidden ComfyUI workflow Burrow builds (nobody ever sees a node graph).

The recipes themselves are data, in recipes.json next to this file. New model types, helper files and styles can
be added there (or in extra *.json files in /data/recipes) without touching the code.
"""

from __future__ import annotations

import re
import json
import logging
from pathlib import Path
from typing import Any

from . import config

MB = 1024 * 1024
RECIPES_FILE = Path(__file__).with_name("recipes.json")
USER_RECIPES_DIR = config.DATA_DIR / "recipes"


def _merge(base: dict[str, Any], extra: dict[str, Any]) -> None:
    for section in ("helpers", "families", "styles"):
        for key, val in (extra.get(section) or {}).items():
            if isinstance(val, dict) and isinstance(base[section].get(key), dict):
                base[section][key] = {**base[section][key], **val}
            else:
                base[section][key] = val


def load_recipes() -> dict[str, Any]:
    data = json.loads(RECIPES_FILE.read_text(encoding="utf-8"))
    if USER_RECIPES_DIR.is_dir():
        for p in sorted(USER_RECIPES_DIR.glob("*.json")):
            try:
                _merge(data, json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError) as e:
                logging.warning("Skipping broken recipe file %s: %s", p, e)
    return data


RECIPES = load_recipes()
HELPERS: dict[str, dict[str, Any]] = RECIPES["helpers"]
FAMILIES: dict[str, dict[str, Any]] = RECIPES["families"]
STYLES: dict[str, dict[str, Any]] = RECIPES["styles"]
SAMPLERS: list[str] = RECIPES["samplers"]
SCHEDULERS: list[str] = RECIPES["schedulers"]
ADULT_ONLY_NEGATIVE: list[str] = RECIPES["adult_only_negative"]


def family_info(family: str) -> dict[str, Any] | None:
    return FAMILIES.get(family)


def family_for_base_model(base_model: str) -> str:
    """Civitai-style base model name ("Illustrious", "Flux.1 D") -> recipe name."""
    b = (base_model or "").strip().lower()
    for name, fam in FAMILIES.items():
        if b in (fam.get("base_model_names") or []):
            return name
    return ""


def defaults_for(model: dict[str, Any]) -> dict[str, Any]:
    """Good starting settings for an installed image model."""
    meta = model.get("meta") or {}
    fam = FAMILIES.get(meta.get("family", ""), FAMILIES["sdxl"])
    d = dict(fam["defaults"])
    base_model = (meta.get("base_model") or "").lower()
    for names, override in (fam.get("variants_by_base_model") or {}).items():
        if any(n in base_model for n in names.split("|")):
            d.update(override)
    d.update((fam.get("variants") or {}).get(variant_of(model), {}))
    # v0.39.1: a few-step model (Lightning, Hyper, DMD2, Turbo, LCM) gives burnt pictures at 28 steps and a guidance of
    # 6, so it gets the few-step settings it was made for.
    if meta.get("family") in ("sd15", "sdxl"):
        words = " ".join(str(x) for x in (model.get("name"), *(model.get("files") or []), meta.get("version_name"),
                                          meta.get("base_model")) if x).lower()
        m = FAST_WORDS.search(words)
        if m:
            d.update(FAST_LCM if m.group(0) in ("lcm", "dmd", "dmd2") else FAST)
    # The model maker's own settings (from the example pictures on its Civitai page) win over the general ones.
    d.update(maker_ok(meta.get("maker_settings")))
    d["width"] = d["height"] = fam["base"]
    return d


def variant_of(model: dict[str, Any]) -> str:
    """The model's variant: what its file says (Flux "schnell"/"dev"), or "base" for the full Z-Image (v0.88), which
    needs about 30 steps and a real guidance scale where Turbo needs 8 steps and none."""
    meta = model.get("meta") or {}
    if meta.get("family") == "zimage" and zimage_base(model):
        return "base"
    return str(meta.get("variant") or "")


ZIMAGE_BASE_REPOS = {"comfy-org/z_image", "tongyi-mai/z-image", "unsloth/z-image-gguf", "jayn7/z-image-gguf"}


def zimage_base(model: dict[str, Any]) -> bool:
    """The full Z-Image rather than the fast Turbo one. Fine-tunes that don't say are taken to be Turbo ones (most
    are), so they never get 30 slow steps."""
    meta = model.get("meta") or {}
    words = " ".join(str(x) for x in (model.get("name"), model.get("repo"), *(model.get("files") or []),
                                      meta.get("hf_path"), meta.get("version_name"), meta.get("base_model")) if x).lower()
    if "turbo" in words or "distill" in words or FAST_WORDS.search(words):
        return False
    if "base" in str(meta.get("base_model") or "").lower():
        return True
    if str(model.get("repo") or "").lower() in ZIMAGE_BASE_REPOS:
        return True
    stems = [Path(str(x)).name.lower().rsplit(".", 1)[0] for x in (*(model.get("files") or []), meta.get("hf_path")) if x]
    return any(ZIMAGE_BASE_FILE.match(st) for st in stems)


# the official file names: "z_image_bf16", "z-image-Q4_K_M", "zimage_base_fp8" (a fine-tune has a name of its own)
ZIMAGE_BASE_FILE = re.compile(r"^z[-_ ]?image(?:[-_ ]?base)?(?:[-_ ](?:bf16|fp16|fp8\w*|f16|f32|int8\w*|i?q\d\w*|nvfp4\w*))?$")


FAST_WORDS = re.compile(r"(?<![a-z])(?:lightning|hyper(?:sd)?|dmd2?|turbo|lcm|\d{1,2}[ _-]?steps?)(?![a-z])")
FAST = {"steps": 8, "cfg": 1.5, "sampler": "euler", "scheduler": "sgm_uniform"}
FAST_LCM = {"steps": 8, "cfg": 1.0, "sampler": "lcm", "scheduler": "exponential"}


def maker_ok(ms: Any) -> dict[str, Any]:
    """Only sensible, known values from a model page are used, so a strange example can't break pictures."""
    if not isinstance(ms, dict):
        return {}
    out: dict[str, Any] = {}
    if isinstance(ms.get("steps"), (int, float)) and 1 <= ms["steps"] <= 80:
        out["steps"] = int(ms["steps"])
    if isinstance(ms.get("cfg"), (int, float)) and 0.5 <= ms["cfg"] <= 15:
        out["cfg"] = round(float(ms["cfg"]), 1)
    if ms.get("sampler") in SAMPLERS:
        out["sampler"] = ms["sampler"]
        if ms.get("scheduler") in SCHEDULERS:
            out["scheduler"] = ms["scheduler"]
    return out


def size_presets(family: str) -> list[dict[str, Any]]:
    base = FAMILIES.get(family, FAMILIES["sdxl"])["base"]
    if base <= 512:
        sizes = [("Square", 512, 512), ("Portrait", 512, 768), ("Landscape", 768, 512)]
    elif base <= 768:
        sizes = [("Square", 768, 768), ("Portrait", 640, 960), ("Landscape", 960, 640)]
    else:
        sizes = [("Square", 1024, 1024), ("Portrait", 832, 1216), ("Landscape", 1216, 832),
                 ("Tall", 768, 1344), ("Wide", 1344, 768)]
    return [{"label": n, "width": w, "height": h} for n, w, h in sizes]


def estimate_mb(family: str, main_bytes: int, text_encoder_bytes: int, lora_bytes: int,
                width: int, height: int, batch: int) -> dict[str, int]:
    """Rough VRAM needed to run comfortably ("need") and the least it can squeeze into with offloading ("min")."""
    fam = FAMILIES.get(family, FAMILIES["sdxl"])
    mp = max(width * height / 1_000_000, 0.25) * max(batch, 1) ** 0.85
    act = int(fam["act_mb_per_mp"] * mp)
    main = main_bytes / MB
    te = text_encoder_bytes / MB
    # ComfyUI runs the text encoder first, then the image model, swapping between them when space is short.
    weights = max(main, te) + lora_bytes / MB
    need = int(weights + act + 450)
    least = int(max(fam["min_vram_mb"], 0.35 * weights) + act)
    return {"need_mb": need, "min_mb": min(least, need)}


# ---------------- workflow builder ----------------

class Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self._n = 0

    def add(self, cls: str, **inputs: Any) -> str:
        self._n += 1
        nid = str(self._n)
        self.nodes[nid] = {"class_type": cls, "inputs": inputs}
        return nid


def out(nid: str, i: int = 0) -> list[Any]:
    return [nid, i]


def speed_nodes(g: Graph, model: list[Any], job: dict[str, Any]) -> list[Any]:
    """v0.56.0: the speed-ups the speed test kept for this model (see speedup.py). Both only change how fast the
    model works, not what it draws or how much graphics card memory it needs."""
    if float(job.get("easycache") or 0) > 0:
        model = out(g.add("EasyCache", model=model, reuse_threshold=float(job["easycache"]), start_percent=0.15,
                          end_percent=0.95, verbose=False))
    if job.get("compile"):
        model = out(g.add("TorchCompileModel", model=model, backend="inductor"))
    return model


def build_workflow(job: dict[str, Any]) -> dict[str, Any]:
    """Turn simple settings into a ComfyUI "API format" workflow.

    job keys: family, loader ("checkpoint" | "split"), model_file, text_encoders [files], vae_file (optional),
    loras [{file, strength}], prompt, negative, width, height, batch, steps, cfg, sampler, scheduler, seed,
    clip_skip, guidance, shift, init_image (input filename) and denoise, prefix, and for repainting part of a
    picture: mask_image (input filename; white = repaint) and mask_grow (pixels to widen the painted area).
    """
    fam_name = job["family"]
    fam = FAMILIES[fam_name]
    g = Graph()

    if job["loader"] == "checkpoint":
        ck = g.add("CheckpointLoaderSimple", ckpt_name=job["model_file"])
        model, clip, vae = out(ck, 0), out(ck, 1), out(ck, 2)
    else:
        if str(job["model_file"]).lower().endswith(".gguf"):  # v0.88: GGUF image models, via the bundled loader
            un = g.add("UnetLoaderGGUF", unet_name=job["model_file"])
        else:
            un = g.add("UNETLoader", unet_name=job["model_file"], weight_dtype="default")
        model = out(un)
        tes = job["text_encoders"]
        if fam.get("text_encoder_loader") == "dual":
            cl = g.add("DualCLIPLoader", clip_name1=tes[0], clip_name2=tes[1], type=fam["clip_type"])
        else:
            cl = g.add("CLIPLoader", clip_name=tes[0], type=fam["clip_type"])
        clip = out(cl)
        vae = None
    if job.get("vae_file"):
        vae = out(g.add("VAELoader", vae_name=job["vae_file"]))
    if vae is None:
        raise ValueError("This model needs a VAE file")

    def add_loras(model: list[Any], clip: list[Any], loras: list[dict[str, Any]]) -> tuple[list[Any], list[Any]]:
        for lora in loras:
            s = float(lora.get("strength", 1.0))
            ll = g.add("LoraLoader", model=model, clip=clip, lora_name=lora["file"], strength_model=s,
                       strength_clip=float(lora.get("strength_clip", s)))
            model, clip = out(ll, 0), out(ll, 1)
        return model, clip

    def finish(model: list[Any], clip: list[Any]) -> tuple[list[Any], list[Any]]:
        clip_skip = int(job.get("clip_skip") or 1)
        if fam.get("clip_skip") and clip_skip > 1:
            clip = out(g.add("CLIPSetLastLayer", clip=clip, stop_at_clip_layer=-clip_skip))
        ms = fam.get("model_sampling")
        if job.get("vpred"):  # v0.53.0: v-prediction models (most NoobAI merges) draw grey mush without this
            model = out(g.add("ModelSamplingDiscrete", model=model, sampling="v_prediction", zsnr=True))
            model = out(g.add("RescaleCFG", model=model, multiplier=0.7))
        elif ms:
            setting = ms.get("setting", "shift")
            model = out(g.add(ms["node"], model=model,
                              **{setting: float(job.get(setting) or fam["defaults"].get(setting, 3.0))}))
        return model, clip

    raw_model, raw_clip = add_loras(model, clip, job.get("loras") or [])
    model, clip = finish(raw_model, raw_clip)
    model = speed_nodes(g, model, job)

    pos = out(g.add("CLIPTextEncode", text=job["prompt"], clip=clip))
    if fam.get("guidance_node") and job.get("guidance") is not None and job.get("variant") != "schnell":
        pos = out(g.add("FluxGuidance", conditioning=pos, guidance=float(job["guidance"])))
    # v0.88: the full Z-Image listens to a "don't draw" box (it uses a real guidance scale), Turbo doesn't
    neg_text = job.get("negative", "") if fam["negative"] or job.get("variant") == "base" else ""
    neg = out(g.add("CLIPTextEncode", text=neg_text, clip=clip))

    # Two or three people: each one is described (and drawn with their own trained look) only in their own part of
    # the picture, so one person's scar, hair or outfit can't end up on the other. See draw_regions().
    regions = job.get("regions") or []
    region_parts: dict[int, tuple[list[Any], list[Any], list[Any]]] = {}

    def region_part(i: int, text: str) -> tuple[list[Any], list[Any], list[Any]]:
        """(model, positive, negative) for person i: their own LoRAs on top of the shared ones, their own words."""
        r = regions[i]
        if r.get("loras"):
            m, c = finish(*add_loras(raw_model, raw_clip, r["loras"]))
            n = out(g.add("CLIPTextEncode", text=neg_text, clip=c))
        else:
            m, c, n = model, clip, neg
        return m, out(g.add("CLIPTextEncode", text=text, clip=c)), n

    if job.get("person_fixes"):  # "fix each person": repaint each body on its own, with only that person's look
        base = out(g.add("LoadImage", image=job["init_image"]))
        for n, fix in enumerate(job["person_fixes"]):
            who = int(fix.get("region", -1))
            if 0 <= who < len(regions):
                if who not in region_parts:
                    region_parts[who] = region_part(who, regions[who]["prompt"])
                f_model, f_pos, f_neg = region_parts[who]
            else:
                f_model, f_pos, f_neg = model, pos, neg
            x, y, bw, bh = int(fix["x"]), int(fix["y"]), int(fix["w"]), int(fix["h"])
            crop = out(g.add("ImageCrop", image=base, width=bw, height=bh, x=x, y=y))
            big = out(g.add("ImageScale", image=crop, upscale_method="lanczos", width=int(fix["draw_w"]),
                            height=int(fix["draw_h"]), crop="disabled"))
            body = out(g.add("LoadImageMask", image=fix["mask_image"], channel="red"))
            latent = out(g.add("SetLatentNoiseMask", samples=out(g.add("VAEEncode", pixels=big, vae=vae)), mask=body))
            ks = g.add("KSampler", model=f_model, seed=int(job["seed"]) + 100 + n, steps=int(job["steps"]),
                       cfg=float(job["cfg"]), sampler_name=job["sampler"], scheduler=job["scheduler"], positive=f_pos,
                       negative=f_neg, latent_image=latent, denoise=float(fix.get("denoise") or job.get("denoise", FIX_DENOISE)))
            new = out(g.add("VAEDecode", samples=out(ks), vae=vae))
            new = out(g.add("ImageScale", image=new, upscale_method="lanczos", width=bw, height=bh, crop="disabled"))
            base = out(g.add("ImageCompositeMasked", destination=base, source=new, x=x, y=y, resize_source=False,
                             mask=body))
        g.add("SaveImage", images=base, filename_prefix=job.get("prefix", "burrow"))
        return g.nodes

    if job.get("detail_boxes"):  # face touch-up: redraw small squares of a finished picture at full size
        base = out(g.add("LoadImage", image=job["init_image"]))
        side = int(job.get("detail_size") or 1024)
        owners = job.get("detail_regions") or []
        for n, (x, y, bw, bh) in enumerate(job["detail_boxes"]):
            who = owners[n] if n < len(owners) else -1
            if 0 <= who < len(regions):  # this face belongs to one person: redraw it with only their look
                if who not in region_parts:
                    region_parts[who] = region_part(who, regions[who]["prompt"])
                f_model, f_pos, f_neg = region_parts[who]
            else:
                f_model, f_pos, f_neg = model, pos, neg
            crop = out(g.add("ImageCrop", image=base, width=int(bw), height=int(bh), x=int(x), y=int(y)))
            big = out(g.add("ImageScale", image=crop, upscale_method="lanczos", width=side, height=side, crop="disabled"))
            ks = g.add("KSampler", model=f_model, seed=int(job["seed"]) + n, steps=int(job["steps"]), cfg=float(job["cfg"]),
                       sampler_name=job["sampler"], scheduler=job["scheduler"], positive=f_pos, negative=f_neg,
                       latent_image=out(g.add("VAEEncode", pixels=big, vae=vae)), denoise=float(job.get("denoise", 0.4)))
            new = out(g.add("VAEDecode", samples=out(ks), vae=vae))
            new = out(g.add("ImageScale", image=new, upscale_method="lanczos", width=int(bw), height=int(bh), crop="disabled"))
            edge = max(4, int(bw) // 8)  # soft edges, so no square shows where the new face meets the old picture
            soft = out(g.add("FeatherMask", mask=out(g.add("SolidMask", value=1.0, width=int(bw), height=int(bh))),
                             left=edge, top=edge, right=edge, bottom=edge))
            base = out(g.add("ImageCompositeMasked", destination=base, source=new, x=int(x), y=int(y),
                             resize_source=False, mask=soft))
        g.add("SaveImage", images=base, filename_prefix=job.get("prefix", "burrow"))
        return g.nodes

    w, h, batch = int(job["width"]), int(job["height"]), int(job.get("batch") or 1)
    denoise = 1.0
    mask = img = None
    if job.get("init_image"):
        img = out(g.add("LoadImage", image=job["init_image"]))
        img = out(g.add("ImageScale", image=img, upscale_method="lanczos", width=w, height=h, crop="center"))
        latent = out(g.add("VAEEncode", pixels=img, vae=vae))
        if job.get("mask_image"):  # only redraw the painted part
            mask = out(g.add("LoadImageMask", image=job["mask_image"], channel="red"))
            mask = out(g.add("GrowMask", mask=mask, expand=int(job.get("mask_grow", 8)), tapered_corners=True))
            latent = out(g.add("SetLatentNoiseMask", samples=latent, mask=mask))
        if batch > 1:
            latent = out(g.add("RepeatLatentBatch", samples=latent, amount=batch))
        denoise = float(job.get("denoise", 0.6))
    else:
        cls = "EmptySD3LatentImage" if fam["latent"] == "sd3" else "EmptyLatentImage"
        latent = out(g.add(cls, width=w, height=h, batch_size=batch))

    use_regions = bool(regions) and img is None
    if use_regions:  # the shared scene everywhere (a little weaker), each person's own words only in their part
        masks = [out(g.add("LoadImageMask", image=r["mask_image"], channel="red")) if r.get("mask_image")
                 else region_mask(g, w, h, int(r["x"]), int(r["w"])) for r in regions]
        pos = out(g.add("ConditioningSetMask", conditioning=pos, strength=SCENE_WEIGHT, set_cond_area="default",
                        mask=out(g.add("SolidMask", value=1.0, width=w, height=h))))
        for r, m in zip(regions, masks):
            c = out(g.add("CLIPTextEncode", text=r["prompt"], clip=clip))
            c = out(g.add("ConditioningSetMask", conditioning=c, strength=1.0, set_cond_area="default", mask=m))
            pos = out(g.add("ConditioningCombine", conditioning_1=pos, conditioning_2=c))
    control = job.get("control")
    if control and img is None:  # pose guide: each body goes where its stick figure is
        cn = out(g.add("ControlNetLoader", control_net_name=control["file"]))
        guide = g.add("ControlNetApplyAdvanced", positive=pos, negative=neg, control_net=cn,
                      image=out(g.add("LoadImage", image=control["image"])), strength=float(control.get("strength", 0.8)),
                      start_percent=0.0, end_percent=float(control.get("end", POSE_END)))
        pos, neg = out(guide, 0), out(guide, 1)
    ks = g.add("KSampler", model=model, seed=int(job["seed"]), steps=int(job["steps"]), cfg=float(job["cfg"]),
               sampler_name=job["sampler"], scheduler=job["scheduler"], positive=pos, negative=neg,
               latent_image=latent, denoise=denoise)
    samples = out(ks)
    if use_regions:
        # A person with their own trained look (LoRA): redraw only their part with it, so it never touches anyone else
        for i, (r, m) in enumerate(zip(regions, masks)):
            if not r.get("loras"):
                continue
            r_model, r_pos, r_neg = region_part(i, r["prompt"])
            samples = out(g.add("KSampler", model=r_model, seed=int(job["seed"]) + 1 + i, steps=int(job["steps"]),
                                cfg=float(job["cfg"]), sampler_name=job["sampler"], scheduler=job["scheduler"],
                                positive=r_pos, negative=r_neg, denoise=REGION_DENOISE,
                                latent_image=out(g.add("SetLatentNoiseMask", samples=samples, mask=m))))
    pixels = out(g.add("VAEDecode", samples=samples, vae=vae))
    if mask is not None and img is not None:  # paste the new part back so the rest stays pixel-for-pixel the same
        dest = out(g.add("RepeatImageBatch", image=img, amount=batch)) if batch > 1 else img
        pixels = out(g.add("ImageCompositeMasked", destination=dest, source=pixels, x=0, y=0, resize_source=False,
                           mask=mask))
    g.add("SaveImage", images=pixels, filename_prefix=job.get("prefix", "burrow"))
    return g.nodes


SCENE_WEIGHT = 0.5  # how much the shared scene still counts inside each person's part (keeps the picture as one)
REGION_DENOISE = 0.5  # how much of a person's part their own trained look redraws
FIX_DENOISE = 0.5  # "fix each person": how much of each body is redrawn with only that person's look
POSE_END = 0.8  # the pose guide steers the first 80% of the steps, then lets the details settle by themselves


def region_spans(n: int, width: int, close: bool = False) -> list[tuple[int, int]]:
    """Side-by-side parts of the picture, one per person, left to right: [(x, width)] in pixels. Neighbours overlap a
    little (with soft edges) so there's no seam down the middle; a lot when they touch (a hug, a kiss, sex)."""
    overlap = max(16, width // (8 if close else 24)) // 8 * 8
    step = width / max(n, 1)
    spans = []
    for i in range(n):
        x0 = 0 if i == 0 else max(0, int(i * step) - overlap) // 8 * 8
        x1 = width if i == n - 1 else min(width, int((i + 1) * step) + overlap) // 8 * 8
        spans.append((x0, x1 - x0))
    return spans


def region_of(x_center: float, width: int, n: int) -> int:
    """Which person's part a point is in (by the middle of each part)."""
    return min(max(int(x_center / max(width, 1) * n), 0), n - 1)


def region_mask(g: Graph, w: int, h: int, x: int, rw: int) -> list[Any]:
    """A mask that's white over one person's part, fading out softly towards the neighbours."""
    edge = max(8, w // 16)
    piece = out(g.add("FeatherMask", mask=out(g.add("SolidMask", value=1.0, width=rw, height=h)),
                      left=edge if x > 0 else 0, top=0, right=edge if x + rw < w else 0, bottom=0))
    return out(g.add("MaskComposite", destination=out(g.add("SolidMask", value=0.0, width=w, height=h)),
                     source=piece, x=x, y=0, operation="add"))


TEEN_RE = re.compile(r"\b(?:adult\s+)?teen(?:s|age|aged|ager|agers)?\b", re.I)


def grown_up(text: str) -> str:
    """In adults-only styles "teen" words become "young adult": they pull against the style's own adults-only
    words, which makes a character's age and face drift from picture to picture."""
    return TEEN_RE.sub("young adult", text or "")


def compose_prompt(style: str | None, prompt: str, negative: str, looks: list[str], people: str = "",
                   tamer: bool = False, look_weight: float = 1.0, quality: bool = True) -> tuple[str, str]:
    """Build the final prompt: style quality tags, people count, saved character looks (word for word), your text.
    quality=False leaves out the style's quality tags (the "Burrow adds words" switch is off)."""
    st = STYLES.get(style or "")
    parts: list[str] = []
    neg = negative.strip()
    if st and st.get("adult_only"):  # everyone is an adult here: age words that say otherwise fight the style
        prompt = grown_up(prompt)
        looks = [grown_up(look) for look in looks]
    if st and quality:
        parts.append(st["prefix"])
    if people:
        parts.append(people)
    prefix_tags = {t.strip().lower() for t in st["prefix"].split(",")} if st else set()
    for look in looks:
        if prefix_tags:  # a look that carries the style's quality tags too would repeat them
            look = ", ".join(t.strip() for t in look.split(",") if t.strip() and t.strip().lower() not in prefix_tags)
        look = look.strip().strip(",")
        if not look:
            continue
        if st and st.get("adult_only") and not look.lower().startswith("adult"):
            look = "adult, " + look
        parts.append(f"({look}:{look_weight:g})" if look_weight and abs(look_weight - 1) > 0.01 else look)
    if prompt.strip():
        parts.append(prompt.strip())
    if st:
        # "Things to avoid" stays exactly what you typed (empty means empty); the UI's Suggest button fills in
        # st["negative"] if you want it. Only the adults-only words below are always added.
        if st.get("adult_only"):  # always on in this style, even if you edit the list
            have = {t.strip().lower() for t in neg.split(",")}
            missing = [t for t in ADULT_ONLY_NEGATIVE if t not in have]
            if missing:
                neg = ", ".join(missing + ([neg] if neg else []))
        if tamer and st.get("tamer_tag") and st["tamer_tag"] not in neg:
            neg = f"{neg}, {st['tamer_tag']}" if neg else st["tamer_tag"]
    return ", ".join(p for p in parts if p), neg
