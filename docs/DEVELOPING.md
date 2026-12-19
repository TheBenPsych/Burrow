# Developing Burrow

## Layout
```
backend/burrow/      FastAPI app (Python 3.12)
  main.py            HTTP API + serves the built UI. From v0.98.0 four route groups live in their own files and are
                     added with app.include_router: web_settings.py (Settings), web_library.py (characters and
                     projects), web_pictures.py (picture models, making pictures, gallery), web_models.py (installed
                     models, Hugging Face, downloads, recommended setups). They import shared helpers from main;
                     main re-exports the names other modules import from it (start_image_job, ImageJobIn, ...)
  editor.py          picture editor; v0.98.0 two engines (ENGINES: "qwen" Qwen-Image-2.1, "ideogram" Ideogram 4.6 Dev
                     for changing one picture: Magic Prompt -> reference latent -> 12 steps -> Snapback). Ideogram
                     node classes are found in the engine's /object_info by shown name (ideo_nodes) and filled by
                     input type (_fill), so renamed nodes still work. Its HF repo is gated (resolve_paths, terms URL)
  cutout.py          cut-outs: BiRefNet v2 in the picture engine as a small engine_jobs kit (v0.98.0, 3.3 GB room
                     check), BiRefNet lite ONNX on the processor as the fallback; never waits on the event loop
  templates.py       v0.99.0 runs the picture engine's own workflow templates: page format -> engine format
                     (sub-graphs opened, notes/reroutes dropped, bypass passed through, widget values matched to
                     /object_info input order with the seed's "control after generate" skipped, fixed switches
                     settled, unused outputs pruned); set_input/find by class or title; page_text reads a note
  longclip.py        v0.99.0 FastPAN2 long clips from video_fastpan2.json; the chat model writes the caption with
                     the template's own rewriter policy (the 16 GB caption model is skipped); 2-second test clip
                     first (fastpan2_test setting), RAM watched every second, max length from what the test left
  shape3d.py         v0.99.0 TRELLIS.2 (template 3d_pixal3d_trellis2_image_to_model.json, switch set to TRELLIS)
                     and the Direct3D-V3 detail pass (its template's loader files become a kit); figure.py picks the
                     model and writes .stl and .3mf (meshkit.write_3mf)
  moretools.py       v0.100.0 more chatfirst.JOBS (ringtone, gif, photo_fix, mc_pack, app, letter, trip, meals; the
                     job gets "_cid"), and redo_last: page_job/make_song/make_clip are wrapped to save the chat's
                     settings.last_job, which "again but darker" reruns with the change worked in
  library.py         v0.100.0 GET /api/library: pictures, clips, tracks, Video-and-audio items and 3D models in one
                     newest-first list (each source in try, so a missing table shows nothing)
  modelalerts.py     v0.100.0 weekly Inbox card per new recommended model that fits and isn't installed (first look
                     only learns the list; off with online_checks=off; BURROW_MODEL_ALERTS=off in tests)
  lighthelper.py     v0.98.0 lighter text reader (fp8) for picture families that have one: fetched after a normal
                     picture, tested once with the same seed (two scratch pictures, grey difference <= 0.06), kept
                     or dropped; recipes.json helpers carry "light_of"; setting light_text_reader
  llm.py             starts/stops llama-server as a child process (one model at a time); "faster replies"
                     (speculative decoding: draft-mtp or ngram-mod, retried without on failure)
  attachments.py     pictures and files sent with a message: saving (Pillow, pypdf, docx/odt/epub), FILES block with
                     BM25-picked chunks; llm.vision_file + main._picture_reader turn on --mmproj when needed
  designer.py        v0.87.0 Pixel Designer: textures / block models / buildings as JSON drawing steps from the chat
                     model, picture-model drafts, look-and-fix rounds (previews sent to a model that sees), check()
                     memory check (each model fits the card + RAM to swap), design sheets (kind "sheet", children),
                     design_request() routes chat asks; data/designer/<id>/design.json
  colorize.py        v0.90.0 Manga Colorizer: books in data/colorizer/<id>, FLUX.2 Klein + colouring LoRA through
                     engine_jobs, merge() lays the colours under the original page's own lines (/api/colorizer, router)
  config.on_loop     v0.90.2: plain (non-async) route handlers run on helper threads, where asyncio.create_task fails.
                     Anything that starts a task (job managers' start, downloads._add, config.background) is wrapped
                     so it runs on the app's loop from any thread. Wrap new job managers the same way
  compare.py         Compare two models: one message, both replies, votes (/api/compare, router)
  modeltest.py       v0.84.0 Test models: assets/modeltest_bank.json on several models one at a time (swapper, fit checks),
                     timings + memory, coding answers run against hidden tests in the sandbox (_modeltest folder),
                     optional selfcheck quick set; results data/modeltests/*.json + logs/modeltest-latest.md
  openai_api.py      Let other apps use Burrow: OpenAI-compatible /v1 (off by default, key needed, router)
  tls.py             Secure phone address: home certificate + https front door on 7443 (/api/tls, router)
  writing.py         Write page: manuscripts and AI help on a passage (/api/writing, router)
  you.py             About you: personas, memory across chats, quick replies, Write my line (/api/you, router)
  sampling.py        per-reply sampling: model file / family / standard settings, story floor, DRY "stop repeating"
  toolfix.py         v0.92.0 every tool call is repaired (JSON slips, names, types) and checked against its tool before
                     it runs (llm.complete_tools); a call with problems goes back to the model (retry_note), not run
  resume.py          v0.92.0 unfinished pictures/clips/training noted every 3 s (setting unfinished_jobs); on start they
                     become one "Carry on?" card (/api/resume, frontend CarryOn.tsx)
  memfit.py          v0.92.0 measured peak picture-engine memory per picture/clip setup (Tracker), used by the fit check
                     (adjust: higher counts at once, lower after 2 runs, plus margin)
  facematch.py       v0.93.0 face match score 0-100 on the CPU: CCIP (deepghs) for drawn faces, YuNet+SFace (OpenCV
                     zoo) for real ones; references = portrait, locked look, look bank. images._face_check/_face_match
  lookbank.py        v0.93.0 well-matched kept pictures per character (setting look_bank); inbox retrain offer at 30
  looktune.py        v0.93.0 trained-look strength per picture model (trained.by_model), from 4 scratch test pictures
  usuals.py          v0.94.0 usual answers: 3 same picks on a choice card (key = its options) -> used without a card
                     (chatfirst._ask_choice, card kind "usual" with Change); /api/usuals, Settings → Chat
  bestmodel.py       v0.94.0 best installed model per job (coding, writing, quick) from Test models runs; used by
                     jobswitch.builder and jobswitch.writer; /api/best-models
  (v0.95.0)          desktop.update_picture_engine: newer ComfyUI (COMFY_VERSION) to comfy-portable.new, load-tested,
                     swapped in on next start, first picture is a trial (comfy.ensure_started rolls back on failure).
                     video.sparse_*: Spark Attention found via object_info, timed vs plain, kept if 10% faster.
                     music LONG kit (music_long): ACE Music V1 Flash, flash_workflow + fill_defaults.
  (v0.96.0)          goals.py: time limit (minutes_in, extra.minutes/used), work_notes + LOOKUPS memo, proof per step
                     (_evidence/_mark_proof/proof_lines), finish sent back once; /api/goals/{id}/tell, main._told_goal.
                     agent.KINDS + ask_rules (setting ask_rules) override ask_level per kind of action.
  watch.py           v0.96.0 videos/recordings in chat: /api/conversations/{cid}/media upload + player, study() timeline
                     (<aid>.txt: speech, sound_notes, frame lines via the vision chat model), look_closer tool
  clipcheck.py       v0.96.0 clip self-check (motion, askcheck tags, facematch on frames); video.py redoes Fast clips
                     once. chatfirst.shot_list + card kind "shots" for 10/15 s clips
  pagecheck.py       v0.96.0 html artifacts opened offline in Playwright at 390 and 1366 px (main._page_check card)
  subs.py            v0.97.0 repeating charges from spending + bank statement CSVs (read_statement, find, card buttons)
  askall.py          v0.97.0 one question across chats, files, notes, calendar, to-dos, spending, drafts, pictures
                     (search_my_things tool, /api/ask-all for the Ctrl+K box); websearch.both_sides for Research
  meshkit.py         v0.96.0 also fit_report (two parts' gap/overlap) and drawing_svg; /api/3d/print/fit, /drawing
  comfy.py           starts/stops ComfyUI as a hidden child process, queues workflows, follows progress
  families.py        image recipes (loaded from recipes.json + /data/recipes/*.json), VRAM estimates,
                     workflow builder (API-format graphs), styles and prompt composing
  images.py          picture job queue, gallery saving, helper-file checks
  vram.py            automatic swapping between the chat model and the picture engine (+ the "activity" banner)
  warm.py            keeps models warm in RAM (parked image engine, preloading into the page cache, RAM floor checks)
  storage.py         Settings → Storage: locations, drive type, sizes, speed test
  host.py            Linux vs Windows (v0.32): starting/stopping engines, RAM and drives, desktop folder choices
                     v0.54.0: shared_home() (C:\ProgramData\Burrow, named by burrow-install.ini next to Burrow.exe when
                     installed "for all users"), engines_dir(), shared default models folder
  sharing.py         v0.54.0 one Burrow for every Windows account: prepare() (launcher, before config) moves this account's
                     engines/models into the shared folder (dedupe by name+size, never overwrites, icacls /reset), uninstalls
                     the old per-user copy (HKCU uninstall key), hands an old per-user copy over to the shared one (HKLM),
                     running/<user>.json = who else has Burrow open (updates wait). Data folder is never touched
  catalog.py         v0.54.0 .burrow-models.json in the models folder: db.upsert/delete_model note models there; on start
                     adopt() gives another account's downloads their full details
  cleanup.py         Settings → Space used and clean up: total breakdown, "safe to clear" (Docker build cache and old
                     burrow.app=1 images via the Docker socket, download leftovers, ComfyUI temp, in-container caches)
                     and "your things" (models, pictures, backup copies, voice files: only with confirm="delete")
  civitai.py         Civitai search / model info (API key only ever sent to Civitai's own host)
  safetensors_info.py reads .safetensors headers to tell checkpoints, diffusion models, LoRAs and helpers apart
  fit.py, gguf.py    VRAM estimates (reads GGUF metadata)
  hf.py              Hugging Face search + file grouping
  recommend.py       recommended setups: loads recommendations.json (bundled, or the newer copy fetched daily from
                     GitHub main), picks the GPU tier, one-click install with fallbacks (see docs/RECOMMENDATIONS.md)
  extras.py          v1.2.0 Models → "Video, voice & more": every non-chat, non-picture model (video engines, voices,
                     music kits, editor, talk, colorizer, 3D, helpers) with status + one install route that calls each
                     tool's own installer. A new tool with models must add itself here (and to test_extras.py)
  downloads.py       background downloads with resume
  artifacts.py       the artifact / pick-list format taught to the model (PROMPT), a parser (mirrored in
                     frontend/src/artifacts.ts) and the "is this a building job?" guess
  images._prompts    two or three people (pictures.split_people / _group_params, or 2-3 picked characters): one region per
                     person (families.region_spans/region_mask, ConditioningSetMask; a person's own LoRA only in a
                     masked second pass), face touch-up matched per face (images.face_owners). Setting split_people
  pose.py            two-person pictures: ready-made OpenPose stick figures (PRESETS), drawing them, body-shaped masks
                     (silhouettes), DWPose on the CPU (yolox_l + dw-ll_ucoco_384 ONNX from yzd-v/DWPose, downloaded once to
                     models/tools/dwpose) to read a pose from a picture and find each body for images._fix_people.
                     The pose guide itself is a ControlNet helper (recipes.json openpose_noob / openpose_sdxl, kind controlnet)
  faces.py           face touch-up: finds small faces on the CPU (YOLOv8 ONNX from deepghs/anime_face_detection,
                     downloaded once to models/tools; fallback = OpenCV cascades that must agree, incl.
                     assets/lbpcascade_animeface.xml, MIT, by nagadomi). images.py redraws them (_touch_up) with
                     the ImageCrop / FeatherMask / ImageCompositeMasked branch of families.build_workflow
  pictures.py        pictures in chat (Stage 4): the <picture> tag format taught to the model (PROMPT), parser
                     (mirrored in frontend/src/pictures.ts), message_pictures table, "Draw this", Redo
  training.py        LoRA training (Stage 6): practice pictures from a character's locked look, picking, captions from
                     the tags Burrow drew them with, kohya-ss sd-scripts (sdxl_train_network.py) as a child process with
                     progress parsed from its tqdm bar, cancel, RAM watchdog; result attached as characters.trained
  known.py           known characters: bundled Danbooru tag list (assets/danbooru_tags.csv.gz, filtered from
                     DominikDoom/a1111-sd-webui-tagcomplete, MIT): /api/tags/search autocomplete, find_in_text (names
                     in a message -> exact tag, used by pictures / prompt helper / character maker), escape() for
                     ComfyUI brackets, change_wins() (asked-for clothes beat a character's usual outfit)
  lettering.py       speech bubble lettering: blank_bubbles() asks comic pages for empty bubbles (images._prompts),
                     find_bubbles / bubble_at (OpenCV, CPU), fit() wraps words to the bubble's shape, render() with
                     Pillow and the bundled OFL fonts in assets/fonts (Comic Neue Bold, Bangers). UI: Lettering.tsx
  tagger.py          Start from a picture: WD tagger (SmilingWolf/wd-swinv2-tagger-v3, ONNX on the CPU, downloaded once to
                     models/tools), keeps look tags only (build_look); /api/characters/describe-picture is in cards.py
  video.py           Stage 5 video clips: Wan 2.2 files (Comfy-Org/Wan-2.2) and engines, downloads, fit estimate,
                     video LoRAs (high/low halves), the workflow (WanImageToVideo + two KSamplerAdvanced, or the 5B),
                     the job queue (optionally draws the first picture via images.manager), the videos table, its API
  coder.py           Stage 8 coding helper: code projects (/data/code/<id>, metadata in /data/code-meta), tasks
                     (event list + the model's messages), the tool-calling agent loop with approvals and caps, starters,
                     ZIP in/out, HTML preview inlining, /api/code/*. llm.complete_tools streams tool calls
  websearch.py       v0.10.1 web: the private SearXNG container (burrow-search), search(), read() (public addresses
                     only), and research() for chats with the Web switch on
  coding.py          v0.41.0 coding mode: wants() spots coding messages, tune() calm sampling (no DRY), starter() /
                     note_from() official Minecraft starters fetched from raw.githubusercontent.com (cached a day in
                     code-meta/starters.json, never when going online is off), lint() + review() the self-check
                     (FIND/replace edits), safe_build / error_digest / BUILD_FIRST for coder.py's build-and-fix loop
                     v0.45.1: js_balance/js_problems (bracket check for HTML/JS and <artifact> pages, CDN and
                     cut-off warnings), open_block / continue_prompt / join_continuation (Continue and auto-continue
                     resume inside the same page and drop repeated lines). Three.js is vendored by vite.config.ts
                     (threeVendor) under /vendor/three/; frontend/src/libraries.ts swaps CDN links for it as data:
                     URLs through an import map, so previews keep their no-network CSP. Projects have a `kind`
                     ("" = before v0.45.1, story; "auto"; "story"; "assistant"); modes.is_story_chat() is the one
                     story test, and main._pick_kind sets settings.kind on an auto project chat's first message
                     (modes.story_request)
                     v0.52.0: _unknown_classes (Class.MEMBER where Class isn't imported or declared, answers with 2+
                     Java files) and js_balance on Java files. coder._build_from_chat stores settings.builds[mid] =
                     {task, project, test} on the chat; components/BuildCard.tsx draws ActionCards / BuildCard (the
                     plan or, without one, lines from change/run events) / ReplyStats. test_after: _test_in_game
                     starts mctest once the job has ended. messages.stats JSON {secs, tokens, tps, steps}: main's
                     pump() keeps each step's last event (steps_log), stamp() saves it with the reply.
  sandbox.py         the sandbox: builds burrow-sandbox:1 on request, runs each command in a fresh locked-down
                     container (container_spec) that only mounts the project's sub-folder of the data volume
  autoupdate.py      Stage 7: bundled change list (/api/changelog), the browser's time zone, opt-in night-time installs
  hold.py            "the graphics card is taken" flag: while training runs, llm.load and picture jobs refuse with a message
  jobswitch.py       optional switch to the "builder" model (recommended Coding model or one picked in Settings) and back
  selfhelp.py        v0.85.1 "where do I find X?" about Burrow itself: word match -> late note with the clicks (GUIDE).
                     Update an entry whenever its button moves.
  selfcheck.py       v0.83.1 Check chat answers: runs assets/selfcheck_bank.json (everyday questions + rules) through
                     main.chat in test chats (settings.selfcheck: agent.do pretends for tools that change things,
                     no pictures/sounds/after-reply work), writes logs/selfcheck-<time>.jsonl + selfcheck-latest.md.
                     route_of() = what the code decides per message, checked in CI (tests/test_v0830_selfcheck.py).
                     How to judge a run: docs/SELFCHECK.md
  autolog.py         v0.43.0 "What Burrow did by itself": record(kind, text, undo) + on_undo(kind, fn) handlers,
                     /api/auto/log (+ /{id}/undo). Every automatic action goes here
  selfheal.py        v0.43.0 fixes itself: recover_chat (restart with half the memory, main.py carries the reply on),
                     picture_retry (smaller after out-of-memory, images._work), loop_cut / loop_params (repeat catcher)
  health.py          v0.43.0 health check on open + every 30 min (disk, model files, engines, database), auto tidy,
                     /api/checkup (+ /run, /fix/{key}). Not /api/health: that's the app's "are you up" answer
  fixit.py           v0.43.0 plain-words errors: RULES (pattern -> sentence + action), /api/fixit/suggest and /run;
                     ErrorNote in CopyForClaude.tsx asks for every red error box
  doctor.py          v0.43.0 settings doctor: CHECKS (test + fix), each fix logged with an Undo (autolog "settings")
  safeupdate.py      v0.43.0 safety copy of the database before updates (keeps 3), self-test on a new version's first
                     start, desktop roll back to the earlier installer + skip_version
  autopilot.py       v0.44.0 models on autopilot: watch() every 5 min; away() = untouched 10 min + nothing busy;
                     tune() (fit sums, no loading) + tuned_ctx (startup.pick), note_speed from reply timings,
                     unused(), habits (after_reply / after_picture_started -> swapper.preload_images), blind taste
                     tests (run_taste_test, vote), better-model offers (recommend.newer_available -> install while away)
  inbox.py           v0.46.0 Inbox: add(kind, title, body, options, ref) + on_answer(handler, fn); answering calls
                     the handler named in ref["handler"] (agent_action, goal_answer, learn_skill)
  agent.py           v0.46.0 Burrow's own tools for the chat model: ACTIONS (make_character, remember, new_project,
                     write_document, make_song, search_web, search_my_chats, start_goal, make_tool, run_my_tool),
                     ask levels (always / big / never -> Inbox approval), gather() before the reply (main.py), Undo
                     for every change through autolog
  goals.py           v0.46.0 big goals: one runner, one goal at a time, complete_tools loop with update_plan /
                     write_part / ask_user / finish + agent ACTIONS; when_away goals wait for autopilot.away();
                     pictures drawn at the end (pictures.start_for_message on every part)
  learn.py           v0.46.0 after_reply (main.py): memory fills itself every 4 messages (helper model), repeated
                     corrections -> Inbox skill offer, project goals (progress + next step, /api/projects/{id}/goal)
  storypilot.py      v0.47.0 stories and pictures on autopilot: after_story_reply (cards from chat_looks, lore notes,
                     training and Civitai add-on offers -> Inbox), chapter_extras (story.next_chapter), keep_writing
                     (a when-away goal in the chat), best_first (images._draw, tagger flaw tags), picture taste
                     (note_picture from favourite/delete, apply_taste in images.start), writing taste (writing save),
                     test_lora (3 strengths, images.manager.listeners). Switches: sp_<key> settings
  feel.py            v0.49.0 feels like Claude: <artifact-edit> applied in main's save() (apply_edits), next-step
                     buttons (/api/conversations/{id}/next-steps, helper only), chats file themselves (file_chat after
                     the first reply, helper only, undo "chat_filed"), language (late note + /api/translate cache)
  ahead.py           v0.49.0 story "keep writing" drafted while you read (start after a story reply, take/replay in
                     main's stream loop); cancel_all on any chat, picture start; stop_all before freeing memory
  notify.py          v0.49.0 pop-up notes (/api/notify polled by App.tsx, shown with the browser's Notification)
  context.py         what goes into the model's context (chat prompt + project + summary + recent messages),
                     usage numbers for the memory ring, and auto-compaction (folds old messages into a summary)
  markdown_lite.py   tiny Markdown → HTML for the "book page" story export
  guard.py           front door: refuses foreign Host headers (DNS rebinding) and cross-site API requests
                     (Sec-Fetch-Site), adds CSP / X-Frame-Options / no-referrer / CORP headers. lock.py does the
                     Origin check for state-changing requests and the PIN. Privacy rules for new code: no automatic
                     outbound calls unless main.online_checks() allows them; never send HF/Civitai keys for searches or
                     lookups that work without them; keep secrets out of backups (backup.SECRETS) and diag reports
  pngmeta.py         strips PNG text/EXIF chunks (prompt metadata) from pictures when they are downloaded or zipped
  db.py              SQLite (+ message_versions: saved "tails" for reply versions / branching)
                      (chats, projects + notes + cast, characters, settings, installed models)
  gpu.py             nvidia-smi reader
backend/comfy_nodes/ picture-engine add-ons bundled with Burrow (v0.88.0): ComfyUI-GGUF + a vendored `gguf` reader.
                     ComfyUI gets it via extra_model_paths `custom_nodes` and `--whitelist-custom-nodes`
                     (config.COMFY_NODES); shipped by burrow.spec (as plain files) and the Dockerfile. The desktop
                     build's self-test loads it in the real engine (comfy.addon_check). See its BURROW.md to update it.
backend/tests/       pytest suite + fake llama-server, fake Hub and fake ComfyUI (checks every workflow's node
                     names, inputs and file references against ComfyUI 0.46) for running without a GPU/internet
frontend/            React + Vite UI (TypeScript)
docker/Dockerfile    UI build stage + app layered on ghcr.io/ggml-org/llama.cpp:server-cuda12-bNNNN,
                     plus ComfyUI (COMFY_VERSION) in /opt/comfyui with its own venv /opt/comfy-venv (torch cu128)
docker-compose.yml   one service, GPU reservation, volumes burrow-data and burrow-models (the Docker version is
                     optional since v0.79.0: the Windows app needs no Docker)
backend/burrow/winsandbox.py  the coding sandbox without Docker (Git bash + Python + Node + Java in the tools folder,
                     run at Low integrity in a Windows job). sandbox.native() picks it in the desktop app;
                     desktop.yml runs `Burrow.exe --self-test --offline --sandbox` to check it for real.
*.bat                Windows launchers (CRLF line endings, see .gitattributes)
```

