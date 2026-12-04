"""Model "family trees": which LoRAs really work on which image models.

The SDXL family is really three family trees that share a file format but not their insides:
  - Illustrious / NoobAI (anime: JANKU, WAI; NoobAI grew out of Illustrious)
  - Pony (anime / furry, its own retrain)
  - regular SDXL (the original base and the realistic models built on it: Juggernaut, Big Lust ...)
A LoRA made on one tree loads fine on another, but its effect is weak or garbled there. A character's trained look
works best on the exact model it was trained on, nearly as well on others from the same tree, and badly on the rest.

Other families (SD 1.5, Flux, Chroma, Z-Image) are their own tree, and a LoRA from another family can't be used at all.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import config, db, families

LABELS = {"illustrious": "Illustrious / NoobAI", "pony": "Pony", "sdxl": "regular SDXL"}

# Civitai "base model" names -> tree
BASE_NAMES = {"illustrious": "illustrious", "noobai": "illustrious", "noob": "illustrious", "pony": "pony",
              "pony v7": "pony", "sdxl 1.0": "sdxl", "sdxl 0.9": "sdxl", "sdxl lightning": "sdxl",
              "sdxl turbo": "sdxl", "sdxl hyper": "sdxl"}
ILLUSTRIOUS_WORDS = re.compile(r"illustrious|noob|janku|\bwai\b|wai[-_ ]|il[-_ ]?xl", re.I)
PONY_WORDS = re.compile(r"pony|pdxl|score_9|autismmix|autism[-_ ]?mix", re.I)
# v-prediction models (most NoobAI-based ones and their merges) need a different sampling setting, or they draw grey mush
VPRED_WORDS = re.compile(r"v[-_ ]?pred|vprediction|v[-_ ]?parameterization", re.I)
SDXL_WORDS = re.compile(r"juggernaut|lust|realvis|epicrealism|cyberrealistic|dreamshaper|sdxl[-_ ]?base|"
                        r"sd_xl_base|zavychroma|realistic", re.I)

# a family -> the Civitai "base model" names whose LoRAs fit it (the LoRA finder searches these)
CIVITAI_BASES = {"illustrious": "Illustrious,NoobAI", "pony": "Pony", "sdxl": "SDXL 1.0", "sd15": "SD 1.5",
                 "flux": "Flux.1 D,Flux.1 S", "chroma": "Chroma", "zimage": "ZImageTurbo"}


def tree_from_base(base_model: str) -> str:
    """Civitai's base model name ("Illustrious", "Pony", "Flux.1 D") -> family tree ("" when unknown)."""
    b = (base_model or "").strip().lower()
    if b in BASE_NAMES:
        return BASE_NAMES[b]
    return families.family_for_base_model(base_model) if families.family_for_base_model(base_model) != "sdxl" else ""


# v0.53.0 the base model of each family: a look trained on it works about equally well on every model of the family
FAMILY_BASES = {
    "illustrious": {"name": "Illustrious XL", "civitai_model": 1252206, "size_gb": 6.5},
    "pony": {"name": "Pony Diffusion V6 XL", "civitai_model": 257749, "size_gb": 6.5},
}
BASE_WORDS = re.compile(r"^(illustrious[-_ ]?xl|noobai[-_ ]?xl|pony[-_ ]?diffusion[-_ ]?v6|sd[-_ ]?xl[-_ ]?base|"
                        r"stable[-_ ]?diffusion[-_ ]?xl[-_ ]?base)", re.I)


def is_family_base(m: dict[str, Any]) -> bool:
    meta = m.get("meta") or {}
    if any(meta.get("civitai_model") == b["civitai_model"] for b in FAMILY_BASES.values()):
        return True
    return bool(BASE_WORDS.search(str(m.get("name") or "")) or BASE_WORDS.search(str((m.get("files") or [""])[0])))


FIT_LABELS = {"exact": "Made on this model", "good": "Same family: works well",
              "weak": "Different family: works weakly", "no": "Can't be used with this model",
              "unknown": "Family unknown"}


def tree_from_words(text: str) -> str:
    if ILLUSTRIOUS_WORDS.search(text or ""):
        return "illustrious"
    if PONY_WORDS.search(text or ""):
        return "pony"
    if SDXL_WORDS.search(text or ""):
        return "sdxl"
    return ""


def _lora_base_file(m: dict[str, Any]) -> str:
    """The checkpoint file name a kohya-trained LoRA was made on (kept in its own header), or ""."""
    try:
        from .safetensors_info import read_header
        path = config.kind_dir(m["kind"]) / m["files"][0]
        if not Path(path).exists():
            return ""
        meta = read_header(path).get("__metadata__") or {}
        return str(meta.get("ss_sd_model_name") or meta.get("modelspec.title") or "")
    except Exception:  # noqa: BLE001 - an odd file just means "unknown"
        return ""


