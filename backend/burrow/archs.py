"""v0.83.6: which kinds of model ("architectures") Burrow's chat engine can run.

A GGUF file names its kind in its header (general.architecture). Hugging Face also shows it for a whole repo. Some
repos are built for a different program (for example "strata-ple" files, made for the separate Strata engine): they
are GGUF files, so they show up in searches, but llama.cpp stops with "unknown model architecture". Burrow now checks
the kind before you download or load, instead of failing after a 20 GB download.

KNOWN is llama.cpp's own list (src/llama-arch.cpp, LLM_ARCH_NAMES) at the engine build Burrow ships. When
desktop.LLAMA_BUILD moves, refresh it (a test checks that the two builds match):
    curl -s https://raw.githubusercontent.com/ggml-org/llama.cpp/<build>/src/llama-arch.cpp
and copy the quoted names out of LLM_ARCH_NAMES.
"""
from __future__ import annotations

from typing import Any

BUILD = "b12973"

KNOWN = frozenset({
    "clip", "llama", "llama4", "deci", "falcon", "grok", "gpt2", "gptj", "gptneox", "mpt", "baichuan", "starcoder",
    "refact", "bert", "modern-bert", "nomic-bert", "nomic-bert-moe", "neo-bert", "jina-bert-v2", "jina-bert-v3",
    "eurobert", "bloom", "stablelm", "qwen", "qwen2", "qwen2moe", "qwen2vl", "sensenova_u1", "qwen3", "flint",
    "qwen3moe", "clover_moe", "qwen3next", "qwen3vl", "qwen3vlmoe", "qwen35", "qwen35moe", "clef", "clef-omni",
    "vllm-decision2", "qwen4exp", "phi2", "phi3", "phimoe", "plamo", "plamo2", "plamo3", "codeshell", "orion",
    "internlm2", "minicpm", "minicpm3", "gemma", "gemma2", "gemma3", "gemma3n", "gemma4", "gemma4-assistant",
    "gemma-embedding", "gemma-embedding2", "starcoder2", "mamba", "mamba2", "maple", "jamba", "falcon-h1", "xverse",
    "command-r", "cohere2", "cohere2moe", "dbrx", "olmo", "olmo2", "olmoe", "muse-glimmer", "muse-spark", "openelm",
    "arctic", "deepseek", "deepseek2", "deepseek2-ocr", "deepseek32", "deepseek4", "deepseek41", "xing4_0",
    "chatglm", "glm4", "glm4moe", "glm-dsa", "bitnet", "t5", "t5encoder", "jais", "jais2", "nemotron", "nemotron_h",
    "nemotron_h_moe", "metis16", "exaone", "exaone4", "exaone-moe", "rwkv6", "rwkv6qwen2", "rwkv7", "arwkv7",
    "granite", "granitemoe", "granitehybrid", "graniteswitch", "granite_swa", "chameleon", "wavtokenizer-dec", "plm",
    "bailingmoe", "bailingmoe2", "bailingmoe3", "dots1", "dots3note", "arcee", "afmoe", "minicpm5_moe", "laguna",
    "ernie4_5", "ernie4_5-moe", "hunyuan-moe", "hunyuan-dense", "hunyuan_vl", "hy_v3", "hy_v4", "hy_v4_flash",
    "smollm3", "gpt-oss", "lfm2", "lfm2moe", "lfm3", "zaya1", "dream", "smallthinker", "llada", "llada-moe",
    "seed_oss", "grovemoe", "apertus", "minimax-01", "hrm_text", "limite", "minimax-m2", "minimax-m3", "cogvlm",
    "rnd1", "pangu-embedded", "mistral3", "eagle3", "dflash", "mistral4", "mistral-large4", "paddleocr", "mimo2",
    "step35", "spark2_5", "llama-embed", "maincoder", "maion-coder", "kimi-linear", "kimi-k3", "kimi-k31", "raon1",
    "glm5-next", "talkie", "mellum", "nanbeige", "qwen3tts", "pockettts", "moshi", "zonos3", "kokoro", "tiny-voca",
    "k2-horizon", "beam", "ergo", "kolibri1", "ricursive", "inkling2", "inkling2_loop", "domynedge",
})

LEARNED_KEY = "unsupported_archs"  # kinds the engine refused on this PC (in case this list is out of date)


def learned() -> set[str]:
    from . import db
    return set(db.get_setting(LEARNED_KEY, []) or [])


def learn(arch: str) -> None:
    """The engine said "unknown model architecture": remember the kind, so search and the model list mark it."""
    if not arch:
        return
    from . import db
    db.set_setting(LEARNED_KEY, sorted(learned() | {arch}))


def runs(arch: str | None) -> bool | None:
    """True: the engine runs this kind. False: it can't. None: not known (no kind in the header)."""
    if not arch:
        return None
    arch = arch.strip().lower()
    if arch in learned():
        return False
    return arch in KNOWN


def why_not(arch: str) -> str:
    return (f"It's a \"{arch}\" model, built for a different program with its own engine, not for llama.cpp (the "
            "engine Burrow uses). Pick another download of the same model: most GGUF repos work.")


def arch_from_tail(tail: str) -> str:
    """The kind named in llama.cpp's "unknown model architecture: 'x'" line."""
    import re
    m = re.search(r"unknown model architecture:\s*'([^']+)'", tail or "", re.I)
    return m.group(1) if m else ""


def mark(item: dict[str, Any], arch: str | None) -> None:
    """Add arch / unsupported / unsupported_text to a search result, file choice or installed model."""
    if arch:
        item["arch"] = arch
    if runs(arch) is False:
        item["unsupported"] = True
        item["unsupported_text"] = why_not(arch or "")
