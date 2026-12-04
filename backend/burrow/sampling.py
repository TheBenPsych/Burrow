"""How the chat model picks its words: each model's recommended settings, and "stop repeating phrases".

Every model family is trained and tuned with its own sampling settings (Qwen wants top-k 20, Gemma a temperature of
1.0 with top-k 64, and so on). Using one set for every model makes some of them ramble and others go flat, which is
the main reason the same model can feel better in LM Studio. Burrow now uses, in this order:

1. what the model file itself says (`general.sampling.*` written by the people who made the GGUF),
2. the makers' published settings for the well-known families below,
3. Burrow's standard settings (good for story fine-tunes, which mostly expect min-p sampling).

A chat's own Creativity setting, or "My own setting" in Settings, always wins over all of that.
"""

from __future__ import annotations

import re
from typing import Any

# Burrow's settings for models it doesn't recognise (most story fine-tunes are tuned for exactly this).
STANDARD = {"temperature": 0.8, "top_p": 0.95, "min_p": 0.05, "top_k": 0}

# Story and character chats never go below this temperature, so a model tuned for coding doesn't write flat scenes.
STORY_MIN_TEMP = 0.7

# The makers' published settings (model cards / generation_config.json), checked 2026-12. `think` = with the
# thinking step on, `plain` = with it off; families without that difference use one set for both.
FAMILIES: list[dict[str, Any]] = [
    # v0.48.0 Qwen4 (model card, 2026-12-04): hotter with thinking on; a presence penalty stops loops with it off.
    {"name": "Qwen4", "match": r"qwen[-_ ]?4(?![0-9])",
     "think": {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.0},
     "plain": {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0, "presence_penalty": 1.5}},
    {"name": "Qwen", "match": r"qwen|qwq",
     "think": {"temperature": 0.6, "top_p": 0.95, "top_k": 20, "min_p": 0.0},
     "plain": {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0}},
    {"name": "Gemma", "match": r"gemma",
     "both": {"temperature": 1.0, "top_p": 0.95, "top_k": 64, "min_p": 0.0}},
    {"name": "gpt-oss", "match": r"gpt[-_ ]?oss",
     "both": {"temperature": 1.0, "top_p": 1.0, "top_k": 0, "min_p": 0.0}},
    {"name": "GLM", "match": r"\bglm",
     "both": {"temperature": 1.0, "top_p": 0.95, "top_k": 0, "min_p": 0.0}},
    {"name": "DeepSeek", "match": r"deepseek",
     "both": {"temperature": 0.6, "top_p": 0.95, "top_k": 0, "min_p": 0.0}},
    {"name": "Magistral", "match": r"magistral",
     "both": {"temperature": 0.7, "top_p": 0.95, "top_k": 0, "min_p": 0.0}},
    {"name": "Mistral", "match": r"mistral|devstral|ministral",
     "both": {"temperature": 0.15, "top_p": 1.0, "top_k": 0, "min_p": 0.0}},
    {"name": "Llama", "match": r"llama[-_ ]?[34]|meta[-_ ]llama",
     "both": {"temperature": 0.6, "top_p": 0.9, "top_k": 0, "min_p": 0.0}},
]

# Fine-tunes trained for stories and role-play usually keep the base model's name ("Qwen3-27B-Storyweaver"), but
# their makers tune them for Burrow's standard min-p settings. Words like these in the name mean "use standard".
STORY_TUNE = re.compile(r"(?<![a-z])e?rp(?![a-z])|roleplay|role-play|story|stheno|cydonia|magnum|euryale|lumimaid|rocinante|unslop|"
                        r"behemoth|nemomix|celeste|mythomax|fimbulvetr|kunoichi|nsfw|lewd|drummer|thedrummer|"
                        r"sao10k|anubis|valkyrie|skyfall|gutenberg|writer|creative", re.I)

_FILE_KEYS = {"temp": "temperature", "top_p": "top_p", "top_k": "top_k", "min_p": "min_p",
              "penalty_repeat": "repeat_penalty"}

# "Stop repeating phrases": llama.cpp's DRY sampler, with the strength most story writers settle on.
NO_REPEAT = {"dry_multiplier": 0.8, "dry_base": 1.75, "dry_allowed_length": 2, "dry_penalty_last_n": 4096,
             # The usual breakers plus < and >, so Burrow's own tags (<picture who="...">) are never penalised.
             "dry_sequence_breakers": ["\n", ":", "\"", "*", "<", ">"]}


def recommended(model_name: str, info: dict[str, Any], think: bool) -> dict[str, Any]:
    """The settings to use for this model, plus where they came from (shown in Settings)."""
    file_vals = {_FILE_KEYS[k]: v for k, v in (info.get("sampling") or {}).items() if k in _FILE_KEYS}
    if file_vals.get("temperature") is not None:
        return {**STANDARD, **file_vals,
                "source": "file", "family": "", "label": "the model file's own settings"}
    names = " ".join(str(x) for x in (model_name, info.get("name"), info.get("basename"), info.get("finetune")) if x)
    if STORY_TUNE.search(names):
        return {**STANDARD, "source": "standard", "family": "",
                "label": "Burrow's standard story settings (this looks like a story fine-tune)"}
    arch = str(info.get("architecture") or "")
    for fam in FAMILIES:
        if re.search(fam["match"], names, re.I) or re.search(fam["match"], arch, re.I):
            vals = fam.get("both") or fam["think" if think else "plain"]
            return {**vals, "source": "family", "family": fam["name"],
                    "label": f"{fam['name']}'s recommended settings"}
    return {**STANDARD, "source": "standard", "family": "", "label": "Burrow's standard settings"}


def resolve(*, model_name: str, info: dict[str, Any], think: bool, story: bool, mode: str,
            global_gen: dict[str, Any], chat_gen: dict[str, Any], no_repeat: bool) -> dict[str, Any]:
    """Final sampling settings for one reply.

    mode "model": the model's recommended settings, mode "mine": the Creativity slider in Settings. A chat's own
    Creativity (`chat_gen` with `custom`) beats both. Story chats keep at least STORY_MIN_TEMP unless you set it."""
    out: dict[str, Any] = {}
    custom_temp = chat_gen.get("temperature") if chat_gen.get("custom") else None
    if mode == "mine":
        out.update({k: global_gen[k] for k in ("temperature", "top_p", "min_p") if global_gen.get(k) is not None})
        out["source"], out["label"] = "mine", "your own setting"
    else:
        rec = recommended(model_name, info, think)
        out.update({k: rec[k] for k in ("temperature", "top_p", "min_p", "top_k", "repeat_penalty", "presence_penalty")
                    if k in rec})
        out["source"], out["label"] = rec["source"], rec["label"]
        if story and out.get("temperature", 1) < STORY_MIN_TEMP:
            out["temperature"] = STORY_MIN_TEMP
            out["label"] += f" (warmed up to {STORY_MIN_TEMP} for stories)"
    if custom_temp is not None:
        out["temperature"] = float(custom_temp)
        out["source"], out["label"] = "chat", "this chat's own setting"
    if no_repeat:
        out["extra"] = dict(NO_REPEAT)
    return out


def old_chat_custom(chat_gen: dict[str, Any]) -> dict[str, Any]:
    """Chats saved before v0.11.0 always stored temperature 0.8 when their settings were saved, even untouched.
    Treat exactly 0.8 as "not set" and anything else as the chat's own choice."""
    if "custom" in chat_gen or chat_gen.get("temperature") is None:
        return chat_gen
    return {**chat_gen, "custom": abs(float(chat_gen["temperature"]) - 0.8) > 1e-6}