## Click-through check (every page, every tab)
`python backend/tests/ui_clickthrough.py` (after `npm run build`) starts Burrow with the fake engines, opens every
page listed in `App.tsx` in both UI styles and clicks every `.tabs button`. It fails on a JavaScript error, the "This
page hit a problem" box, a blank page, a 500, or a tab click that changes the page part of the address. GitHub runs it
after the UI build. New pages are picked up by themselves; keep tab rows in a `className="tabs"` element so their
buttons are clicked. Needs `python -m playwright install chromium` once (or `BURROW_UI_CHROME=/path/to/chrome`).

## Run without a GPU (dev)

```bash
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements-dev.txt
.venv/bin/python -m pytest -q -n 4 --dist loadgroup backend/tests   # CI also runs this on windows-latest; Docker-only tests use @docker_only
(cd frontend && npm ci && npm run build)
# fake engine + fake Hub:
python3 backend/tests/fake_hub.py 9999 &
cd backend && BURROW_DATA_DIR=/tmp/b/data BURROW_MODELS_DIR=/tmp/b/models \
  LLAMA_SERVER_BIN="$PWD/tests/fake_llama_server.py" BURROW_HF_ENDPOINT=http://127.0.0.1:9999 \
  BURROW_STATIC_DIR=../frontend/dist BURROW_COMFY_MAIN="$PWD/tests/fake_comfyui.py" \
  BURROW_COMFY_PYTHON="$PWD/../.venv/bin/python" ../.venv/bin/python -m burrow   # http://localhost:7700
```

