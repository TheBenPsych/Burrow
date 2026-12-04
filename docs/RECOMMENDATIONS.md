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
