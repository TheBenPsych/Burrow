# Plan: Image to 3D tool (built in v0.99.0: TRELLIS.2 or Hunyuan3D 2.1, detail pass, 3MF; see shape3d.py)

Ben asked on 2026-12-15: drop in a picture (for example an anime character), an installable picture-to-3D model
turns it into a 3D model, preview it, and export STL or 3MF for a 3D printer. 3D models should be one more kind of
installable model, like picture and video models. This file is the plan only.

## What Burrow already has

- **3D page → Figure** (`backend/burrow/figure.py`, v0.40.0, colours from v0.70.0): one picture in, the character is
  cut out, Hunyuan3D 2.1 makes the shape in the picture engine, Burrow paints it from the picture, and saves a GLB
  (spin it around in the page) and an STL scaled to the height you asked for.
- **3D page → Scan real things** (`three.py`): the same with up to four photos (Hunyuan3D 2.0 multi-view).
- **3D printing helper** (`three.py` + `meshkit.py`): checks an STL/OBJ/GLB (size, grams, hours, watertight) and
  repairs it (flat base, height).
- The model files come in as fixed "kits" (`engine_jobs.py`): Burrow downloads the one model it needs, keeps it off
  the picture pages, and runs it with the usual safety steps (chat model moved off the card first, RAM check, one
  job at a time, cancel).

So the job left is mostly: choice of models, a better default model, and 3MF.

## What would block it, and what was done now

| Spot | Problem | Status |
|---|---|---|
| `recommend.py` (recommended setups list read from GitHub) | An older Burrow threw away the whole list if it held a model kind it didn't know, so adding "3d" picks later would have broken recommendations for everyone who hadn't updated | **Fixed in v0.88.2**: unknown kinds and slots are skipped (`drop_future`), test added |
| `figure.py` / `three.py` kits | The 3D model is hard-coded (one repo, one file, one workflow) | Not a blocker. Later: a small table of 3D models, each with its files, memory need and workflow, picked like any other model |
| `engine_jobs.is_kit_file` + `config.KIND_DIRS` | 3D model files are saved as "checkpoint" / "diffusion_model" and hidden from the picture pages | Not a blocker. Keep the folders ComfyUI expects; add a "3D" filter to the Models page that lists them |
| Export | STL only; no 3MF | Not a blocker. A 3MF file is a small ZIP with one XML file, easy to write next to `meshkit.stl` (colour 3MF for multi-colour printers is a later step) |
| Licence | Hunyuan3D's licence doesn't cover the EU, UK or South Korea (Ben's friends may live there) | Use an MIT model (TRELLIS.2) as the default |
| Memory | TRELLIS.2 at full size wants about 24 GB | The kit system already checks fit and swaps models out. Use the INT8 copy on smaller cards, show "Won't fit" from the user's own card |

Nothing built so far blocks the feature.

## Models checked (December 2026)

| Model | Who | Licence | Graphics memory | Colour | Runs in Burrow's picture engine |
|---|---|---|---|---|---|
| **TRELLIS.2** (recommended default) | Microsoft, 4B | MIT | about 24 GB full; INT8 copy (`trellis_2_int8_convrot`) for less (exact need to measure) | Yes, textures | Built into ComfyUI since 2026-08-22 (PR 14718); Burrow ships ComfyUI 0.46.0 (2026-11-18), so the nodes should already be there |
| **Pixal3D** | Tencent ARC Lab + Tsinghua, built on TRELLIS.2 | not confirmed yet | similar to TRELLIS.2 | Yes | Built into ComfyUI with TRELLIS.2 |
| Hunyuan3D 2.1 (used now) | Tencent | Community licence, not EU/UK/South Korea | about 10 GB shape only (texture part 21 GB, not in the engine) | Shape only (Burrow paints it) | Yes, already used |
| Hunyuan3D 2.0 mini | Tencent | same as above | about 6 GB shape | Shape | Possible small-card option |
| TripoSG | VAST | MIT | about 8 GB | Shape only | Needs an add-on: skip |
| SAM 3D Objects | Meta | custom | 32 GB or more | Splats by default | Too big: skip |

Files for TRELLIS.2 (from docs.comfy.org): `Comfy-Org/TRELLIS.2` → `trellis_2_int8_convrot.safetensors`,
`trellis_2_shape_vae_bf16.safetensors`, `trellis_2_texture_vae_bf16.safetensors`, `dino_v3_vit_l.safetensors`;
background removal `Comfy-Org/BiRefNet` → `birefnet.safetensors` (Burrow already has its own cut-out step).

## Build steps, when Ben says go

1. Check the TRELLIS.2 / Pixal3D node names in ComfyUI 0.46.0 and write their workflows (same style as
   `figure_workflow`).
2. Turn the single Figure kit into a small list of 3D models (TRELLIS.2 INT8, TRELLIS.2 full, Pixal3D,
   Hunyuan3D 2.1), each with its memory need, licence line and "Best for you" from the user's own card.
3. Models page: a "3D" filter that lists, installs and deletes them; recommended setups get a "3d" slot.
4. Export: add 3MF (plain, then colour) beside STL and GLB; reuse the print check and repair.
5. Chat: "make a 3D model of this picture" runs it and shows a card with the preview and download buttons.
6. Test on a real graphics card (Ben).