## GitHub checks (CI) and Actions minutes
- `ci.yml` runs on every pull request and every push to main: the Linux tests, the click-through of every page (its
  own job, next to the tests), and the tests on Windows. The tests run on every core at once (`pytest -n 4 --dist loadgroup`,
  pytest-xdist). conftest.py gives each worker a run of neighbouring test files in A-Z order (weighted by
  tests/durations.json), so the split is the same every time, and its own fake engine ports (100 apart): never hard-code
  a port. About 2 minutes on Linux.
- `desktop.yml` on a pull request is the quick check: build Burrow.exe and start it offline (about 4 minutes). The full
  check (engine downloads, coding sandbox, installer, installing for everyone and for one account) runs once per
  release, when `release-build.yml` calls it.
- They skip changes that only touch top-level `*.md` files, `docs/` or `screenshots/`. A newer push to the same pull
  request cancels the older run. pip and npm downloads are cached, and every job has a time limit.
- The repo is public, so GitHub-hosted runners are free for it. Windows minutes cost 2x and macOS 10x on private
  repos, so keep new jobs on Linux unless they really need Windows, and never add a macOS job to a private repo.
- To run the checks by hand (for example after a docs-only push): Actions tab, pick the workflow, Run workflow.

## Releases: the release train (v1.2.0)
Pull requests never pick a version number, so several threads can merge at once without clashing.
1. A pull request that changes the app adds a note in `changes/` (format in `changes/README.md`) and does **not**
   touch `VERSION` or `CHANGELOG.md`. Merge it as soon as its checks pass.
