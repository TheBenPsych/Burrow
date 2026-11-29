# Roadmap

The end goal: **an all-in-one, uncensored story writer and image generator that remembers your characters**,
tuned to run smoothly on one RTX 3090 (24 GB) PC.

| Stage | What you get | Status |
| --- | --- | --- |
| 1 | App shell, chat with history and characters, model download manager, basic freeze protection, one-click updates and shut down | ✅ Done (v0.2.0) |
| 2 | Image generation (SDXL / Illustrious / Flux-type), image-to-image, LoRA loading with strength sliders, Civitai downloads | ⏭ Next |
| 3 | Full VRAM manager: automatic swapping between chat and image models, warnings, never freeze | Planned |
| 4 | Story mode: the chat model makes pictures mid-story with consistent characters (saved looks, reference images, LoRAs) | Planned |
| 5 | Video generation (text-to-video, image-to-video) with models that fit 24 GB | Planned |
| 6 | Simple LoRA training tab for consistent characters | Planned |
| 7 | Polish: themes, settings (one-click updates already shipped early in v0.2.0) | Planned |

## Stage 2 plan (next)
- Add a hidden ComfyUI container driven by Burrow's own workflow templates (no node graphs, ever).
- Images page: prompt, negative prompt, size presets, steps, seed, and an "Advanced" drawer.
- Model manager gets an **Image models** tab (Hugging Face + Civitai), including LoRAs.
- LoRA stack with a strength slider per LoRA.
- Gallery of everything you've made.

## Ideas parked for later
- Voice: read replies aloud, talk instead of type.
- Use Burrow from your phone on your home Wi-Fi.
- Lorebook / world info for long stories.
