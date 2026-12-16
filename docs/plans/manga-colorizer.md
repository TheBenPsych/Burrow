# Plan: Manga Colorizer (planned, not built)

Ben's ask (2026-12-15): drop in black-and-white manga pages (one page or a whole chapter folder), and Burrow colors
them with an installable image model. Line art and text stay clean. Reference pictures keep each character's hair, eye
and outfit colors the same on every page. A before/after preview. It is one more tool on top of the installable
image models. **Built in v0.90.0** (backend/burrow/colorize.py, frontend/src/pages/Colorizer.tsx). It is an
engine_jobs Kit with its own FLUX.2 workflow, so the general picture pipeline (blockers 1-4 below) didn't need changing.

## How it would work (user's view)

1. Open the Colorizer (a tool page and a chat ask: "color these manga pages").
2. Drop in one page, several pages, a folder, or a .zip/.cbz. Pages are put in name order (page 2 before page 10).
3. Add color references: a colored cover or character sheet, or pick a saved Burrow character (its portrait is the
   picture reference and its look tags give hair/eye/outfit colors in words).
4. Burrow checks the PC (fit check on the user's own card), colors page 1 first and shows a before/after slider.
   If it looks right, "Color the rest" runs the chapter, one page at a time, with a progress bar and cancel.
5. Results are saved as new gallery pictures next to the originals, and can be downloaded as a folder, .zip/.cbz or
   a PDF (comic.py can already build PDFs).

## Engine choices (checked 2026-12-15)

| Route | What it is | Fits | Notes |
|---|---|---|---|
| **FLUX.2 Klein 9B + manga colorization LoRA** (first pick) | Edit model takes the page + a color reference picture. LoRA `thedeoxen/FLUX.2-klein-9B-manga-colorization-by-reference-LORA` (Apache-2.0), trigger word `mngclranm` | ~6 GB with a Q3 GGUF, 12 GB+ for 1 MP; 24 GB comfortable | Runs in plain ComfyUI (native Klein support + the GGUF add-on we already bundle). Klein 9B weights have BFL's own licence (personal use OK); Klein 4B is Apache-2.0 and a lighter fallback. |
| **SDXL anime model + manga-recolor ControlNet** (fallback for small cards) | ControlNet `SubMaroon/ControlNet-manga-recolor` (MIT, SDXL) takes the grey page as its guide | ~8 GB | Text prompt for colors only (no picture reference unless IP-Adapter is added). Uses the SDXL models people already have. |
| MangaNinja (CVPR 2025), Cobra (2025) | Research models made for reference-based line-art coloring | Heavy, own pipelines | Not plain ComfyUI models: would need their own engine add-on. Watch, don't pick first. |

Keeping line art and text clean: color a smaller copy of the page (about 0.5-1 MP), then on the processor keep the
ORIGINAL page's full-size brightness (the L channel in LAB color) and take only the color from the model's result,
with a small edge-aware filter. Lines, screentone, bubble borders and lettering stay exactly as drawn. This is the
method the open MangaColour project uses, and it is a few lines of numpy/Pillow, no graphics card.

Same colors across pages: one shared reference, fixed seed, same settings for every page of a chapter.

## What blocks it in today's code (and what to change when building)

1. **No FLUX.2 family.** `recipes.json` families are sd15, sdxl, flux (Flux.1), chroma, zimage. Needs a `flux2` family
   (Qwen3 text encoder, FLUX.2 VAE, reference-picture conditioning) in recipes.json + families.py, and lineage.py
   matching so Klein LoRAs are recognised. Check the bundled ComfyUI version (desktop.py and Dockerfile COMFY_VERSION,
   0.46.0 now) has the Klein nodes.
2. **ControlNet is pose-only.** images.py only adds a ControlNet for SDXL pose, and families.py skips it whenever there
   is a start picture. The SDXL route needs a general "guide" (any ControlNet helper, any family that has one,
   allowed together with a start picture).
3. **Start pictures get cropped.** families.py scales a start picture with `crop="center"` to the job size, and
   `images._snap` caps sides at 2048. Manga pages are tall: the colorizer must keep the whole page (fit inside,
   pad or tile) and paste the color back onto the full-size original.
4. **Only one start picture per job.** Picture-reference coloring needs a second input picture (reference latent for
   FLUX.2, or IP-Adapter for SDXL). Today's job params have only init_image / mask_image.
5. **Picture-engine kits are in memory only.** engine_jobs.py jobs vanish if Burrow closes. A 40-page chapter needs
   a job that saves each finished page to disk and can resume where it stopped.
6. **No "keep the original lines" step yet.** The LAB merge above is new CPU code (fits next to lettering.py).

Nothing being built now blocks it. Things that already help:
- engine_jobs.Kit: install, fit check, RAM check, swap the chat model off, one job at a time, cancel. The colorizer
  should be a Kit (like 3D figures) so it gets the VRAM safety for free.
- ComfyUI-GGUF add-on is bundled, so low-VRAM Klein GGUF files can load.
- Characters already keep a portrait and look tags with hair/eye/outfit colors: usable as references.
- FolderCard already picks whole folders in Firefox (webkitdirectory); picture upload allows 30 MB per page.
- Gallery pictures keep their source in params (`lettered_from`); a `colored_from` link gives the before/after pair.
- comic.py makes PDFs; lettering.py finds speech bubbles (can protect bubbles from color bleed).

Keep flexible from now on: don't add more code that assumes "start picture = cropped to the job size", and keep new
picture-engine tools as Kits rather than special cases in images.py.