2. `release.yml` starts on every merge with a note. It waits 10 quiet minutes (a newer merge restarts the wait), then
   starts `release-build.yml`. To ship at once: Actions, Release, Run workflow, or
   `gh api -X POST repos/TheBenPsych/Burrow/actions/workflows/release.yml/dispatches -f ref=main -f inputs[now]=true`.
3. `release-build.yml` (one at a time): `tools/release.py apply` writes one CHANGELOG section from all the notes and
   the next version (the biggest `bump` wins), the full Windows build checks that exact commit, and only then the
   commit goes on main and `Burrow-Setup.exe` is published as `desktop-vX.Y.Z`. If the build fails, nothing is
   published, the notes stay waiting, and GitHub emails Ben; fix it in a pull request and the next merge retries.
4. A thread tells Ben the version only after the release is out:
   `gh api repos/TheBenPsych/Burrow/releases/latest --jq .tag_name`, and the release run's state with
   `gh api "repos/TheBenPsych/Burrow/actions/workflows/release-build.yml/runs?per_page=1"`.
A pull request that still bumps VERSION the old way is released as it is by the same workflow.

## Updating llama.cpp
Bump `LLAMA_IMAGE` in `docker/Dockerfile` to a newer `server-cuda12-bNNNN` tag, check the server README at that
build for flag changes (`llm.py` passes `-m -c -ngl --parallel --jinja --no-webui --cache-ram`), and note it in
the CHANGELOG. Also bump `LLAMA_BUILD` in `backend/burrow/desktop.py` and refresh `backend/burrow/archs.py` (the kinds
of model that build runs, copied from its `src/llama-arch.cpp`; a test fails until `archs.BUILD` matches).

