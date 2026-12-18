# Idea research log

What Claude looked at before each idea batch, what it found, and what it left out and why. Picks themselves are in
DECISIONS.md. Newest first.

## Batch 20 · Things to fix and add (2026-12-18)
- Bug sweep: called all 694 server routes with fake and real ids on the fake-engine server: no 5xx. Fixed from the
  open to-do list: health.forget_missing on an unplugged drive, avstudio job lists, subs plus-amount card statements.
- New since batch 18 (kombitz roundup Dec 12, comfyui-wiki Dec 5-9): Ideogram 4.6 Dev sentence edits (int8 ~19 GB
  fits 24 GB, gated Hugging Face repo, ComfyUI 0.48+), BiRefNet v2 in ComfyUI core (71-625 MB, ~3 GB VRAM at 1024 px,
  DIS5K for hair and wires, no matting weights yet), FastPAN2 world model (5-20 s, 1248x704, 9.1 GB text encoder +
  16.1 GB caption LLM, VRAM not published), Direct3D-V3 mesh refine (MIT).
- Other apps: LM Studio 0.4.30 (Dec 5; Qwen4 lazy-embedding memory estimates, which Burrow already has in
  gguf.LAZY_TENSORS), Open WebUI 0.13.4 (task boards: like the batch 8 board view No, left out; charts in chat:
  Burrow's pages already do it).
- Left out: SenseNova-Realita streaming avatar (needs 4+ RTX 5090s).

## Batch 18 · Deeper mechanics (2026-12-18)
- Engines checked: llama.cpp 1.0 (Nov 2026: semver, FP8 KV cache, MoE expert cache `--moe-cache-mib`, safer server
  flags). Expert cache vs a tuned `--n-cpu-moe` on one 3090: only 1-5% faster (developersdigest.tech write-up), so
  pitched for stability. FP8 KV not pitched on its own: the 3090 has no FP8 hardware.
- ComfyUI 0.47/0.48 (Dec 2026): Spark Attention (sparse attention, NVIDIA and AMD). No 3090 numbers yet.
- New open models (kombitz roundups Dec 5 and 12): ACE Music V1 Flash (songs to 10 min, 8 GB, community licence free
  under $500k), BEN3 background remover (465 MB, MIT; DINOv3 encoder has Meta's licence), Unlimited-SVG (MIT, slow),
  Ideogram 4.6 Dev (fp8 fits 24 GB, non-commercial; not pitched, text-in-pictures posters were a No),
  Ming-Image layer split (needs 80 GB, skipped), Direct3D-V3 (geometry refine, for the planned Image to 3D tool later).
- Built in v0.95.0 (release D): ComfyUI 0.49.2 (Spark Attention came in 0.48.0, ACE Music V1 Flash nodes in 0.49.0).
  The Spark Attention node's exact name isn't on its docs page, so Burrow looks for it in the engine's node list and
  checks it offers spark-attn. BEN3: only ben3.pth (PyTorch + DINOv3); BEN2 has an official ONNX, BEN3 doesn't yet.
  Unlimited-SVG: x86-64 Linux only. Both marked Blocked in TODO.
- Left out: MiniMax H3 and pi-H3 fast clips (35 s per 5 s clip on a 3090 with INT8) because the H3 licence does
  not allow use in the US, EU, UK or South Korea.
- Burrow gaps found in the code: no face identity score (faces.py has touch-up only), picture/clip fit is estimated
  (chat has measured fit in llm.py), tool calls aren't grammar-constrained (agent.py), picture/clip batches don't
  resume after a crash (goals do).

## Batch 17 · Ideas from ChatGPT and Gemini (2026-12-18)
- "ChatGPT Astra 6.3" = OpenAI GPT-6.3 Astra (Dec 11, 2026): native audio and video understanding (re-listens,
  rewatches a few seconds at higher frame rate), persistent mode (up to 24 h in Codex/API), better web, video, 3D.
- ChatGPT app (Dec 2026): Chat and Work merged, dots (always-on assistants with notes, triggers, custom rules,
  auto-review, browser with Take over), composer predictions, Skydive on Mac.
- "Gemini Neon" = Google Gemini 4 Neon (Nov 18, 2026): thinking levels, fewer redundant file reads and fewer
  fabricated claims in long agent runs, 1M context.
- Gemini app: Task mode (work panel, add instructions mid-run, schedules, approvals, Take over), computer use on
  macOS, GIF generation, 60 voices, Personal Intelligence, Wallet.
- Left out (built already or a past No): thinking levels, GIF maker, voices/voice mode, scheduled automations,
  screen guides, next-message suggestions, wallet/tax/health features.
