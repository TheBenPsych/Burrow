# Changelog

All notable changes to Burrow. Newest first.

## [0.2.1] – 2026-11-29

### Fixed
- The model download list no longer shows small helper files (vision projectors, imatrix and draft files)
  as if they were the model, and never marks them ⭐ best pick.

## [0.2.0] – 2026-11-29

### Added
- **Update button.** Burrow checks GitHub for new versions (on start and every hour) and shows
  "Update to x.y.z" at the bottom of the sidebar. One click shows what's new, downloads it and rebuilds Burrow,
  then the page reloads by itself. If an update fails, Burrow keeps running the version you had.
- **Shut down button** at the bottom of the sidebar: unloads the AI, frees your GPU and turns Burrow off.
- Settings → Updates: check now, update now, and the details if an update failed.
- `Rebuild Burrow.bat` for emergencies.

### Changed
- `Start Burrow.bat` now just starts your installed Burrow (fast), and only builds it the first time.
- `Stop Burrow.bat` stops Burrow without removing it.

## [0.1.2] – 2026-11-29

### Fixed
- Long replies no longer get cut off so easily: the default reply length is now 4096 tokens (was 1024, and
  "thinking" models used part of that for their thoughts).

### Added
- **Continue ▸** button when a reply hits the length limit, plus a "keep writing" button on the latest reply.
  The continuation is added to the same message.
- Storyteller is now first on the new-chat screen, marked "Best for stories".

## [0.1.1] – 2026-11-29

### Changed
- Much faster model downloads: big files now download in 8 pieces at once (like a download manager), with
  automatic retries. Cancelled downloads still resume where they left off.

## [0.1.0] – 2026-11-29 · Stage 1: chat + model manager

### Added
- App shell: sidebar with Chat, Characters, Models, Settings (Images, Video and LoRA training marked "Soon"),
  and a live GPU memory bar showing what Burrow and other apps are using.
- Chat with streaming replies, Stop, edit and resend, retry, delete, copy, collapsible "thought process" for
  thinking models, per-chat instructions, creativity and reply length. Chats are saved and auto-named.
- Characters: create, edit and delete personalities with a picture, instructions and a first message.
  Comes with "Helpful Assistant" and "Storyteller".
- Model manager: search Hugging Face GGUF models (trending, most downloaded, liked, new) with quick filters,
  see every file's size, estimated VRAM and a fits / tight / too big badge, a ⭐ best pick, and 🖼 for files that
  leave room for an image model. One-click downloads with progress, cancel and resume, split-file support,
  disk-space check, update check, delete, and pick-up of `.gguf` files copied in by hand.
- Freeze protection: one chat model at a time, VRAM estimate from the model's own metadata before loading,
  refuses loads that won't fit (offers a smaller memory size or "partly on CPU" instead), and keeps 1.5 GB free.
- Settings: optional Hugging Face token for gated models, default memory size and creativity.
- One-double-click `Start Burrow.bat`, `Stop Burrow.bat` and `Burrow Logs.bat`.
- Docker image built on llama.cpp's official CUDA 12 server image (build b12843).