## Updating ComfyUI
Bump `COMFY_VERSION` in `docker/Dockerfile`. Check the node classes/inputs Burrow uses (listed in
`backend/tests/fake_comfyui.py` → `NODES`) against the new `nodes.py` / `comfy_extras`, and `comfy/cli_args.py` for
the flags in `comfy.py`. Torch comes from the cu128 index (works on NVIDIA drivers ≥ 525 via CUDA minor-version
compatibility); the ComfyUI requirements are installed with torch pinned so they can't swap it for a CUDA 13 build.

## Adding an image model type or style
Most new types are data only: add a family to `backend/burrow/recipes.json` (defaults, base resolution, helper
files, `text_encoder_loader` single/dual + `clip_type`, optional `model_sampling` node, `guidance_node`, Civitai
`base_model_names`) and teach `safetensors_info.classify` to recognise its files. Styles go under `styles`.
Users (or Claude) can also drop override files into `/data/recipes/*.json`.

## Updating the LoRA trainer
`SD_SCRIPTS_VERSIONS` in `docker/Dockerfile` lists the sd-scripts tags to try, newest first. The trainer gets its own
venv `/opt/train-venv` that sees ComfyUI's PyTorch through a `.pth` file (its own packages come first), and
`opencv-python` is swapped for the headless build. If the install fails the build still succeeds and the training page
says the trainer is missing. Check the flags in `training.Trainer.command` against `train_network.py` /
`library/train_util.py` of the new version. Tests use `tests/fake_trainer.py` (prints the same tqdm lines).