def trained_base(lora: dict[str, Any]) -> dict[str, Any] | None:
    """The installed image model a LoRA was trained on (Burrow's own trained looks remember it)."""
    meta = lora.get("meta") or {}
    if meta.get("base_model_id"):
        m = db.get_model(meta["base_model_id"])
        if m:
            return m
    if meta.get("source") == "trained" and meta.get("base_model"):  # looks trained before v0.51 kept only the name
        for m in db.list_models():
            if m["kind"] in ("checkpoint", "diffusion_model") and m["name"] == meta["base_model"]:
                return m
    return None


def tree(m: dict[str, Any] | None) -> str:
    """Which family tree an image model or LoRA belongs to: illustrious, pony, sdxl, or the family itself for
    non-SDXL models ("" = can't tell)."""
    if not m:
        return ""
    meta = m.get("meta") or {}
    fam = meta.get("family", "")
    if fam and fam != "sdxl":
        return fam
    if meta.get("tree"):
        return "" if meta["tree"] == "?" else str(meta["tree"])
    if m["kind"] == "lora":
        base = trained_base(m)
        if base:
            return tree(base)
    bm = str(meta.get("base_model") or "").strip().lower()
    if bm in BASE_NAMES:
        return BASE_NAMES[bm]
    words = " ".join(str(x) for x in (m.get("name"), *(m.get("files") or []), meta.get("version_name"), bm) if x)
    t = tree_from_words(words)
    if not t and m["kind"] == "lora" and fam == "sdxl" and m.get("id"):
        # last try: the checkpoint name kept inside the LoRA file; remembered, so the file is read only once
        t = tree_from_words(_lora_base_file(m))
        try:
            db.update_model_meta(m["id"], {**meta, "tree": t or "?"})
        except Exception:  # noqa: BLE001
            pass
    return t


def label(t: str) -> str:
    if t in LABELS:
        return LABELS[t]
    info = families.family_info(t)
    return info["label"] if info else ""


def fit(lora: dict[str, Any], model: dict[str, Any]) -> str:
    """How well a LoRA works on an image model: exact | good | weak | no | unknown."""
    lf = (lora.get("meta") or {}).get("family", "")
    mf = (model.get("meta") or {}).get("family", "")
    if lf and mf and lf != mf:
        return "no"
    base = trained_base(lora)
    if base and base["id"] == model["id"]:
        return "exact"
    lt, mt = tree(lora), tree(model)
    if not lt or not mt:
        return "unknown"
    return "good" if lt == mt else "weak"


def usable(level: str) -> bool:
    return level in ("exact", "good", "unknown")


def note(lora: dict[str, Any], model: dict[str, Any], level: str | None = None) -> str:
    """A one-line plain-words warning, or "" when the LoRA fits."""
    level = level or fit(lora, model)
    if level == "no":
        return (f"{lora['name']} was left out: it's made for {label(tree(lora)) or 'another kind of'} models and "
                f"can't be used with {model['name']}.")
    if level == "weak":
        return (f"{lora['name']} was made for {label(tree(lora))} models and {model['name']} is {label(tree(model))}, "
                "so it only works weakly here.")
    return ""


def best_model_for(loras: list[dict[str, Any]], models: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The installed image model that fits the most of these LoRAs (trained-on model first), or None."""
    if not loras or not models:
        return None
    rank = {"exact": 3, "good": 2, "unknown": 0, "weak": -1, "no": -5}

    def score(m: dict[str, Any]) -> tuple[int, float]:
        return sum(rank[fit(lo, m)] for lo in loras), m.get("installed_at") or 0

    best = max(models, key=score)
    return best if score(best)[0] > 0 else None


def is_vpred(m: dict[str, Any] | None) -> bool:
    """A v-prediction SDXL model. Found from its name, its Civitai version name, or the "v_pred" marker inside the
    file (read once and remembered as meta.vpred)."""
    if not m or m.get("kind") != "checkpoint":
        return False
    meta = m.get("meta") or {}
    if "vpred" in meta:
        return bool(meta["vpred"])
    text = " ".join(str(x) for x in (m.get("name"), (m.get("files") or [""])[0], meta.get("version_name"),
                                         meta.get("civitai_version_name")) if x)
    found = bool(VPRED_WORDS.search(text))
    if not found:
        try:
            from .safetensors_info import read_header
            path = config.kind_dir(m["kind"]) / m["files"][0]
            if Path(path).exists():
                h = read_header(path)
                found = "v_pred" in h or str((h.get("__metadata__") or {}).get("modelspec.prediction_type", "")
                                             ).startswith("v")
        except Exception:  # noqa: BLE001 - an odd file just means "no"
            found = False
    try:
        cur = db.get_model(m["id"]) if m.get("id") else None
        if cur:
            db.update_model_meta(m["id"], {**(cur.get("meta") or {}), "vpred": found})
    except Exception:  # noqa: BLE001 - remembering is only a speed-up
        pass
    return found

