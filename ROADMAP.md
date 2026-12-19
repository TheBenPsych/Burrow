# Roadmap

The end goal: **an all-in-one, uncensored story writer and image generator that remembers your characters**,
tuned to run smoothly on one RTX 3090 (24 GB) PC.

| Stage | What you get | Status |
| --- | --- | --- |
| 1 | App shell, chat with history and characters, model download manager, basic freeze protection, one-click updates and shut down | ✅ Done (v0.2.0) |
| 2 | Image generation (SDXL / Illustrious / Flux / Chroma / Z-Image), image-to-image, LoRA stacks, Civitai + Hugging Face downloads, Anime style, character looks, model update alerts, **basic automatic swapping** (pulled in early from Stage 3) | ✅ Done (v0.3.0) |
| 3 | Full VRAM manager: smarter swapping (faster swap-back, keep both when they fit, queue-aware), RAM checks, per-model memory history | 🚧 In progress (fast swaps + RAM checks in v0.5.2; chat models fit themselves with 8-bit memory / smaller context in v0.6.1) |
| 4 | Story mode: the chat model makes pictures mid-story with consistent characters (saved looks, reference images, LoRAs) | 🚧 In progress (pictures in any chat, Draw this and saved looks in v0.6.0; looks remembered per chat for AI-made characters in v0.6.4; face touch-up in v0.6.9; known anime / game characters by their exact tag in v0.7.7; two or three people each in their own part of the picture, with their own look, trained look and face touch-up, in v0.7.11; characters made from a picture, with tags read automatically, in v0.7.12; 4 of each chat picture side by side, you pick the one for the story, in v0.7.30; still to come: reference images) |
| 5 | Video generation (text-to-video, image-to-video) with models that fit 24 GB | ✅ Done (v0.8.0, untested on a real GPU until Ben tries it) |
| 6 | Simple LoRA training tab for consistent characters | ✅ Done (v0.7.0) |
| 7 | Polish: settings, more themes (one-click updates shipped early in v0.2.0; the "Hearth" look with six color schemes shipped early in v0.3.2; Burrow's own drawn icons replaced every emoji in v0.5.9; easier-to-read Lexend font and brighter text in v0.6.6; space used and clean up in v0.7.2; safety checks before restarts and a faster gallery in v0.7.5; backups with trained looks in a folder you choose in v0.7.6, from any browser in v0.7.8; Settings in sections with search, Automatic light/dark, reading text size, wide chat, less motion, What's new after updates, the full change list and optional night-time updates in v0.9.0) | ✅ Done (v0.9.0) |
| 8 | Local coding agent: an in-Burrow helper that opens a project folder, edits files, runs commands (you approve each one) and fixes its own errors, like Claude Code but with local models. First big test: build a Minecraft mod end to end | ✅ Done (v0.10.0, first version; untested on the GPU yet) |

## Faster updates (2026-12-19)

| What | Status |
| --- | --- |
| Release train: fixes merge without version numbers, one update bundles everything waiting, 10 quiet minutes after the last fix | ✅ Done |
| Checks about three times faster (tests on every core, quick Windows check on fixes, full Windows build once per release) | ✅ Done |

## Methods check-up (from v1.0.5)