## Artifacts and pick lists
The model writes `<artifact id="…" type="html|svg|mermaid|markdown|code" title="…">…</artifact>` and
`<choices>\n- option\n</choices>`. The parsers are deliberately forgiving (unquoted attributes, `identifier=`, MIME
types, a ``` fence inside the tag, a missing closing tag, plain ```html pages / ```svg / ```mermaid fences). Same
`id` again = a new version. HTML and SVG run in an `<iframe sandbox="allow-scripts allow-modals allow-forms">` (no
same-origin) with a CSP that blocks all network; the only way out is `burrow.send(text)` → `postMessage`, accepted
only right after a click inside the frame. Mermaid is rendered in the app (`securityLevel: "strict"`, lazy-loaded)
and shown as SVG in the same sandbox. The stand-in llama-server answers "make … page", "diagram" and "ideas" with
artifacts, so `test_artifacts.py` and UI previews work without a GPU.

## Rules
- Never commit models, `.db` files or anything under `data/` or `models/`.
- Every stage: tests pass, CHANGELOG + ROADMAP + README updated, "How to test" checklist for Ben.
- Every user-facing change: add a release note in `changes/` (see `changes/README.md`) using only these headings:
  `### Additions`, `### Changes`, `### Performance fixes`, `### Bug fixes`. Never bump `VERSION` or edit
  `CHANGELOG.md` by hand: the release train does both.
