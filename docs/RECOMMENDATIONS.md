# Updating the recommended setups

`backend/burrow/recommendations.json` is the list behind **Recommended setups**. Every Burrow fetches it from GitHub
`main` once a day (`/repos/TheBenPsych/Burrow/contents/backend/burrow/recommendations.json`), so **merging a change
to this file updates every install without an app release**. A fetched copy is only used if it passes
`recommend.validate()`, has `"schema": 1`, and its `revision` is not lower than the copy built into the app.

## To change a pick
1. Check the model on its real page (Hugging Face repo file list, or the Civitai model page): exact repo name, quant
   labels present, file sizes, licence, and that the picture model's type is one Burrow runs (`families` in
   `recipes.json`: sd15, sdxl, flux, chroma, zimage).
2. Edit `models` (add an entry) and point the right `setups` at it. **Raise `revision` by 1** and set `updated`.
3. Run `pytest -q backend/tests/test_recommend.py`. It checks the file, that every project has a setup on every
   tier, and that every pick fits its tier's VRAM.
4. Merge to main. Users with an older pick installed see "Better models are now recommended".

## Fields
- `models.<key>`: `role` chat | image | lora | video; `source` hf | civitai | soon (soon = shown, not installable).
  Chat: `repo`, `quants` (first one present is downloaded), `size_gb`, optional `kv_kb_per_token` (KV cache per token,
  for the fit estimate). Image (hf): `repo` + `path` or `match` (substring of the file name), `family`, `kind`.
  Image (civitai): `civitai_model` (newest version is downloaded), `family`. `vram_gb` = VRAM needed to run.
  `fallbacks`: other model keys to try if this one is gone. `uncensored`, `why` (one plain sentence), `link`.
  Chat extras (v0.48.0): `gpu_gb` = what goes on the graphics card when part of the download stays on the disk
  (Qwen4's n-gram table; `size_gb` is then the download size), `vision: true` = download the picture reader too,
  `experts` + `layers` = a mixture-of-experts model whose experts may sit in RAM (counted as "tight", not too big).
- `tiers`: card sizes; Burrow picks the largest tier whose `min_gb` the card reaches.
- `projects`: kinds of project, in display order; `default: true` marks "Start here".
- `setups`: one per project + tier + variant (`standard` / `uncensored`; a missing uncensored setup falls back to
  standard). `mode`: swap | together | chat_only | image_only | video_only. `picks`: `{slot, model}` with slots chat,
  image, lora (+ `strength`), video_fast, video_quality. `chat`: ctx, temperature, top_p, min_p (applied on install
  when the user leaves "Also use the recommended chat settings" ticked). `image`: style hints. `summary`, `tips`.

## Sources used for revision 1 (2026-11-29)
Hugging Face model pages for each repo listed (quant names and sizes checked), Civitai pages 1277670 (JANKU v7.777),
827184 (WAI-illustrious v17), 133005 (Juggernaut XL Ragnarok), 575395 (Big Lust v1.6), and late-2026 round-ups:
localllm.in "Best Local LLMs for 24GB VRAM" (Nov 25 2026), watsonout.com "Best Uncensored LLMs That Are Still Smart"
(Nov 26 2026), vdf.ai "Best Local LLM by VRAM" (Oct 2026), insiderllm.com coding (Aug 2026) and video (Nov 27 2026)
guides. Video timings on an RTX 3090 are estimates (4090 figures + 40-50%) until Stage 5 measures them.

## Revision 3 (2026-12-04): Qwen4

- Qwen4 35B-A3B (Apache-2.0), [HF blog](https://huggingface.co/blog/qwen4),
  [Unsloth guide](https://unsloth.ai/docs/models/qwen4): unsloth/Qwen4-35B-A3B-GGUF UD-IQ4_XS is Unsloth's pick for
  24 GB (20.5 GB on the card, 32.0 GB download; the second file is the n-gram table). Needs llama.cpp with PR #33626
  (b12973 or newer). Now the 24 GB All-rounder and Coding pick. No uncensored version existed yet, so the
  uncensored setups keep Qwen3.8 27B abliterated. Older Burrow versions (before 0.48.0) can't load it.
- Helper: unsloth/Qwen3.5-2B-GGUF (official Qwen3.5 2B). There is no official small Qwen3.8 or Qwen4.

## Revision 6 (2026-12-04): uncensored Qwen4

Checked on Hugging Face the day Qwen4 came out (dozens of uncensored versions appeared within hours). Sizes on the
card were read from each file's GGUF header (everything except `per_layer_token_embd`, the n-gram table).

| Repo | Method / evidence | On the card | Verdict |
|---|---|---|---|
| OpenUncensored/Qwen4-35B-A3B-Uncensored (+ -GGUF) | directional ablation, 100 held-out prompts, two judges: 1-2 refusals (stock 97), MMLU 71.3% vs 70.0%; GGUF tested on llama.cpp b12973 | Q4_K_M 20.4 GiB | Best evidence. Picked |
| bartowski/OpenUncensored_Qwen4-35B-A3B-Uncensored-GGUF | bartowski imatrix quants of the above (b12969), mmproj included | IQ4_XS 19.3 GiB | **Main pick** (`qwen4-35b-unc`) |
| synthetic0x/Qwen4-35B-A3B-Heretic-GGUF | Heretic-style Pareto ablation, published benchmarks, mmproj + MTP | IQ4_XS 18.2 GiB | Alternative (`qwen4-35b-heretic`) |
| kitaniai/Qwen4-35B-A3B-Uncensored-GGUF (the Reddit post) | Heretic 2.1.0; still matched refusal words on 27 of 48 prompts; one Q4_K_M only | 20.5 GiB | Not picked: refuses too often |
| AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF | no published refusal numbers checked | AD-IQ4_XS 21.1 GiB | Not picked: bigger on the card |
| orcarouter/Qwen4-35B-A3B-abliterated-GGUF | gated (needs a login) | - | Not picked |
| Abiray/...-abliterated-i1-GGUF | another quant of OpenUncensored | IQ4_XS 18.1 GiB | Not needed |

24 GB uncensored All-rounder and Story now pick `qwen4-35b-unc` (fallbacks: the maker's own Q4_K_M, then Qwen3.8 27B
abliterated). New `chat_alternatives` field on a setup (v0.55.0+; older versions ignore it) lists other chat models,
shown under "Other strong picks" with a Get button (`POST /api/recommendations/models/{key}/get`). To swap in a better
uncensored Qwen4 later, edit `models.qwen4-35b-unc` and raise `revision`: every Burrow picks it up within a day.


## Revision 7 (2026-12-05): quick INT8 version of Z-Image Turbo

`zimage-turbo-int8` is Comfy-Org's own `z_image_turbo_int8_convrot.safetensors` (6.2 GB, same repo as the full
file). It loads with the normal loader in ComfyUI 0.27 and newer. Listed under "Other strong picks" next to the full
version on the 16 GB and 24 GB picture setups; the full version stays the main pick. Speed gain not measured on a
real card yet: community reports put INT8 ahead of fp8 on RTX 30-series. Wan 2.2 INT8 files exist only from
community repos (obsxrver, Winnougan) and are not listed until one is tested.

## Revision 8 (2026-12-05): no graphics card, lighter picture pick

- New chat model `qwen35-4b` (unsloth/Qwen3.5-4B-GGUF, Q4_K_M 2.74 GB). No setup in this file points at it: Burrow
  v0.75.2 and newer add a "No graphics card" tier in memory (`recommend.plus_no_card`) from the smallest card's
  chat-only setups, so older versions that read the same file see no change.
- `zimage-turbo-int8` is now also an alternative on the 12 GB `realistic` and `pictures` setups.

## Revision 9 (2026-12-09): picks that use normal RAM too
- New top-level list `ram_picks`: `{tier, variant, model}`. Each model must be an expert (MoE) chat model with
  `experts`, `layers`, `gpu_gb` and `kv_kb_per_token`; optional `speed` text. Burrow shows them under "Uses your
  graphics card and RAM together" on Models → Get chat models and on Recommended setups, with how much goes in RAM
  (recommend.ram_plan: estimate at 32K memory, q8 KV, keeping 8 GB of RAM for Windows and the browser).
- 24 GB: Qwen4 35B-A3B at Q6 (unsloth UD-Q6_K_XL, 28.4 GiB to place) and the same uncensored build as the main pick
  at Q6_K (29.4 GiB, its word table is Q8_0 = 21.8 GB on the drive) and Q5_K_M (25.9 GiB, table Q5_1 = 15.4 GB).
  Table types checked in bartowski's `layouts/*.tensor-types.txt`. Speeds are estimates from published 3090 runs
  (all experts in RAM ~41 tok/s, about a fifth of layers in RAM ~86 tok/s).
- 16 and 12 GB cards: the normal IQ4_XS Qwen4 picks, with part of their experts in RAM.
- Bigger expert models (gpt-oss-120b, 122B-A10B) need 64 GB+ of RAM, so none are listed for 32 GB PCs.

## Revision 11 (2026-12-09): pixel-art add-ons for the Pixel Designer
- New LoRA entries (not in any setup): `pixel-ill` (Detailed Pixel Art for Illustrious, Civitai 1130279, trigger words
  come from Civitai) with fallback `pixel-xl` (nerijs/pixel-art-xl for regular SDXL, matched by name). designer.py
  suggests the one for the picture model's family tree (PIXEL_LORAS) and downloads it through recommend.get_model.

## Revision 10 (2026-12-09): no fixed card sizes in the text
- Ben's rule: picks, labels and estimates come from the user's own hardware. `why` texts no longer name a card or a
  memory size ("fits 24 GB", "about 19 GB on the graphics card", "on an RTX 3090"); the app shows `card_gb`
  (recommend._card_gb) and, for RAM picks, card + RAM GB and a speed note from recommend.ram_plan. `speed` fields removed.
- Gemma 4 `kv_kb_per_token`: 12B 64, 31B 150 (5:1 sliding-window layers; only the global layers grow with the chat).