A regular check of how Burrow runs against the best current methods and models (report:
https://claude.ai/artifact/6pjZAZVmvX2LUvBmthrc6r), repeated on the 1st and 15th of each month.

- ✅ v1.0.5: faster picture engine package on RTX cards (timed, rolls back if slower), faster replies retried,
  8-bit chat memory for expert models, small jobs on the second lane, lighter picture picks on 32 GB PCs, the reason
  threads take turns shown in Check project chats.
- Batch 27 (all 11 picked Yes), built in four parts:
  - ✅ v1.1.0: Check pictures test bank, the chat model checks its pictures, AI judge in Check chat answers.
  - ✅ v1.1.2: same faces: reference pictures for untrained characters, Z-Image trained looks, look bank offers
    training at 15.
  - ✅ v1.2.1: new models (ask before download): Anima Turbo trial, clips with sound (LTX-2.5), character voices with
    moods; story options (story is paused, so tests only): instant-pictures setup, planner and writer blind test.

## Models page overhaul (v1.2.0)

- ✅ v1.2.0: Recommended setups as cards on the Models page (filters, details window, one Install), a "Video, voice &
  more" tab listing every other kind of model with Get it buttons, and a full-width layout.
- Later: delete buttons for tool models in My models, and a 3D / video filter in the picture search.

## Idea batches 17 and 18 (from v0.92.0)

Batch 17: ideas from ChatGPT (GPT-6.3 Astra) and Gemini (Gemini 4 Neon), all 16 Yes. Batch 18: deeper mechanics,
13 Yes. Research notes: docs/IDEA-RESEARCH.md. Built in this order:

| Release | What | Status |
| --- | --- | --- |
| A | Tool calls that never break, carry on after a crash or close, measured memory for pictures and clips, new chat engines tested before they're kept, expert cache | Done (v0.92.0) |
| B | Face match score on every picture, LoRA strength tuned per character, a look that gets better with use | Done (v0.93.0) |
| C | Stops asking what you always answer the same, best model for each job from your own tests | Done (v0.94.0) |
| D | Newer picture engine with roll-back, Spark Attention for clips, songs up to 10 minutes (ACE Music V1 Flash). BEN3 and Unlimited-SVG blocked (see TODO) | Done (v0.95.0) |
| E1 | Keep at it with a time limit, tell a running job more, no re-reading, proof for "done", rules for each kind of action, videos seen and heard, ask about a video, clip self-check, shot list, page checks, 3D fit and drawing | Done (v0.96.0) |
| E2 | Batch 17: three looks before a page, take over the browser, research both sides, forgotten subscriptions, one question across your things | Done (v0.97.0) |

## Version 1.0: new look, logo and navigation

Ben (2026-12-18): "a massive overhaul to the look and feel of Burrow and its logo" in batches. Kept the name
Burrow, picked the basic spiral logo, Teal lagoon on neutral greys, and both Solid and Glass with a switch.

| Step | What | Status |
| --- | --- | --- |
| Name | Keep Burrow (batch 19) | Done |
| Logo | Basic even spiral (batches 21 to 23) | Done (v1.0.0) |
| Look | Neutral charcoal, six accent colours, Solid or Glass (batches 24 to 26) | Done (v1.0.0) |
| Navigation | Clean sidebar, project folders, All tools drawer, Ctrl+B hides the sidebar, Settings window (batch 26) | Done (v1.0.0) |
| Settings | 8 areas, main choices first, the rest under More (batch 26) | Done (v1.0.0) |

## Idea batch 20 (from v0.98.0)

Ben (2026-12-18): "Find more things we need to fix or add". Yes to 9 of 10 (No to Try it buttons). Built in order:

| Release | What | Status |
| --- | --- | --- |
| F | Every Get it button checked for real on GitHub, the two biggest code files split up, faster first picture (lighter text reader, kept only if pictures match) | Done (v0.98.0) |
| G | Change a picture with one sentence (Ideogram 4.6 Dev), sharper cut-outs (BiRefNet v2) | Done (v0.98.0, shipped with F) |
| H | Clips up to 20 seconds from one picture (FastPAN2, test clip first), Picture to 3D with a detail pass (Direct3D-V3) | Done (v0.99.0) |
| I | Chat-first leftovers (more pages from the chat, "again but darker", one Library), new model alerts | Done (v0.100.0) |

## Chat-first, like Claude (from v0.80.0)

Ben (2026-12-06): too many pages and buttons. Burrow should be as close to Claude and as automatic as possible: you
ask, the chat does it, and it only asks with a card when a choice is really yours. Plan and mockup:
https://claude.ai/artifact/N6PE2ciUk9mAPmPo6fjpqQ

| Part | What | Status |
| --- | --- | --- |
| Sidebar like Claude's | New chat, Search, Chats, Projects, Artifacts; every other page on All tools | Done (v0.80.0) |
| Home is just the box | idea buttons gone, character picker only when asked, "chat with Mira" picks her | Done (v0.80.0) |
| Pick-one cards | the AI shows choices as buttons, best one Recommended | Done (v0.80.0) |
| Models by asking | "get me a faster story model": the best 3 that fit, Get it button | Done (v0.80.0) |
| Clips by asking | "make it move" animates the latest (or next) chat picture | Done (v0.80.0) |
| Open the right page | an Open button under the reply for work that needs a full page | Done (v0.80.0) |
| Every page's tools in the chat | Studio, Video & audio, Design, 3D, Minecraft, Game maker, Apps, Learn, Helpers run from a sentence, results as cards | Done (v0.81.0: logo, 3D models, texture, icons, tiles, game sounds and music, lessons; v0.100.0: ringtone, GIF, photo fix, resource pack, apps and bots, letters, trips, meals) |
| Settings by asking | "make the text bigger", "stop reading aloud", with Undo | Done (v0.81.0) |
| Story facts list | one button per project chat: suggested facts waiting for you + facts saved in the project | Done (v0.85.1) |
| Answers and thinking like Claude's (idea batch 16) | choice cards that explain themselves, a clear pick with reasons, "Checked:" line, readable thinking steps, thinking guide, progress lines that say why, why on plans and fixes, one offer at the end | Done (v0.89.0) |
| GGUF image models | GGUF picture models download and run (bundled ComfyUI-GGUF loader), best size picked for your card | Done (v0.88.0) |
| Honest Hugging Face image list | repos Burrow can't run are marked with the reason and sorted last; one-file copies offered | Done (v0.88.0) |
| Full Z-Image | offered next to Turbo in recommended setups, with its own settings | Done (v0.88.0) |
| Knows its own buttons | "where do I find the story facts?" gets the clicks (selfhelp.py, grows over time) | Started (v0.85.1) |
| Fast tool picker | the AI picks the area first, then only that area's tools, so small models stay quick | Done (v0.81.0, a quick word check) |
| Smarter replies | knows what Burrow can do, answers first, asks about blanks, finishes every part, checks its pictures, searches again by itself, always lists sources | Done (v0.82.0) |
| Smarter replies, part 2 | Claude-style base prompt sized to each model, real photos for "show me", several jobs from one message, documents for long writing, heads-up before big jobs, learns corrections, understands photos, checks numbers, one card for vague asks | Done (v0.83.0) |
| One Library | everything Burrow made (pictures, clips, songs, Video and audio results, 3D models) in one searchable page | Done (v0.100.0) |
| First run with no setup pages | the chat says what fits your PC and downloads it after one OK | Done (v0.81.0, a Get it card on the home screen) |
| Everyday answers like Claude | a bank of 123 everyday questions run by "Check chat answers"; Claude judges the saved answers; routing checked in every test run; fixes from three full checks | Started (v0.83.1), fixes v0.83.2-v0.84.1 |
| Project chats that work like Claude's | "Check project chats" runs test projects through the coordinator and threads; Claude judges the saved runs and tunes them | Started (v0.91.0) |

## Image to 3D (from v0.99.0)

Ben (2026-12-15): picture in, 3D model out, preview, export STL or 3MF for a 3D printer, with 3D models as an
installable model kind. Plan: [docs/plans/image-to-3d.md](docs/plans/image-to-3d.md).

| Part | What | Status |
|---|---|---|
| Room in the design | older Burrows skip model kinds they don't know in the recommended list | Done (v0.88.2) |
| Choice of 3D models | TRELLIS.2 (suggested, MIT) or Hunyuan3D 2.1, picked on the 3D figure screen; Pixal3D and a "3D" filter on the Models page later | Done (v0.99.0, Pixal3D and filter still planned) |
| Detail pass | Direct3D-V3 1.1 sharpens the rough shape (when the picture engine has its workflow) | Done (v0.99.0) |
| 3MF export | next to the STL and GLB the Figure tool makes now | Done (v0.99.0) |

## Pixel Designer (v0.87.0)

Ben (2026-12-09): a Minecraft designer that uses both models, makes 3D buildings and assets too, checks there's enough
memory to run both, and answers "what could it look like" with design sheets instead of ordinary pictures.

| Part | What | Status |
| --- | --- | --- |
| Textures | picture model draft, chat model edits pixels with tools, look-and-fix rounds | Done (v0.87.0) |
| 3D block models | boxes in Minecraft's block model format, mod files or resource pack | Done (v0.87.0) |
| Buildings | real blocks, data pack placed with one command | Done (v0.87.0) |
| Memory check | each model fits the card and RAM covers swapping; else chat model alone | Done (v0.87.0) |
| Design sheets from a chat | several different 16×16 textures for "what could it look like" | Done (v0.87.0) |
| Whole blocks in the chat | "make a minecraft grass block": real material start, side/top/bottom, 3D cube, Change it box | Done (v1.1.3) |
| Results in the chat | every chat tool's result (logos, icons, sounds, 3D props, textures) fills in under the reply | Done (v1.1.3) |
| Next | animated textures and texture sets from the designer; mobs and armor | Later |

## Burrow runs itself (automation list, from 2026-12-04)
Ben said yes to all 26 automation ideas on 2026-12-04, and to 18 of the 22 in the second list (the full lists are in
docs/DECISIONS.md). Built in this order:

| Group | What | Status |
|---|---|---|
| Fixes itself | crash recovery, out-of-memory retry, health check on open, downloads that fix themselves, self-test and roll back after updates, safety copy before updates, plain errors with Fix it, auto tidy, repeat catcher, settings doctor, fuller problem reports, timeline of what Burrow did with Undo | Done (v0.43.0) |
| Models on autopilot | better model swaps, blind taste test, fit tuner, unused model reminder, learns your habits | Done (v0.44.0) |
| The AI does the work | big-goal mode, one assistant for every button, how much to ask you, while-I'm-away jobs, question inbox, memory that fills itself, skills and tools it writes itself, projects that remember their goal, quick answers on the processor while the GPU is busy | Done (v0.46.0) |
| Stories on autopilot | auto character cards, auto look training offer, keep writing mode, learns your writing and picture taste, picks the best of 4, hands and faces check, finds and tests LoRAs, lore book that fills itself, covers and chapter titles | Done (v0.47.0) |
| Feels like Claude | next-step buttons, artifacts update in place, chats file themselves, Windows pop-up when a job ends, next reply ready early, any language | Done (v0.49.0) |
| Trained looks on the right models | model families for LoRAs and picture models, characters sent to a model their trained look fits, fit notes and warnings, setups show which models fit your trained looks | Done (v0.51.0) |
| Faster chat model loading | Qwen4 gives RAM back to Windows while and after loading, no engine trial fit, load time shown on Ready | Done (v0.52.1) |
| Civitai Red and LoRA finder | adult models from Civitai Red, LoRA search by the model family, strength tester, more picks in setups, Pony styles, v-prediction models | Done (v0.53.0) |
| Deeper trained looks | train from your own pictures, family-wide training, pick the best save, one character in two styles | Done (v0.53.0) |
| One Burrow for every Windows account | shared app, updates, engines and models; private chats and settings; moves existing copies in | Done (v0.54.0) |
| Uncensored Qwen4 | uncensored Qwen4 as the 24 GB uncensored chat pick, Get button for other chat picks | Done (v0.55.0) |
| Faster pictures and clips | speed test that keeps only what is faster and looks the same, step caching, faster maths add-on, models built for your card, no lost pictures when memory runs short | Done (v0.56.0) |
| Faster swaps, loading and app | instant return to long chats, swap while you type, you go first, job line that saves swaps, Windows speed check, fastest drive, fresh engines, snappy pages | Done (v0.57.0) |
| See your speed | why was that slow with Fix it, real speed per model, slowdown alarm after updates, read aloud that starts at once, read aloud switch, Alt+R anywhere | Done (v0.58.0) |
| The chat does everything | step cards, make and train a look from one chat, edit the plan before a goal starts, rewind to here, mini job window | Done (v0.59.0) |
| Smarter message box | @ mentions, smart paste, highlight to act, chat outline, explain any setting, theme maker with contrast check, every picture checked against what you asked | Done (v0.60.0) |
| Projects with a coordinator and threads | coordinator chat with threads on the right, thread cards with progress, live checklist, waiting on you, result cards, new thread from anything, pause, stop or change | Done (v0.61.0) |
| Threads that work together | one-at-a-time card line, split into threads, handoffs, shared project memory, project library, set aside, coordinator on the processor, threads ask each other, ask the project, try two ways | Done (v0.62.0) |
| Tidy | tidy now with undo all, coordinator tidies up, one-line finished threads, folded drafts, storage per project, clear file names, decision list, undo a whole thread, duplicate finder, tidy any folder | Done (v0.63.0) |
| Work with other tools | project from a folder, continue in another AI, share your own add-ons, try any AI project from GitHub, ComfyUI workflows without nodes, send from your phone, download safety check | Done (v0.64.0) |
| Everyday helpers | calendar and to-dos, fridge to meals, receipts and spending, forms and letters, trip planner, shopping helper, job application kit, email helper (never sends) | Done (v0.65.0) |
| Learning and reading | language tutor, teach me, flashcards, read with me (PDF beside the chat), scan to text, watch or listen for me, PC problem solver | Done (v0.66.0) |
| Picture and photo studio | photo studio, photo memories, batch edits, picture into layers, self-sorting library, paint to fix, sketch to picture, live draw, mix your own model, print-ready designs | Done (v0.67.0) |
| Video and audio | video studio, video background remover, subtitles, dub into another language, audio cleaner, voice changer, split any song, song to sheet music, clips with sound (with an off switch), smoother and sharper clips, motion from a phone video, GIF and meme maker | Done (v0.68.0) |
| Design kit | logo and vector maker, font maker, animated intro maker, stream kit, sticker and emote pack | Done (v0.69.0) |
| 3D | props and level kits, materials, rigged characters, scan real objects into 3D, 3D printing helper, skybox maker, 3D to sprites, 2D puppet from a picture | Done (v0.70.0) |
| Minecraft, deeper | whole resource pack, build it in Minecraft, mob maker, custom biomes and dimensions, quest book, Bedrock add-ons, server in one click, modpack maker, mod page, translate your mod | Done (v0.71.0) |
| Game maker | make a game, mods for other games, level designer, card and board games, game UI kit, effects, Roblox, music that loops, voice lines, tilesets, icon pack, sound pack | Done (v0.72.0) |
| Apps, bots and websites | Windows apps, Firefox add-ons, Discord bot maker, publish a website (after your OK) | Done (v0.73.0) |
| Claude style: the look | UI style switch, light/dark, Claude-like font, changing greeting, sidebar peek, chats by date, shortcut labels, zoom, one kind of pop-up, time on hover | Done (v0.74.0) |
| Chats that are not read twice | Notes stay with their message for Qwen4-type models, reuse meter, second lane for side jobs, bigger reading bites, real token sizes, chat cache sized to RAM | Done (v0.74.1) |
| Tuned to your PC | Tune-up that measures the best engine settings per model, reading ahead after summarizing, thinking levels, several steps at once, side worker for digging on the Code page | Done (v0.74.2) |
| Bug check of v0.48 to v0.74 | Page crash guard, offline messages, safer graphics card sums, two-account swap-back check, background jobs kept safe | Done (v0.74.3) |
| Claude style: chatting | watch it think, steps fold, retry options, Up arrow edit, drafts, queue, Stop puts it back, Esc, type anywhere, / menu, copy options, tables, code boxes, maths, folding, bigger box, error cards, loading in box, continue in a new chat, link cards | Done (v0.75.0) |
| Faster pictures and clips, round 2 | Built-in faster maths tried by the speed test, Quick draw (8 steps) for SDXL-type models, light decoder for Fast clips, quick INT8 version of Z-Image Turbo, black-picture rescue | Done (v0.75.1) |
| Any PC | Chat on AMD and Intel Arc cards and with no graphics card (engine per card, RAM fit check, small-model picks), helper model on the card when there is room, lighter picture pick for 12 GB cards | Done (v0.75.2) |
| Claude style: panels and files | picture viewer, drag pictures out, files in this chat, file cards, source previews, change a part, restore a version, report as a document, ideas gallery | Done (v0.76.0) |
| Claude style: settings and projects | Claude-style Settings, memory page, usage page, Customize, welcome, thumbs down teaches, project touches, done sound | Done (v0.77.0) |
| Claude style: every tool page | every tool page uses the same Claude layout | Done (v0.78.0) |
| Updates over the same copy | the installer updates the Burrow you have instead of adding a second copy | Done (v0.78.1) |
| Qwen4 loads faster on Windows | the model is read in once instead of mapped, so loading no longer crawls | Done (v0.78.3) |
| Chats know their project | project name, description, instructions and file names reach every chat; suggestions fit the chat | Done (v0.78.4) |
| Windows app only | coding sandbox, night updates, phone access and backup folder work without Docker; README shows only the Windows app | Done (v0.79.0) |
| One long chat | continued chats and next chapters show as one chat; the AI works from the summary only | Done (release train) |
| Memory slider | one slider (graphics card first, then normal RAM) that model lists and picks follow; sums for every card and RAM size | Done (release train) |
| Uncensored depth | reference picture, body and hands touch-up with upscale, heat level (uncensored models only), private vault | Next |

## Improvements to what's built (v0.50.0)
Ben said yes to all 15 on 2026-12-04:

| What | Status |
|---|---|
| Test everything button, pinned sidebar favourites, cool-down mode, pick up a stopped coding job | Done (v0.50.0) |
| Browser in any chat, browser that sees the page, save its finds to a project | Done (v0.50.0) |
| Texture sets, pixel editor, any picture to a texture, 3D preview, animated textures | Done (v0.50.0) |
| Test the mod in Minecraft, with crash fixing | Done (v0.50.0), needs a first try on Ben's PC |
| Linked folder that stays up to date, sources that open at the spot | Done (v0.50.0) |
| Audiobook chapters, pick up where you stopped, a voice per person | Done (v0.50.0) |
| Share a whole story in one file | Done (v0.50.0) |

## Seven new features (from v0.34.0)
Ben picked all seven on 2026-12-03 from a look at what's new in local AI (December 2026):

| # | Feature | Status |
| --- | --- | --- |
| 1 | Edit pictures with words, and reference pictures that keep a face the same | Done (v0.35.0) |
| 2 | Automatic look check: redraw pictures that don't match a character's look | Done (v0.35.0) |
| 3 | Story keeper: outfits, condition, feelings and events, kept up to date by itself | Done (v0.34.0) |
| 4 | Voices with feeling (emotion, copy a voice from a clip) and audiobooks | Done (v0.36.0) |
| 5 | Longer story video clips (joined clips, MP4, Keep going) | Done (v0.36.0) |
| 6 | Comic page maker | Done (v0.36.0) |
| 7 | E-book export (EPUB with pictures) | Done (v0.34.0) |
| 8 | Picture suite: anime + real-looking model, picked by the words (Ben's addition) | Done (v0.35.0) |

v0.34.0 notes: `keeper.py` stores the sheet in the chat's settings (`keeper`: on, people [name, wearing, condition,
feelings], events, upto). `after_reply` runs after every saved reply in a story chat; every 2 new AI replies it asks
the helper model (or the chat model, only when `busy.reasons` is empty) for the whole record in a line format
(`PEOPLE` / `EVENTS`), which is merged (fields only change when given). `keeper.text_for` sits in
`context.compose_system` just before the reply style and director's note. Global setting `story_keeper` (default on).
v0.35.0 notes: `editor.py` (router `/api/editor`): Qwen-Image-2.1 int8 + Qwen3-VL 8B int8 reader + VAE + Turbo LoRA from
Comfy-Org/Qwen-Image-2.1 (8 steps, cfg 1). The edit node `TextEncodeQwenImage21` is read from the engine's
`/object_info` (`node_shape`), so its picture inputs (a growing `images.image_N` list or plain IMAGE inputs) and
outputs (positive, negative, latent) are found at run time. Changing a picture uses the node's latent; a new scene
uses EmptyLatentImage. Characters' portraits become references. Files are kept off the picture pages
(`is_edit_model`). Untested on a real GPU. Later: "Change with words" on chat pictures, and chat pictures of a
character without a trained look drawn from their portrait. Look check: `images._look_check` (one person,
`look_keys` = hair and eye colours, WD tagger on the whole picture, `LOOK_OK` all seen, one extra drawing with a new
seed when none pass; setting `look_check`). Chat pictures pass AI-made people's looks as `check_look`.
v0.36.0 notes: `voice_plus.py`: Qwen3-TTS 1.7B CustomVoice (9 speakers, `instruct` style) and Base (voice clone) run in
a worker process started with the picture engine's Python; extra libraries go in their own folder with torch pinned,
so the engine is never changed. Read aloud uses it only when free VRAM ≥ 7 GB (never swaps); audiobooks with feeling
use `make_room_for_image`. `make_room_for_image` stops the worker first for every other job. Audiobooks: `/api/audiobooks`,
Kokoro or Qwen3-TTS, MP3 through soundfile. Untested on a real GPU. Longer clips: `video.build_workflow` with `parts`
(one motion prompt per 5-second clip; the next clip's start is `ImageFromBatch` of the last frame, frames joined with
`ImageBatch` minus the repeated frame) and `extend_video` (`LoadVideo` → `GetVideoComponents`). MP4 through
`CreateVideo` + `SaveVideo` when `engine_shape()` finds them in `/object_info`, else WebM. RAM check adds the joined
frames (`frames_mb`). Still to come: clips placed inside stories, frame smoothing. Comic pages: `comic.py`
(`/api/comic/{kind}/{id}` panels from the chat's finished pictures with a caption from the words after each one;
`/api/comic/render` lays rows of one or two panels, stretched up to 1.3x with cover-crop, PDF or a PNG page preview,
Pillow only). Still to come: the AI planning panels and drawing missing ones.
Picture suite: `pictures.auto_pick` (setting `auto_picture_model`) after the chat's own pick and locked looks;
`model_kind` sorts models by family / name; `ANIME_WORDS` / `REAL_WORDS` on the picture's words; both or neither = no
change. recommendations.json revision 2 adds the `pictures` project (anime + realistic pick per tier).
`ebook.py` builds EPUB 3 (with an NCX for older readers) from `main._export_chapters`; pictures become JPEG ≤1600 px.
v0.36.1 check-up: `busy.gpu_jobs()` (pictures, edits, clips, audiobooks with feeling, or the engine running a job) is
what `swapper.ensure_chat`, Unload image model, Free memory, the speed test, training and the coding helper wait on;
`free_image_engine` refuses to close a busy engine. `swapper.stop_voice()` before a chat load. A chat's newest
picture model wins over `auto_pick` (`pictures._chat_model`), and `REAL_WORDS` no longer has Danbooru scene tags.
Keeper on the chat model: every `EVERY_MAIN` (6) replies (each run evicts the story from llama-server's one slot).
Audiobooks stream into the MP3 with `soundfile.SoundFile`. Editor and picture jobs take turns (`editor.in_engine`).
Still open: a helper model is the real fix for the keeper's cost; a second llama-server slot could keep the story
cached, but needs testing on the GPU first.
v0.37.1: `context.compose_system(..., late=[])` keeps the instructions the same from message to message; keyed lore,
the keeper sheet, query-picked memories, named known characters and everything main.py added per message (web,
skills, recall, files, calc) go in front of the newest user message (`main.with_late_notes`, `LATE_HEAD`), so
llama-server's prompt cache reuses the chat. Prompt helpers (`image_tools.write_with_small_job_model`): chat model if
loaded, else helper, else swap back. Chat.tsx `MessageRow` (memo + newest handlers in a ref). SQLite synchronous=NORMAL.

v0.39.1: picture defaults per model, in this order: family → base-model variant → few-step words in the name
(`families.FAST_WORDS`, SD 1.5/SDXL only) → the maker's settings (`civitai.maker_settings`: median steps/cfg and the
majority sampler of the version's example pictures, saved in meta at download, checked by `families.maker_ok`).
Chat sampling was already per model (`sampling.py`: GGUF file → makers' family settings → standard).
Early fold: `main._early_compact` after each reply (helper only, `context.EARLY_AT` 0.55, summary at the helper's
4K context, skipped if the chat changed meanwhile; the 80% inline fold skips while `_folding`). Stories:
Sounds in chat: `<sound seconds title>` tags (`music.sound_tags/start_for_message`, `music.chat_note` added to
the notes when `music.asks_for_sound`), frontend `sounds.ts` + `SoundCard` (track found by params.message_id/idx).
Technical asks (`modes.real_task`) in `_gen`: not story, DRY off, temperature ≤ `TECH_TEMP`.
`modes.asked_for_web(text, story=True)` uses a stricter pattern; `modes.real_task` adds `REAL_TASK_NOTE` to the notes.

## Eight more features (from v0.37.0)
Ben picked all eight on 2026-12-03 ("the more it's like a full Claude chat, the better"):

| # | Feature | Status |
| --- | --- | --- |
| 1 | Story music and sound effects (also for Minecraft mods) | Done (v0.39.0) |
| 2 | Talking characters (a portrait speaks a line, lips in time) | Done (v0.39.0) |
| 3 | Play a story as a visual novel (one file, double-click to play) | Done (v0.38.0) |
| 4 | Video clips inside stories | Done (v0.40.0) |
| 5 | The AI plans comic pages and draws the missing panels | Done (v0.40.0) |
| 6 | Story map: paths, timeline, who feels what | Done (v0.37.0) |
| 7 | Characters as a 3D figure and a Minecraft skin | Done (v0.39.0) |
| 8 | World map with the story's places pinned on it | Done (v0.37.0) |

v0.37.0 notes: `storymap.py` (router). Paths come from `message_versions` (a version hangs on its anchor message;
`jump` opens an outer version first when the anchor sits inside another saved version). Reading: numbered messages
(`#n`) in ~2400-token pieces to the helper (else chat model) → `EVENTS` (`#n | event | place`), `FEELINGS`
(`A -> B | feeling | -2..2`), `PLACES` (`name | about | where`), merged and saved after every piece in the chat's
settings (`storymap`). The world map: one more call (`STYLE:` + `name | x | y`), then an ordinary picture job
(`map_params`, wide, no-text negative) whose result is linked by `on_job_finished` (images.manager listener). Pins are
HTML over the picture, draggable, saved with PUT.
v0.38.0 notes: `novel.py` builds {nodes: {lines, next, choices}} from the chat and its saved versions (a fork after
a message ends the scene with choices: the rest of the current path first, then each version; labels from
`choice_labels`, the first message that differs). Lines: paragraphs (≤320 chars), `{bg}` where a finished
`<picture>` was, speaker = cast name nearest the first quote mark (names inside the quotes count less), group
chats fall back to the message's speaker. Sprites: portrait, else the newest one-person story picture, cut out with
`cutout.py` (BiRefNet lite ONNX, CPU, models/tools/birefnet-lite) or framed. Optional Kokoro voices per line (MP3).
The player is `assets/novel_player.html` (JSON in `/*{{DATA}}*/null`, pictures and sounds as data: URLs, save in
localStorage). `music` ({conv id: data URL}) is played per chapter; filled by the music feature.
v0.39.0 notes: `engine_jobs.py` is the shared, VRAM-safe job runner for optional ComfyUI engines ("kits": a set of
files with a licence and a VRAM estimate, downloaded with meta `kit`, hidden from the image model lists). It waits for
picture, editor and video jobs (and they wait for it), then `make_room_for_image` + RAM check like pictures. `music.py`:
kit `music` = ACE-Step 1.5 turbo AIO (MIT), kit `sfx` = Stable Audio 3 medium + T5Gemma encoder (Stability Community
licence). Tracks in the `tracks` table, files in DATA_DIR/audio (MP3, sound effects also get an .ogg copy). The helper
(else chat model) writes TITLE/STYLE/BPM/KEY/LYRICS. `story_track` is the newest track of a chat, used by the novel.
`talk.py`: kits `talk` / `talk2` = Wan 2.1 I2V 14B 480p fp8 (Kijai) + lightx2v 6-step LoRA + wav2vec2 + InfiniteTalk
single / multi model patch (Comfy-Org repackaged); the UMT5 and VAE are shared with the Video page by file name. The
line is spoken first (voice_plus with feeling, else Kokoro), laid out at one rate (speaker 2 after speaker 1 plus a
breath), padded with quiet to the clip's last frame. 81-frame pieces at 25 fps; each later piece gets the frames so
far as `previous_frames` and its first 9 frames are dropped before ImageBatch. Two people: left/right half masks.
Clips are saved in the `videos` table with params.source = "talk". `figure.py`: kit `figure` = Hunyuan3D 2.1 (Comfy-Org repackaged, ImageOnlyCheckpointLoader → Hunyuan3Dv2Conditioning →
VAEDecodeHunyuan3D → VoxelToMesh → SaveGLB, shape only). The picture is cut out (cutout.py, else corner-colour key)
and centred on white. `glb_mesh` + `stl_bytes` make the STL (Y-up → Z-up, on the bed, scaled to the asked height).
Skins need no AI: `skin_from` finds the neck (narrowest row in 8–30% of the height), splits the torso band 1/4 arm,
1/2 body, 1/4 arm, legs below the hip, and shrinks each part to Minecraft's classic 64×64 layout (sides from edge
columns, hair colour on the back and top of the head). Previews: skinview3d and three.js, loaded only when opened.
v0.40.0 notes: `story_clips.py` links a chat picture to an ordinary video job (`picture_clips` table; first ready
image-to-video engine, 5 s fast, default motion), resolved to the finished `videos` row on read. The chat shows the clip
over the still (video autoplay loop muted). `comic.gaps` = assistant replies of 200+ characters with no picture;
`/api/comic/plan` writes every missing panel with `pictures.ai_prompt` first (the chat model only), then starts all
the drawings (one swap), as "Draw this" pictures (idx >= 100), which `panels_for` now places after the reply's text.

## Qwen4 support (v0.48.0)
Ben said yes to full support on 2026-12-04.

| Part | Status |
| --- | --- |
| Newer chat engine (b12973), swapped in by itself on desktop installs | Done (v0.48.0) |
| Fit checks skip Qwen4's on-disk word table; experts borrow RAM when tight | Done (v0.48.0) |
| Qwen4 as the 24 GB All-rounder and Coding pick, with its picture reader | Done (v0.48.0) |
| Qwen3.5 2B as the recommended helper | Done (v0.48.0) |
| Real measured fit after each load, up to 64K memory for experts models, 128K choice | Done (v0.51.1) |
| Uncensored Qwen4 for story setups (waits for a community release) | Next |
| Think levels (low / high / extra high) in the Think switch | Idea |

v0.48.0 notes: `gguf.tensor_sizes`/`lazy_bytes` read tensor sizes from the header; `llm.card_bytes` = files minus
`per_layer_token_embd*`; those models load with `-ot per_layer_token_embd=CPU --lazy-mode on` and keep mmap on Windows.
`llm.moe_spill` picks `--n-cpu-moe N` (6 GB RAM floor) before shrinking context. `fit.lazy_guess` estimates the table
before download (Unsloth part 2 = table). `desktop.update_chat_engine` downloads to `engines/llama.new` (marker
`burrow-engine.txt`), `swap_in_new_engine` swaps it in at start-up or before a load. Untested on a real GPU.

## Twelve Claude-like abilities (from v0.42.0)
Ben picked these on 2026-12-04 (he said no to scheduled tasks and to a quick-ask hotkey):

| # | Feature | Status |
| --- | --- | --- |
| 1 | Deep research (Research mode existed since v0.23.0; now deeper, faster, saved as Word or PDF) | Done (v0.42.0) |
| 3 | Data in chat: analysis with code (since v0.28.0) plus real charts in replies | Done (v0.42.0) |
| 4 | The AI looks up past chats by itself (asked-for lookup since v0.28.0) | Done (v0.42.0) |
| 5 | Plan and checklist for long coding jobs (update_plan existed since v0.10.0; now with the current step, reminders and long jobs) | Done (v0.45.0) |
| 6 | Browser use (a safe, locked browser) | Done (v0.45.0) |
| 7 | Minecraft texture maker (16×16 pixel art into the mod) | Done (v0.45.0) |
| 8 | Crash log fixer | Done (v0.45.0) |
| 9 | Game sprite sheets | Done (v0.45.0) |
| 10 | Ask your folder (answers from your own files, with sources) | Done (v0.45.0) |
| 11 | Listen to anything (article or PDF to an audiobook) | Done (v0.45.0) |
| 13 | Character share packs (look, trained look, voice, outfits in one file) | Done (v0.45.0) |
| 14 | Graphics card watcher (heat, power, memory graph, hot warning) | Done (v0.45.0) |

v0.42.0 notes: charts are ```` ```chart ```` blocks with JSON (`type`, `title`, `x`, `y`, `labels`, `series`), drawn as
SVG by `frontend/src/chart.ts` inside `Markdown.tsx` (no library); `calc.CHART_RULES` is added to the per-message
notes when `calc.wants_chart`. Quiet recall: `meaning.auto_search` (meaning model only, 4+ words, score >= 0.74, at
most 2 hits, 6 s cap) when the message didn't ask; setting `recall_auto`. Research: up to 2 gap rounds when
room >= 20000 chars, pages read 3 at a time with `asyncio.gather`, up to 10 pages.
v0.45.0 notes: `gameart.py` (table `game_art`, files in DATA_DIR/gameart/<id>). Textures: one image job (batch 4,
quick), then on the processor `clear_background` (flood fill from the edges) + `pixelate` (box shrink, hard alpha,
median-cut colours). Sprites: one job per pose with one shared seed (a saved character keeps look_recipe settings
and locked/trained LoRAs, and gets the face touch-up), `person_cutout` (BiRefNet when downloaded) and `pack_sheet`
(same scale, feet on one line, rows of 4, sheet.json). "Put it in" writes to
`src/main/resources/assets/<modid>/textures/{block,item,entity}/` (`mod_id` reads fabric.mod.json, mods.toml or
gradle.properties). `crashlog.py`: `looks_like`, `read` (culprit by "from mod", Suspected Mods, missing dependencies,
stack-frame packages), `note` goes into the per-message notes; `/api/crashlog/read` for the Game art tab.
`folder.py`: table `folder_files` (project_id, path, extracted text; never the originals), pieces of 1100 chars
cached per project, `search` = meaning rank (top 8 near MIN_COSINE) plus word rank (exact names), within 25% of the
context; `block` labels each part `[File: path]`; vectors made ahead in the background after an upload; the page
sends a folder (`webkitdirectory`, works in Firefox) in batches of 40 files / 20 MB. `voice_plus`: kind "text" books
from `docs` (session only), `/api/audiobooks/listen` (text, URL via websearch.read, or a file via
attachments.extract_text), `clean_for_listening`. `sharepack.py`: .burrowchar ZIP (character.json format 1,
portrait.png, loras/*.safetensors stored, voice/<sample>.wav); import copies LoRAs (same name and size = reuse),
rescans, maps ids, picks the base model by file name. `gpu.py`: power, fan and clock fields (falls back to the base
query on old drivers), `history` deque, `HOT_C` 83, `/api/gpu/watch`; the app toasts at most every 10 minutes when hot.
`browse.py` (browser use): Playwright, `chromium --only-shell` baked into the Docker image (PLAYWRIGHT_BROWSERS_PATH
/opt/pw-browsers), Microsoft Edge (`channel=msedge`) in the desktop app. One fresh context per job (no storage,
no downloads, service workers blocked, `--disable-gpu`), every request routed through `websearch._public` (no
localhost / LAN / file:). The AI sees `_snapshot_text` (numbered elements from SNAPSHOT_JS `data-bid`, plus 5000-char
parts of the words); tools open/search/click/type/choose/scroll/read/back/ask_ben/finish. `_secret_box` refuses
typing into password/card boxes; `_risky_click` (buy, pay, sign in, send, delete...) and Enter in a non-search form
wait for Allow (`allow_all` per job). Uses the loaded chat model (no swap), else `jobswitch.builder()` at 16K.
Jobs in DATA_DIR/browse/<id> (task.json + page JPEGs), last 30 kept; browser closes after 15 idle minutes.
Long coding jobs (coder.py): plan steps may be `doing`; `plan_nudge` every 10 calls without a plan update; finish
with open steps is pushed back once (`plan_gate`); MAX_STEPS rounds continue up to LONG_ROUNDS=4 while the plan
moved (setting `code_long_jobs`).

## Code that works (v0.41.0)

Ben's test (a Fabric mod asked in a story project) came back with misspelled names, Minecraft 1.19 code, Forge files
and an item that was never registered. Ben approved all four fixes:

| # | Fix | Status |
|---|-----|--------|
| 1 | Build and fix: "Build and check" under a reply; the helper builds, reads errors, fixes until it compiles | Done (v0.41.0) |
| 2 | Self-check before code is shown (quick checker + the model's own review) | Done (v0.41.0) |
| 3 | Official starters for Minecraft mods, fetched fresh (Fabric example mod + Fabric docs code, NeoForge MDK) | Done (v0.41.0) |
| 4 | Coding mode: spotted by its words, calm settings, the Coding model, never through the Storyteller | Done (v0.41.0) |
| 5 | Pages that finish and run: Continue resumes inside the same page, self-check reads HTML/JS, built-in Three.js, error bar with Fix it | Done (v0.45.1) |
| 6 | Chats know what you want: projects default to "Burrow decides", story only when the first message asks for one | Done (v0.45.1) |
| 7 | Build in the chat: action cards, live build checklist, build then test in Minecraft, reply timing and saved steps | Done (v0.52.0) |

Next ideas: test which local model builds a mod best on Ben's PC; the same starter notes for Paper/Spigot plugins
and datapacks.

## Desktop app, no Docker (from v0.32.0)
Ben asked on 2026-12-03 for Burrow to become a normal Windows app with no Docker. The plan (with his picks from the
ideas list) is in the "Burrow desktop app plan" doc. It only runs while its window is open; "start with Windows" is
an option, off by default.

| Version | What | Status |
|---|---|---|
| v0.32.0 | Ready for Windows: one place for Linux/Windows differences (host.py), Windows tests on every change, folder choices | Done |
| v0.33.0 | Desktop app preview: installer, first-start setup (folders, engines), bring your stuff from Docker | Done |
| v0.43 to v0.79 | Fully Docker-free: updates, training and web search on Windows; Windows locked sandbox, night updates, phone access and backup folder without Docker (v0.79.0) | Done |
| after that | Ben's picked extras: game mode, whole-PC graphics check, quick chat key, notifications, taskbar progress, screenshot to chat, model folders on any drive (also other apps' models), pictures and files saved to your folders, Minecraft mods on the real PC, start with Windows (off by default), instant first reply in long chats | Planned |

Not wanted (Ben, 2026-12-03): tray icon, Explorer right-click "Ask Burrow", scheduled backups.

## Feel like the Claude app (from v0.17.0)
On 2026-12-02 Ben asked for Burrow's look and feel to come as close as possible to the Claude app: calm, spacious,
few buttons on screen at once. One release per step:

| Release | What changes | Status |
| --- | --- | --- |
| v0.17.0 | Calm sidebar (main links + More), Starred, "..." menu on chats, Chats page, your name + menu at the bottom, memory as one line, chat name is a menu | ✅ Done |
| v0.18.0 | Automatic modes (the AI decides Think and Web per message; Auto / Always / Off per chat), one "+" menu in the message box, model button next to Send with plain descriptions, greeting with your name, idea buttons, long pastes become a chip, drop files anywhere | ✅ Done |
| v0.19.0 | Book-style serif replies by default, code blocks with a label and Copy, clean tables, Copy/Retry always under the last reply, Thought process pill, version arrows, web sources as chips, Ask about selected text, Retry with another model, breathing logo while writing, jump to newest | ✅ Done (still to come: a "Searched the web" row kept under the reply, word-by-word fade-in) |
| v0.20.0 | Artifacts panel header (Code/Preview, versions, copy, download, full screen), Artifacts gallery page, projects as a card grid, project page with chats left and knowledge right, knowledge fill bar, starred projects | Done |
| v0.21.0 | Calmer Settings, Ctrl+/ shortcut list, "Copied" / "Deleted (Undo)" pop-ups, loading shapes on Artifacts and Projects, "this chat is getting long" note, phone layout pass | Done |
| v0.22.0 | Incognito chats (never saved), reply styles (Normal, Concise, Explanatory, Formal, your own), Claude-style profile, search jumps to the matching message | Done |
| v0.23.0 | Research mode: the AI searches the web many times and writes a full report with numbered sources | Done |
| v0.24.0 | Skills: saved instructions (like "how I like stories written") the AI picks up by itself when they fit | Done |
| v0.25.0 | Connectors: let Burrow's AI use tools such as your files or calendar through the same MCP system Claude uses (each one off until you turn it on) | Done |
| v0.26.0 | Quick-open hotkey: a key press anywhere in Windows pops up a small Burrow chat box | Done |
| v0.27.0 | Model teamwork: a tiny helper model on the processor (chat titles, search wording, research plans) and a model menu with Smart / Fast / Writer roles that can swap by themselves | Done |
| v0.28.0 | Search by meaning (a tiny model on the processor) for past chats, big project knowledge and memories; the AI looks through past chats when you ask about them; runs code in the locked sandbox to work out answers; makes real Word / Excel / PowerPoint / PDF files | Done |
| v0.29.0 | Smart mini-apps (artifacts that use the AI and remember things), answers that never cut off, replies that finish in the background with a "ready" note, Burrow installed as an app in its own window | Done |
| v0.30.0 | Bring your chats from ChatGPT or Claude (their export .zip), prompt library in the + menu | Done |
| v0.31.0 | Ready on open: the chat model loads by itself at start (with fit checks), you can send while it loads, a warm-up for a quick first reply, and the last image model read into spare RAM | Done |

Search (Ctrl+K) looks inside every message and, since v0.22.0, opens the chat at the message that matched. The Images
and Models pages were checked in v0.22.0 and already follow the calm look, so they were left as they are.
Voice mode was left out on purpose (Ben, 2026-12-02).

## Ideas from other local AI apps (from v0.11.0)
On 2026-12-01 Burrow was compared with LM Studio, Atomic Chat, Open WebUI, Jan and SillyTavern. Ben asked for all of it:

| # | Idea | Status |
| --- | --- | --- |
| 0 | Each model's recommended settings, stop repeating phrases (DRY), faster replies (MTP / n-gram speculative decoding) | ✅ v0.11.0 |
| 1 | Show the AI a picture (vision models with their mmproj file) | ✅ v0.12.0 |
| 2 | Attach files to a chat (PDF, Word, text) | ✅ v0.12.0 |
| 3 | "About you" persona and memory across chats (local, viewable, deletable) | ✅ v0.13.0 |
| 4 | Writing page: a manuscript with AI help inline | ✅ v0.14.0 |
| 5 | "Write my line" and one-click reply buttons | ✅ v0.13.0 |
| 6 | Compare two models side by side, blind test | ✅ v0.15.0 |
| 6b | Test models: ready-made tests on several models, graded code, speed and memory table | ✅ v0.84.0 |
| 7 | Let other apps use Burrow's models (local API, off by default) | ✅ v0.15.0 |
| 8 | Secure (https) phone connection | ✅ v0.16.0 |

v0.11.0 notes: `sampling.py` picks sampling per reply: the GGUF's `general.sampling.*`, else a family table
(Qwen think/plain, Gemma, gpt-oss, GLM, DeepSeek, Magistral, Mistral, Llama), else standard min-p settings; names that
look like story fine-tunes use standard. Story chats get at least 0.7. Setting `sampling_mode` model/mine (old installs
with the slider moved keep "mine"); per chat `generation.custom`. DRY (`no_repeat`: stories/all/off, per chat
`no_repeat`) adds `<` and `>` as sequence breakers so picture tags aren't penalised. `fast_replies`: `--spec-type
draft-mtp` when the GGUF has `nextn_predict_layers`, else `ngram-mod`; a load that fails with it is retried without and
the model is remembered in `spec_off_models`. Later: an optional small "helper" draft model (needs a matching vocabulary
and its VRAM in the fit check).

v0.12.0 notes: `attachments.py` keeps uploads in /data/uploads/<chat>/ (<id>.png shrunk to 1536 px, <id>.txt text,
<id>.json description); messages.attachments holds the JSON list. Pictures in the last 3 picture messages go to the
model as OpenAI image_url parts; the model is reloaded with `--mmproj` the first time (`llm.vision_file` finds an
mmproj GGUF in the model's repo folder; speculative decoding is off while it's loaded). Files go into a FILES block in
the system prompt (40% of context), whole or BM25-picked chunks for the latest question. Downloads take `vision_file`
(extras: in the folder, not the model's files); `/api/models/{id}/vision` fetches it later. Later: "show this gallery
picture to the AI", a check that compares drawn pictures with the character's look, scanned PDFs (OCR).

v0.13.0 notes: `you.py` (router): settings `personas` [{id,name,about}], `persona_default`, `memories`
[{id,text,created_at,from_chat}] (max 200), `memory_on`, `quick_replies`, `quick_on` (stories/all/off); per chat
`settings.persona` (id / "none") and `settings.memory`. `you.text_for` goes into `context.compose_system` right after
the chat's own prompt (newest memories first, about 900 tokens). Memories are only added by the user (suggestions from
`/memories/suggest` are picked in a dialog). Write my line asks the model out of character for the user's next
message. Later: memories the AI proposes by itself mid-chat (still confirmed by you), per-project personas.

v0.14.0 notes: `writing.py` (router) owns the `manuscripts` table (id, title, text, project_id, times; created on
first use). `/api/writing/{id}/assist` streams SSE: the page sends the text on screen plus a range (the paragraph
around the cursor when nothing is selected); the prompt holds the passage, text before it (85% of the room) and after
it (15%), the project's notes (`context.project_text`), and the task. Story sampling via `sampling.resolve`, DRY for
Expand / Keep writing, 0.3 for Fix mistakes, thinking off. Accepting only replaces the passage if it is unchanged.
`from_chat` builds the text from the chat's story (picture, page and choice tags removed). Later: chapters, a
side-by-side diff, version history, and drawing a picture for a scene.

v0.15.0 notes: `compare.py` (router) streams SSE: both models answer the same messages one after the other via
`swapper.load_chat` (fit checks as always; the already-loaded one goes first), thinking off, sampling per model via
`sampling.resolve`; then the previous model is loaded again (in `finally`, also when the page goes away). Blind slots
are shuffled server-side and names only come in the `done` event. Votes: setting `compare_scores` {model: wins,
losses, ties}. `openai_api.py`: `/v1/models` and `/v1/chat/completions` relayed to llama-server with an allow-list of
fields, always the loaded model (a resting one is brought back like a chat). Settings `api_on` (off) and `api_key`
(Bearer or x-api-key; compared in constant time); requests with an Origin header are refused; `api_key` is in
backup SECRETS. Reach: only this PC unless phone access is on. Later: let an app ask for a model by name (with
fit checks), embeddings.

v0.16.0 notes: `tls.py`: while phone access is on, an asyncio TLS front door on 7443 (published next to 7700 in
docker-compose.yml) pipes decrypted bytes to 127.0.0.1:7700. A home CA (EC P-256, 10 years, NameConstraints: private
IPv4 ranges + localhost/.local/.lan/.home.arpa/.internal) signs an 800-day server cert whose SANs are localhost,
127.0.0.1 and the home addresses phones used (noted from Host headers in `guard.middleware`, setting `tls_hosts`,
max 8); the cert is remade and hot-reloaded when one is added. Keys live in /data/tls (0600), never in backups.
`/api/tls/burrow-home.crt` serves the CA as DER for the phone to install. Later: a QR code with the address.

## Web search and talk-first coding (v0.10.1)
`backend/burrow/websearch.py`: SearXNG container `burrow-search` (image searxng/searxng, started on first use on
Burrow's own Docker network, settings.yml in /data/searxng with limiter off, JSON on, logging driver none, stopped on
shutdown). `read()` fetches public pages only (every redirect hop's address must be global), text via an HTML parser.
Chats: conversation setting `web` (Web pill); before the reply `research()` asks the model for 0-2 queries (think off),
searches, reads the top 2 pages and adds a WEB RESULTS block with numbered sources to the system prompt.
Coding helper: tools web_search / read_page with an approval card unless the task's `allow_web` is on (Helper settings
can make it the default). Tasks have `mode` talk/build: talk mode only offers the look-up tools and a TALK prompt;
`/build` switches to build in the same conversation. `/api/code/start` (new project by talking), `/api/code/from-chat`
(the </> button under a reply; links the code project to the chat's Burrow project via meta.burrow_project).
Later: web results cached per chat, a "Sources" chip row under replies, choose the search engines in Settings.

## Coding helper (v0.10.0)
Stage 8, first version. Code: `backend/burrow/coder.py` (projects, tasks, the agent loop, its API), `sandbox.py`
(the throwaway command containers), UI `frontend/src/pages/Code.tsx`.
- **Agent loop**: OpenAI-style tool calls through llama-server (`--jinja`): update_plan, list_files, read_file, search,
  edit_file (exact unique replace), write_file, run, ask, finish. One tool call per step (suits small models), the
  plan and the top of the file tree go into the system prompt every step, old tool results are shortened first when
  memory fills. Caps: 4 failed commands/edits in a row (setting), the same call 3 times, 60 steps.
- **Approvals**: every change (unified diff) and command waits for Allow/Skip with an optional note; per task "allow
  file changes" and "allow offline commands" switches. Internet is per command and always asked.
- **Sandbox**: a fresh container per command from the Docker socket (image `burrow-sandbox:1`, built on Set up from
  eclipse-temurin 25 + JDK 21, git, Python + Pillow, Node). Mounts only `code/<project>` and `code-cache` sub-folders of
  the data volume (needs Docker API 1.45+), user 1000, all capabilities dropped, no-new-privileges, read-only root,
  memory/CPU/process caps, a time limit, network `none` unless allowed. Refuses when free RAM would drop under the floor.
- **Model**: Settings "code_model" or the recommended Coding model (jobswitch.builder), loaded through the swapper's
  fit checks with 32K memory (falls back to 24K/16K). Thinking on by default.
- **Starters**: Fabric = FabricMC/fabric-example-mod (Minecraft 26.3, Java 25 at the time), NeoForge = the newest
  NeoForgeMDKs/MDK-*-ModDevGradle, cloned in the sandbox when you make the project.
Next: one-click publish to GitHub, testing the best local coding models on the Minecraft test and putting the winner
in Recommended setups, undo a whole task (git), code projects in backups / Space used, opening a Windows folder.
Note: with internet allowed, a command's container is on Docker's normal network and could reach services on the PC.

## Polish (v0.9.0)
Stage 7. Settings is split into seven sections with a search box (cards are tagged with a section; while searching
every card is rendered and filtered by its text). Look and feel adds Automatic (Ember Night / Paper Day by the
computer's light or dark mode), chat text size, Wide chat and Less motion (all in localStorage). After an update the
page shows What's new once (the CHANGELOG is now bundled into the image, `/api/changelog`), and Settings → Updates
and help lists every change. `autoupdate.py`: opt-in night installs (3 to 6 local time from the browser's time zone,
45 min without clicks, nothing busy, once a night, never when Going online is "Nothing"). Open tabs switch to the
update screen when any update starts. Later: an installer for Windows instead of Docker (around Stage 8).

## Video (v0.8.0)
Stage 5. Chosen 2026-11-30 after checking what runs on a 3090 in ComfyUI 0.46 with no custom nodes: **Wan 2.2**
(Apache 2.0, no content filter, the largest LoRA library on Civitai). Newer open models (LTX-2.x) are recommended with 64 GB RAM
and carry licence conditions; Wan 2.5+ are closed. Files: Comfy-Org/Wan-2.2 (fp8 14B halves, the 4-step
lightx2v LoRAs, UMT5 fp8, Wan 2.1 / 2.2 VAE). Code: `backend/burrow/video.py`, UI `frontend/src/pages/Video.tsx`.
- **Animate** (image-to-video 14B): the clip starts from a gallery picture, so character LoRAs (SDXL) never need to
  work in video. Two KSamplerAdvanced passes (high-noise half, then low-noise half), cfg 1 with the speed-up LoRAs.
- **Fast** 480p (4 steps) / **HD** 720p (6 steps), same seed. Sizes keep the picture's shape at the trained area.
- **From a description**: draws a first picture through the normal picture queue, then animates it. Or Text to
  video 14B / Light 5B straight from words.
- Video LoRAs: Civitai versions with high + low files go on the matching half (named high/low/HN/LN); one file goes on both.
- Safety: chat model put away, parked picture model let go, 6 GB free RAM wanted before start, clip stopped if free
  RAM stays under the floor; `hold` keeps chat and pictures off the card meanwhile.
- v0.8.2 (first real test on Ben's PC): ComfyUI's pinned-RAM staging filled the 24 GB WSL machine. ComfyUI now starts
  with `--fast-disk` when total RAM is under 48 GB (setting `comfy_fast_disk`: auto/on/off), and is restarted that way
  before a clip if needed; the clip guard needs 3 low reads in a row.
- v0.8.3: Fast clip took ~3 min and looked slow-motion (known lightx2v effect). "Livelier motion" (default on): 2 extra
  steps on the plain high-noise model at cfg 3.5 first, then the speed-up halves (Fast 2+2+2, HD 2+3+3).
- v0.8.4: NO_TALKING negative unless the words ask for mouth actions. v0.8.5: engine `wan22_i2v_remix` (Civitai model
  2003153, I2V v3.0 high/low fp8, lightx2v baked in: `baked` = 4/6 steps, cfg 1, no speed-up LoRA, no lively steps).
Later: longer clips by chaining the last frame, first + last frame clips, a "make a clip" tag the chat model can
write in stories, MP4 export, frame smoothing (interpolation), clips in backups and in Space used, and a GGUF option if RAM turns out to be tight.

## Characters from a picture (v0.7.12)
New character → Start from a picture runs SmilingWolf/wd-swinv2-tagger-v3 (ONNX, CPU only, downloaded once to
models/tools) and keeps only look tags (hair, eyes, body, clothes) for "Appearance for pictures"; pose, mood,
background and nudity tags are offered as add-back buttons. Character tags the tagger recognises become the known
tag and name. Later: "Make a character from this" on any gallery picture, using the uploaded picture as a
reference (IP-Adapter), and training a LoRA from 15-30 of your own pictures tagged the same way.

## Two or three people in one picture (v0.7.11)
Regional prompting with ComfyUI core nodes only (no custom nodes): the canvas is split left to right in the order of
`who`, each part gets a `ConditioningSetMask` with only that person's look and line, and the shared scene is kept
everywhere at half strength. A person's trained LoRA is not loaded on the whole picture: after the first pass, their
part is redrawn (denoise 0.5, `SetLatentNoiseMask`) with their LoRA. ComfyUI's per-prompt LoRA "hooks" would be the
neater way, but they don't work with its dynamic VRAM (the default since 0.4x), so Burrow doesn't use them. Face
touch-up matches each face to a person (left to right) and redraws it with only their look and LoRA. 

## Two-person pictures that work (v0.7.19)
- **Pose guide** (optional, SDXL): ControlNet OpenPose (Laxhar/noob_openpose for Illustrious / NoobAI / JANKU,
  xinsir/controlnet-openpose-sdxl-1.0 for other SDXL), a 2.4 GB helper download offered the first time. Nine
  ready-made poses drawn by `pose.py`, or a pose read from any picture with DWPose (YOLOX + dw-ll ONNX on the CPU,
  335 MB, downloaded once). With a pose, each person's part of the picture is their stick figure's body shape.
- **One in front, one behind**: body-shaped parts where the front person keeps all of theirs.
- **Fix each person**: after drawing, each body (found on the CPU with DWPose, or the planned part) is cropped,
  repainted at denoise 0.45 with only that person's words and LoRA (front person last), and blended back.
- **Automatic things to avoid** by who is in the picture (`images.auto_negative`), saved with each picture.
- Trained looks of characters who aren't in a group picture are left out; a person's own LoRA is a little softer (×0.85).
- **Make 4 to choose from**, swap sides and "X in front" on chat pictures; click a small one to show it big.
Later: per-person poses for three people from the chat, an IP-Adapter reference per person.

v0.7.22 took the pose guide, "one in front", swap sides, fix each person and the automatic redraw off the page (the
code stays). The DWPose body count misses overlapping people, so the redraw threw away good pictures. Next: a lasting
way to keep two trained characters right in any pose (see the next section once it's chosen).

## Two people in two steps (v0.7.23)
Chosen after researching how people make consistent AI comics (Civitai workflows, r/StableDiffusion, model cards).
- **Scene first**: one prompt with the people count and both looks, no character LoRAs or trigger words, drawn as a
  batch of 4 (setting `scene_tries`). DWPose counts the people in each; the closest to the right count is kept, the
  rest are saved hidden (`other_tries`).
- **Who is who**: bodies found with DWPose; each body crop is read by the WD tagger (CPU) and matched to the look
  whose own tags (not shared ones) it shows most (`images._look_scores`). Falls back to left to right.
- **Each person repainted** with only their look and LoRA (`_fix_people`, given bodies), only when everyone was found.
  When bodies overlap too much to be found, faces are matched by colours instead (`_owners_by_colors`).
- Setting `people_two_pass` (on). Off = the older one-drawing way with left/right parts.
- v0.7.24: setting `quick_test` (Images page): one drawing, no repaint or touch-up, for fast checks.
- v0.7.25: a person whose hair tags the tagger doesn't see is repainted at `STRONG_DENOISE` 0.68; automatic text and censor words to avoid (text only when no manga/comic/panel words).
- v0.7.27: one thinking timer (in the reply bubble only; stops on "thinklong"); group-aware message box placeholder.
- v0.7.26: speech bubble lettering (`lettering.py`): comic/manga/bubble prompts get `blank speech bubble` (setting `blank_bubbles`); "Add words" finds bubbles on the CPU, wipes scribbles and fits words in Comic Neue / Bangers; saved as a new picture (`lettered_from`, `letters`). v0.7.29: clicked shapes must look like a bubble (flat white, round, outlined, not mostly on the picture's edge; thin bridges snipped by opening) or Burrow draws one. Later: the chat model could suggest each bubble's line from the story.
Later: try the Anima model (2B, tags + sentences, said to keep people apart better) as a second picture model.

## LoRA training (v0.7.0)
Stage 6. A character's locked look becomes practice pictures (24 by default, different framing, angles, expressions
and places), you untick the bad ones, captions are written from the tags Burrow drew them with, and kohya-ss
sd-scripts trains an SDXL LoRA (rank 16, alpha 8, UNet only, cached latents and captions, bf16, 8-bit AdamW) while
the chat and image models are put away. The LoRA is attached to the character (`characters.trained`) and added with
its trigger word to every picture of them. Later: your own uploaded pictures with automatic booru tagging (WD14),
Flux / Z-Image training, keeping the best checkpoint from partway through, and a sample picture every few hundred steps.
v0.7.31: the opt-in outfit mix (`outfit_for`) now rotates usual / other / partly / fully undressed evenly, so every
clothing state is really in a 24-picture set (before, some never came up). Clothing stays its own caption tag. Off
for looks that read as underage (`minor_coded`).

## Pictures in chat (v0.6.0)
The first part of Stage 4. The chat model writes `<picture who="Name">tags</picture>` and Burrow draws it after the
reply, inline, with live previews, Redo and a **Draw this** button on every reply. A **Pictures** switch per chat
(default on when an image model is installed) and a picture-model pick. Named characters reuse their saved look and
locked-look LoRAs. Next: reference images (IP-Adapter) for characters without a LoRA, and a per-project picture style.

## Artifacts and pick lists (v0.5.3)
Claude-style artifacts: web pages, small apps, mockups, SVG, Mermaid diagrams, Markdown documents and code open live
in a side panel (sandboxed, no network), with versions, Copy, Download and Open in tab. Pick lists turn options into
buttons, and HTML idea boards can send a pick back with `burrow.send()`. Optional switch to the recommended Coding
model for building jobs, and back afterwards. Later: let artifacts show pictures Burrow made (Stage 4), edit an
artifact's code by hand, and a "together" mode once small builder models are good enough.

## Faster swaps and Storage page (v0.5.2)
The first part of Stage 3: the image engine is parked in RAM instead of closed, the next model is preloaded into spare
RAM, a RAM watchdog lets go of warm models before the PC runs low, and the top bar times every swap. Since v0.6.10 the
image engine also stays running when the model itself doesn't fit in spare RAM, and big chat models are partly preloaded. Settings → Storage
shows each location, its drive type, size, free space and a speed test, with steps to move Docker's disk to a faster
drive. Later: a choice to keep models in a separate Windows folder (slower) if C: fills up, and measured swap times
over several runs.

## Recommended setups (v0.4.1)
A "best models for your card" list for each kind of project (all-rounder, stories, anime, realistic, coding, and a
video preview), standard or uncensored, installed in one click. The list (`backend/burrow/recommendations.json`) is
fetched from GitHub daily, so it's updated without app releases; Claude reviews it monthly for new models. Later:
recommended LoRAs once Stage 4/6 land, and a "together" mode (chat + pictures side by side) once Stage 3 adds GGUF
image models.

## Ideas list (from v0.5.1)
Ben approved a list of 24 improvements on 2026-11-29. They ship in small batches:

| # | Idea | Status |
| --- | --- | --- |
| 1 | Character cards with a locked look (portrait + model, style, LoRAs, seed) | ✅ v0.5.1 |
| 2 | One-sentence character maker | ✅ v0.5.1 |
| 6 | Director's note | ✅ v0.5.1 |
| 7 | Import SillyTavern / Chub character cards | ✅ v0.5.1 |
| 23, 24 | First-run tour and built-in guides for every feature | ✅ v0.5.1 (new guides added with each feature) |
| 3 | Lore book: notes that are only sent to the AI when their keywords come up (card lore imports into it) | ✅ v0.5.4 |
| 4 | Chapters inside a project, with recaps | ✅ v0.5.4 |
| 5 | Group scenes with several characters | ✅ v0.5.4 |
| 8 | Gallery filtered by character and by words, "use these settings again" | ✅ v0.5.5 (pick many at once to delete, favorite, save or tag: v0.6.3) |
| 9 | One-click fixes: repaint an area, upscale, face / hand fix | ✅ v0.5.5 (face and hand fixes are "paint over it and redraw"; fully automatic face detection needs an extra engine add-on, later) |
| 10 | Plain English → prompt helper (tags or sentences, to suit the model) | ✅ v0.5.5 |
| 11 | "More like this" and small-change variations | ✅ v0.5.5. Pose from a photo needs ControlNet models and an engine add-on: later |
| 12 | Saved outfits and expressions per character | ✅ v0.5.5 |
| 13 | Image queue with time remaining | ✅ v0.5.5 |
| 14 | Read aloud with a voice per character | ✅ v0.5.8 |
| 15 | Talk to type | ✅ v0.5.8 (on phones the browser only allows the mic on https pages; the phone keyboard mic works) |
| 16 | Always-on memory bar with "Free memory now" | ✅ v0.5.6 |
| 17 | Downloads: pause, resume, queue, disk cleanup | ✅ v0.5.6 |
| 18 | Model speed test and favorites | ✅ v0.5.6 |
| 19 | One-click backup and restore | ✅ v0.5.7 |
| 20 | PIN lock and blur pictures | ✅ v0.5.7 |
| 21 | Use Burrow from your phone on home Wi-Fi | ✅ v0.5.7 |
| 22 | "Copy for Claude" button for errors | ✅ v0.5.7 |

All 24 are done as of v0.5.8. Still to come from this list: "Illustrate this scene" (Stage 4), pose from a photo,
and automatic face and hand fixing (both need ControlNet / detection add-ons for the picture engine).

## Story tools (v0.5.0)
Versions/branching, search (Ctrl+K), pins, AI-suggested story facts for project notes, text-file notes, export
(book page / Markdown / text) and word count. Next in this area: "Illustrate this scene" with locked character looks
(being built together with character cards in the ideas thread, as Stage 4).

## Layout and projects (v0.4.0)
Claude-style layout (blank chat on launch, foldable sidebar, rounded message box), **projects** with shared
instructions, cast and notes, **automatic summaries** for long chats with a memory ring, live progress steps and a
Think switch. Later ideas: search across chats, pin chats, upload text files as project notes, and per-project
picture styles once Stage 4 lands.

## Reliability (v0.3.5)
A bug hunt between stages: download retries and resume, cut-off file protection, disk-full messages, expired Civitai
links, update rollback, stuck-update detection, chat/picture engine crash messages. Still open: Docker Desktop's
disk can look emptier than your real C: drive (Burrow can't see the real free space from inside Docker). Downloaded
files are checked against their published checksums since v0.8.1.

## Stage 3 plan (next)
- ✅ Swap back faster: park the picture engine in RAM instead of restarting it, and preload the chat model while
  you look at pictures (v0.5.2).
- Show a live "what's on the graphics card" panel (chat model, image model, LoRAs) with one-click unload.
- Check system RAM too (Docker/WSL gets half your RAM by default) and warn before big Flux-class models. (RAM
  checks and the "give Burrow more RAM" tip shipped in v0.5.2; the Flux warning is still to do.)
- Learn real VRAM use per model after the first run, instead of estimates.
- GGUF image models (Flux / Z-Image in 6-8 GB) so a 12B chat model and pictures fit side by side.

## Stage 8 plan: local coding agent (after Stage 7)
Ben's goal is to see how far local models can be pushed (he keeps using Claude for real mod work meanwhile). The
agent lives inside Burrow:
- **Open a project folder** and read, search and edit its files, showing each change before it's saved.
- **Run commands** (build, test, git) in a **sandboxed runner**: a separate container that can only see that one
  folder, with an approval prompt before each command and a Stop button. It must never be able to touch the rest of
  the PC, and it goes through Burrow's VRAM fit checks like every other model.
- **Fix its own errors**: read the build or test output, change the code and try again, with a cap on retries so it
  can't loop forever.
- **Pick the best local coding model at that time.** Honest note: models that fit in 24 GB are clearly weaker than
  Claude at long multi-step agent work (they lose track, repeat steps or give up). So this stage starts by testing the
  current best local coding models on real tasks and putting the winner in Recommended setups, and the agent is built
  to work in small, checked steps that suit smaller models.

**Flagship test case: a Minecraft mod, end to end.**
1. Write the mod's code (loader and Minecraft version picked when we start).
2. Build it in the sandbox (Java + Gradle) and fix build errors on its own.
3. Export the result as a ZIP, or publish it to GitHub with one click.
4. Make HTML design pages that preview the mod's items and blocks, with pixel-art textures or simple 3D renders,
   opened in the artifacts panel.

## Notes for Stage 6 (LoRA training), from Ben's earlier setup
- First LoRA: **Daichi** (trigger word `daichi_cafe`), use at strength 0.8 (0.6 if it looks stiff).
- Settings that were planned: SDXL base (JANKU v7), network rank 16 / alpha 8, learning rate 0.00007, batch 2 with
  gradient accumulation 2, 1500 steps for 15-25 images, resolutions 768 and 1024, cache latents on, flip off.
- Needs 15-25 varied pictures of the character (Burrow's gallery + character looks can help make them).
- Trainers dislike spaces in model file names: copy or link the base model to a name without spaces.

## Manga Colorizer (v0.90.0)
Colours black-and-white manga pages or whole chapters with FLUX.2 Klein 9B and a manga colouring LoRA, keeps the
original lines and lettering, keeps colours the same with references or saved characters, page 1 first with a
before/after slider, downloads as .cbz/.zip/PDF. Plan: docs/plans/manga-colorizer.md. Later: an SDXL ControlNet route
for very small cards, and checking it on a real graphics card.

## Ideas parked for later
- (Private web search for chat models was built in v0.10.1, see "Web search and talk-first coding" above.)
- (Voice, phone access and the lorebook moved to the ideas list above.)

## Things to get right in later stages (from the v0.7.5 check-up)
- **Stage 5 (video):** the gallery, small previews, backups and "space used" all assume still PNG pictures. Videos
  need their own preview pictures, a time limit longer than today's 45 minutes per job, and backups that can skip
  videos (they are large).
- **Stage 7 (Windows app without Docker):** today Burrow leans on Linux and Docker for reading free memory, stopping
  engines, updating, shutting down, phone access and saving into the backup folder (which then gets a real
  "Browse…" folder picker). Each needs a Windows version, and the updater has to be rebuilt.
- **Stage 8 (coding agent) and web search:** today the Docker container is the fence around anything Burrow runs. A
  Windows app loses that fence, so the agent needs its own (one project folder, a yes/no for every command). Text
  from web pages must be treated as reading material only, never as instructions the agent follows.
- **Very long chats:** every message is redrawn while a reply streams in; redraw only the message that changes.
- **Search and gallery filters** read everything each time; add a proper search index when libraries get big.
- **Lore and the director's note** sit at the start of what the AI reads, so changing them makes it re-read the
  whole chat. Moving them near the end would make the next reply start sooner.

## Privacy and security (v0.8.1 check-up), still open
- **Burrow can control Docker** (needed for Update, Shut down, phone access and the backup folder). That is a lot of
  power for one app; the Stage 7 Windows app should replace it with a small, limited helper.
- ~~Phone access uses plain http~~: a secure (https) phone address came in v0.16.0.
- **Locked backups**: an optional password that encrypts backup files.
- **Civitai searches** still send your Civitai key (it is needed to see some models). Update checks no longer do.