- Chat page parts that don't need ChatPage's state (files panel, chat settings, thumbs down, retry, story facts,
  attachments, next steps) live in `frontend/src/components/ChatExtras.tsx` (v0.98.0); pages/Chat.tsx keeps the page.
- Every "Get it" / install address a button calls must be listed in `backend/tests/test_get_it_buttons.py`, which
  runs the real route with only the network part of the download replaced. A new button fails that test until added.
- No emoji in the UI. Interface icons live in `frontend/src/components/icons.tsx`; picture icons (characters, projects,
  setups, guides) in `components/glyphs.tsx` (24×24, 1.8 round strokes, `currentColor`). Characters and projects
  still store an emoji; `<Glyph v={…}>` maps it to a drawing (`EMOJI` table) or shows the first letter. When you add
  a picker icon, add it to `CHARACTER_ICONS`/`PROJECT_ICONS` and the `EMOJI` table, and keep `cards.AVATARS` equal to
  `CHARACTER_ICONS` (`test_icons.py` checks this).

## v1.0 click-through check

`frontend/e2e/v1-mechanics.js` clicks every new v1.0 control (look, colours, Settings window and its 8 areas, Ctrl+B,
All tools drawer, model menu meter, Projects page, New project box, coordinator hello, threads panel, Context tab)
and prints one PASS/FAIL line each, checking what was saved through the API. Start the backend on port 7701 with
`BURROW_STATIC_DIR=frontend/dist` and `LLAMA_SERVER_BIN` pointing at `backend/tests/fake_llama_server.py` (wrap it in a
small shell script), install a fake model with `conftest.write_gguf`, load it, then run the script with Playwright.

