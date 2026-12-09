"""Read a .safetensors file's header (a small JSON block at the start) to tell what kind of model it is.

This lets Burrow pick the right recipe (SD 1.5, SDXL, Flux, Chroma, Z-Image) and know whether a file is a
full checkpoint, a diffusion model on its own, or a LoRA, without loading the weights.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

MAX_HEADER = 100 * 1024 * 1024


class SafetensorsError(ValueError):
    pass


def read_header(path: Path) -> dict[str, Any]:
    with open(path, "rb") as f:
        raw = f.read(8)
        if len(raw) != 8:
            raise SafetensorsError("File is too small to be a .safetensors model")
        (n,) = struct.unpack("<Q", raw)
        if n <= 0 or n > MAX_HEADER:
            raise SafetensorsError("Not a .safetensors file")
        data = f.read(n)
    try:
        header = json.loads(data)
    except ValueError as e:
        raise SafetensorsError("Not a .safetensors file") from e
    if not isinstance(header, dict):
        raise SafetensorsError("Not a .safetensors file")
    return header


def _strip(keys: list[str], prefix: str) -> set[str]:
    return {k[len(prefix):] for k in keys if k.startswith(prefix)}


def classify(header: dict[str, Any]) -> dict[str, Any]:
    """Return {"kind": checkpoint|diffusion_model|lora|vae|text_encoder|unknown, "family": ..., "variant": ...}."""
    meta = header.get("__metadata__") or {}
    keys = [k for k in header if k != "__metadata__"]
    ks = set(keys)
    out: dict[str, Any] = {"kind": "unknown", "family": "", "variant": ""}

    # ---- LoRA ----
    if any(("lora_down" in k or "lora_up" in k or ".lora_A." in k or ".lora_B." in k or "lora_unet_" in k
            or ".lokr_" in k or ".hada_" in k) for k in keys[:5000]):
        out["kind"] = "lora"
        if any(("cross_attn" in k or "self_attn" in k) and "blocks" in k and "double_blocks" not in k
               and "transformer_blocks" not in k for k in keys[:5000]):
            out["family"] = "wan"  # a video LoRA (Wan 2.1 / 2.2): used on the Video page, never on pictures
            return out
        base = (meta.get("ss_base_model_version") or meta.get("modelspec.architecture") or "").lower()
        if any(k.startswith("lora_te2_") or "text_encoder_2" in k for k in keys) or "sdxl" in base:
            out["family"] = "sdxl"
        elif "flux" in base or any("double_blocks" in k or "single_blocks" in k or "single_transformer_blocks" in k
                                   for k in keys):
            out["family"] = "flux"
        elif any("noise_refiner" in k or "context_refiner" in k for k in keys) or "lumina" in base or "z_image" in base:
            out["family"] = "zimage"
        elif any(k.startswith("lora_te_") for k in keys) or "sd_v1" in base or "sd1" in base:
            out["family"] = "sd15"
        return out

    # ---- full checkpoints (diffusion model + text encoder + VAE in one file) ----
    unet = _strip(keys, "model.diffusion_model.")
    if unet:
        if any(k.startswith("conditioner.embedders.1.") for k in keys):
            out.update(kind="checkpoint", family="sdxl")
        elif any(k.startswith("cond_stage_model.") for k in keys) and "input_blocks.0.0.weight" in unet:
            out.update(kind="checkpoint", family="sd15")
        elif any(k.startswith("double_blocks.") for k in unet):
            out.update(kind="checkpoint", family="flux",
                       variant="dev" if "guidance_in.in_layer.weight" in unet else "schnell")
        elif "cap_embedder.1.weight" in unet:
            out.update(kind="checkpoint", family=_lumina_family(header, "model.diffusion_model."))
        if out["kind"] == "checkpoint":
            out["has_text_encoder"] = any(k.startswith(("conditioner.", "cond_stage_model.", "text_encoders."))
                                          for k in keys)
            out["has_vae"] = any(k.startswith("first_stage_model.") or k.startswith("vae.") for k in keys)
            if out["family"] in ("flux", "zimage", "chroma") and not out["has_text_encoder"]:
                out["kind"] = "diffusion_model"  # just the diffusion part, wrapped in a checkpoint prefix
            return out

    # ---- video models (Wan 2.2): told apart by the size of their first layer ----
    wan = unet if "patch_embedding.weight" in unet else (ks if "patch_embedding.weight" in ks else None)
    if wan is not None and any("cross_attn" in k for k in wan):
        prefix = "model.diffusion_model." if wan is unet else ""
        shape = (header.get(prefix + "patch_embedding.weight") or {}).get("shape") or []
        dim, in_dim = (shape[0], shape[1]) if len(shape) >= 2 else (0, 0)
        out.update(kind="diffusion_model", family="wan", video=True,
                   variant={36: "i2v", 16: "t2v", 48: "ti2v"}.get(in_dim, ""), width_dim=dim)
        return out

    # ---- diffusion model on its own (Flux, Chroma, Z-Image) ----
    if "double_blocks.0.img_attn.norm.key_norm.scale" in ks or "double_blocks.0.img_attn.norm.key_norm.weight" in ks:
        if any(k.startswith("distilled_guidance_layer.") for k in keys):
            out.update(kind="diffusion_model", family="chroma")
        else:
            out.update(kind="diffusion_model", family="flux",
                       variant="dev" if "guidance_in.in_layer.weight" in ks else "schnell")
        return out
    if "cap_embedder.1.weight" in ks and any(k.startswith("noise_refiner.") for k in keys):
        out.update(kind="diffusion_model", family=_lumina_family(header, ""))
        return out
    if "input_blocks.0.0.weight" in ks:
        has_label = "label_emb.0.0.weight" in ks
        out.update(kind="diffusion_model", family="sdxl" if has_label else "sd15")
        return out

    # ---- helpers ----
    if any(k.startswith(("encoder.down", "decoder.up")) for k in keys) and len(keys) < 400:
        out["kind"] = "vae"
        return out
    if any(k.startswith(("text_model.", "encoder.block.", "model.layers.", "shared.weight")) for k in keys):
        out["kind"] = "text_encoder"
        return out
    return out


def _lumina_family(header: dict[str, Any], prefix: str) -> str:
    """Z-Image and Lumina 2 share a design; Z-Image's text side is Qwen3-4B (2560 wide)."""
    shape = (header.get(prefix + "cap_embedder.1.weight") or {}).get("shape") or []
    return "zimage" if 2560 in shape else "lumina2"


# v0.88: the kind of picture model a GGUF file says it is (ComfyUI-GGUF's names), when its tensors don't tell
GGUF_ARCH_FAMILY = {"flux": "flux", "sdxl": "sdxl", "sd1": "sd15", "lumina2": "zimage", "chroma": "chroma"}


def inspect_gguf(path: Path) -> dict[str, Any]:
    """A GGUF picture model (only the diffusion part: its text encoder and VAE stay separate files)."""
    from . import gguf
    meta, shapes = gguf.tensor_shapes(path)
    out = classify({k: {"shape": v} for k, v in shapes.items()})
    arch = str(meta.get("general.architecture") or "").lower()
    if out["kind"] in ("unknown", "checkpoint"):
        out["kind"] = "diffusion_model"
    if not out.get("family"):
        out["family"] = GGUF_ARCH_FAMILY.get(arch, "")
    out["gguf_arch"] = arch
    return out


def inspect(path: Path) -> dict[str, Any]:
    try:
        if path.suffix.lower() == ".gguf":
            return inspect_gguf(path)
        return classify(read_header(path))
    except (OSError, ValueError):  # SafetensorsError and GGUFError are ValueErrors
        return {"kind": "unknown", "family": "", "variant": ""}
