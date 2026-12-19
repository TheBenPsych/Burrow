# Ben's choices

Every feature list Claude has shown Ben, and what he picked. Newest first. Every thread adds to this file when Ben
answers a list, so it is the one place to check before suggesting something again.

How to read it: **Yes** means build it, **No** means don't pitch it again in the same form, **Waiting** means Ben
hasn't answered yet.

## Idea batches, batch 20 (2026-12-18) — Yes to 9, No to 1
Ben: "Find more things we need to fix or add". Shown 10 cards on the idea picker (batch 19 is the rename, from
another thread): 1 change a picture with one sentence (Ideogram 4.6 Dev edits, keeps face and framing), 2 sharper
cut-outs (BiRefNet v2, built into the picture engine; replaces blocked BEN3), 3 clips up to 20 s from one picture
(FastPAN2, test clip first), 4 start the picture to 3D tool with a detail pass (Direct3D-V3), 5 new model alerts
(weekly Inbox card, never downloads by itself), 6 faster first picture (fp8 text reader, kept only if pictures match),
7 finish the chat-first leftovers (chat tools for the other pages, one Library, follow-ups act on the last card),
8 Try it buttons in What's new, 9 every Get it button really starts (GitHub check), 10 split the two biggest files.
Checked first: no card repeats a No. Card 1 is picture editing, not the batch 4 "posters with real words" No.
Card 5 is not "drop-in model import" (batch 2 No). Fixed without asking (bugs, in v0.97.0): unplugged models drive,
Audio and video job list growth, card statements with plus amounts.
- **Yes:** 1-7, 9, 10. **No:** 8 Try it buttons in What's new. Picked 2026-12-18 with no notes.
- Then asked "Start building the 9?" on a card: Ben picked **Build them all in order** (2026-12-18).

## Idea batches, batch 18 (2026-12-18) — Yes to 13, No to 1
Ben: "Find deeper mechanics and improvements". Shown 14 cards on the idea picker: 1 face match score on every
picture (face-recognition model on the processor, auto touch-up/redraw), 2 LoRA strength tuned per character and
model, 3 a look that gets better with use (look bank, offer to retrain), 4 stops asking what you always answer the
same, 5 learns your picture taste per model, 6 tool calls that never break (engine-enforced valid tool calls),
7 exact measured memory for pictures and clips, 8 jobs survive a crash or close (resume card), 9 chat engine 1.0
(llama.cpp 1.0, expert cache, honest 1-5% on a 3090), 10 Spark Attention in the newer picture engine, 11 ACE Music
V1 Flash for songs up to 10 minutes, 12 BEN3 cut-outs for pictures and video, 13 Unlimited-SVG "Extra clean" SVG,
14 best model for each job from his own tests.
Checked first: none repeats a No (4 is not "reuse before redo"; 14 is not "effort level per thread"). Left out:
MiniMax H3 video (licence excludes the US), GPU heat guard (already built), measured chat memory (already built).
Research notes: docs/IDEA-RESEARCH.md.
- **Yes:** 1-4, 6-14. **No:** 5 learns your picture taste. Picked 2026-12-18 with no notes.
- Ben then said "Picks made and you can build" (read as batches 17 and 18), and asked whether Burrow checks new
  chat engines on update. Answer: it swapped in a new build safely but didn't test it; v0.92.0 adds the test run and
  roll back. Burrow's engine (b12973) is already newer than llama.cpp 1.0 (tagged at about b12359 on Nov 13).

## Idea batches, batch 17 (2026-12-18) — Yes to all 16
Ben asked for a deep dig into what ChatGPT and Gemini do now. Checked: OpenAI's GPT-6.3 Astra (released Dec 11, 2026,
the "ChatGPT Astra 6.3" Ben named) and December ChatGPT app changes (dots, merged Chat and Work), and Google's Gemini 4
Neon (Nov 18, 2026) plus Gemini's Task mode. Shown 16 cards on the Burrow idea picker
(https://claude.ai/artifact/G966wCQ3QvnHXDzjHVUj6M): 1 sees and hears videos (tone, speakers, sounds, looks closer),
2 ask about any video in chat (time links, player), 3 clips check themselves, 4 shot list before a clip, 5 pages
checked at phone and PC size, 6 three looks before a page, 7 3D parts that fit plus a measured drawing, 8 keep at it
with a time limit, 9 tell a running job more, 10 take over the AI's browser, 11 long jobs don't re-read, 12 proof for
"done", 13 research that weighs both sides, 14 rules for each kind of action, 15 finds forgotten subscriptions, 16 one
question across all your things.
Checked first: no card repeats a No. Card 8 is not "leave it running" (batch 2 No: it is one job, with a time limit,
only while Burrow is open). Card 14 is not "ask levels per project" (batch 8 No: per kind of action, app-wide).
Left out as already built or declined: thinking levels (auto think exists, effort level was No), GIF maker, voice
mode, scheduled automations (No), screen guides (No), next-message suggestions (one-click replies exist).
- **Yes (all 16)**, picked on the idea picker cards on 2026-12-18 with no notes. Ben then asked for a log and for
  deeper mechanics (batch 18).

## Bug hunt follow-up (2026-12-17) — Yes
Asked: should chats deleted together with their project go to the Trash for 24 hours like other chats? Ben: **Yes**.
Built in v0.90.2 (restored chats come back as plain chats; incognito chats still go at once).

## Trash for deleted chats (2026-12-16) — Yes, built
Ben's own idea, not from a list (after he deleted chats he wanted back): deleted chats go to a Trash that empties
itself after 24 hours, and he can delete them for good from there sooner. Built in v0.90.1 (Chats → Trash).

## Idea batches, batch 16 (2026-12-16) — Yes to all 8
Ben noticed Claude's recommendations and visible thinking became more descriptive and asked to bring that into
Burrow's chat. Shown 8 cards on the Burrow idea picker (https://claude.ai/artifact/G966wCQ3QvnHXDzjHVUj6M):
1 choice cards that explain themselves (context line, each option's gain and cost, why it's recommended), 2 a clear
pick with reasons, 3 says what it checked and what's a guess, 4 thinking you can read (step headings and a summary
line), 5 better thinking habits (a short how-to-think guide, fewer loops), 6 progress lines that say why, 7 explains
the why on plans and fixes, 8 one offer at the end instead of a list of questions.
Checked first: no card repeats a No (batch 15's "short answers to short questions" and batch 8's "effort level" are
not re-pitched).
- **Yes (all 8)**, picked on the idea picker cards on 2026-12-16 with no notes. Built in v0.89.0.

## Image to 3D tool (2026-12-15) — Planned, not built yet
Ben's own idea, not from a list: drop in a picture (like an anime character), an installable picture-to-3D model
turns it into a 3D model to preview and export as STL or 3MF for his 3D printer. 3D models should be another
installable model kind, like picture and video models. Ben said **plan only, don't build yet**, and keep the design
flexible. Plan and model research: docs/plans/image-to-3d.md. Building it waits for Ben's go.

## Manga Colorizer (2026-12-15) — Yes; built 2026-12-16
On 2026-12-16 Ben said "We should set this up now", so it was built in v0.90.0.
Ben's own idea, not a list: drop in B&W manga pages or a chapter folder, an installable image model colors them,
line art and text stay clean, reference pictures keep character colors the same, before/after preview. Ben asked
for a plan only, to build later. Plan: docs/plans/manga-colorizer.md.

---

## Pixel Designer (2026-12-09) — Yes, both models
Options shown: build it with both models (recommended), a chat-model-only designer, or not now. Ben picked **both
models**, and added: it should also make 3D buildings and assets, it needs a check that there's enough memory to run
both, and "what could it look like" asks should come back as design sheets, not ordinary pictures. Shipped v0.87.0.

---

## Smarter replies, batch 2 (2026-12-08) — Yes to all 8
Several jobs from one message, fix and retry by itself, long writing in a document, heads-up before big jobs, learns
from corrections, understands photos, double-checks numbers, one question card for vague big asks.
- **Also asked:** a base prompt written in the style of Claude's published app prompts, working well and efficiently
  for every chat model (not tuned only for Qwen4), and a running to-do list (docs/TODO.md) so nothing is skipped.
- **Skipped from the pitch:** a recap when reopening a chat (too close to the "while you were away" No).

## Smarter replies, like Claude (2026-12-08)

After round 1 of the chat-first test, Ben asked whether the chat model could be made "any smarter like you do for any of
these situations… as close to Claude as possible". Shown 8 changes:
- **Yes (all 8):** 1 knows what Burrow can do, 2 answer first with no filler, 3 spots blanks like NAME and asks,
  4 plans big jobs and does every part, 5 checks its own pictures, 6 never contradicts its tool results, 7 thinks harder
  only when worth it, 8 next-step buttons become real actions (kept, not removed).
- Added from Ben's screenshots the same night: search again by itself when the first search finds little, "Search again"
  searches the earlier question, every web answer lists its sources, dates compared with today, leaks and rumors
  labelled unconfirmed, official sources first.
- Shipped in v0.82.0. Ben also asked for another idea list after this batch, then a new test document.

---

## Simplify Burrow to chat-first (2026-12-06)

Ben: "too many tabs and buttons… it became less about asking the models to handle everything". Shown a plan with a
before/after mockup (https://claude.ai/artifact/N6PE2ciUk9mAPmPo6fjpqQ) and four options: chat-first with pages in
All tools (recommended), chat only with pages fully hidden, gentle tidy into groups, keep layout and only make the
chat smarter.

- **Picked:** chat-first, "just like Claude": show only what Claude shows, the model and chat handle everything, and
  option cards are fine for real choices.
- **Yes:** hide the home screen's idea buttons too ("as automated as possible and reduce button inputs; the closer
  to Claude the better").
- Rule kept: no feature is removed. Pages are hidden behind the chat and the All tools screen.
- Shipped in v0.80.0. Still to build: every page's tools in the chat, settings by asking, a fast tool picker, one
  Library page, first run with no setup pages.
- 2026-12-07 Ben: "build as much as we can then test so we have the look and feel down". v0.81.0 adds settings by
  asking, page jobs from the chat, the tool picker and the first-run card. No new list was shown, so no new picks.

## Idea batches, batch 15 (2026-12-05)

Speed for any PC, and tricks from how Claude works. Ben asked for speed-ups that work on more graphics cards, CPUs and
RAM sizes than his own, and for ideas taken from how Claude itself saves time and tokens.
- **Yes:** 1 tune-up test for any PC, 2 AMD and Intel graphics cards, 3 runs without a graphics card, 4 sizes itself
  to your RAM, 5 lighter picture files for smaller cards, 6 helper model on the card when there is room, 7 Quick draw
  for anime models (a switch), 8 side jobs get their own lane, 9 digging in its own memory, 10 several steps at once
- **No:** 11 short answers to short questions
- Built: 8 in v0.74.1; 1, 9 and 10 in v0.74.2; 7 in v0.75.1; 2, 3, 5 and 6 in v0.75.2 (4 mostly in v0.74.1). On 2:
  chat only, pictures and clips still need an NVIDIA card.

---

## Idea batches, batch 14 (2026-12-05)

Speed and token savings, round 2 (from a code audit). Picked on the Burrow idea picker cards.
- **Yes:** 1 stop Qwen4-type models re-reading the whole chat, 2 read long text in bigger bites, 3 exact word
  counting, 4 ready before you press Send, 5 thinking only as long as needed (automatic, not a per-thread level),
  6 guess-ahead tuned per model, 7 more chats kept warm, 8 newer faster maths for pictures, 9 8-bit (INT8) files made
  for the card, 10 quick finish for Fast clips, 11 half the frames, smoothly filled in
- Claude's double-check after the picks: the gains on 2, 3, 6, 8, 9 and 10 were lowered on the cards. 11 does not
  work as described (the clip model can't draw at half its frame rate, and Smoother and sharper already fills in
  frames), so it is **not being built** unless Ben asks for it in another form.
- Built: 1, 2, 3 and 7 in v0.74.1; 4, 5 and 6 in v0.74.2; 8, 9 and 10 in v0.75.1. On 8: the picture engine now has
  its own newer faster maths built in, so that is used instead of installing SageAttention 2. On 9: Z-Image Turbo
  only; INT8 files for the clip model exist only from community makers and wait for a test on a real card.

---

## Idea batches, batch 13 (2026-12-05)
20 more everyday Claude touches, shown side by side with Claude.
- **Yes (19):** Esc stops the reply, typing anywhere goes to the box, copy options, tables you can save as a
  spreadsheet, better code boxes, pretty maths, long sent messages fold, a bigger box for long writing, file cards with
  a preview, Fix it when a page breaks, page versions you can restore, research as a tidy report, each project
  remembers its model and style, new chat from inside a project, filter your chats, double-click to rename, zoom with
  Ctrl + and −, a soft sound when it's done, drag pictures out
- **No:** copy the last reply with a shortcut
- Ben's note on the done sound: off by default.
- Ben then said "Done. Build": all Yes picks from batches 11 to 13 are built as v0.74.0 to v0.78.0 (Claude style).

## Idea batches, batch 12 (2026-12-05)
20 more Claude-style everyday touches, shown side by side with Claude.
- **Yes (all 20):** retry with options, time on hover, Up arrow edits your last message, unsent text kept per chat,
  scrolling that stays out of your way, change one part of a page, drag chats into projects, recents grouped by date,
  file previews, spinner on chats still replying, friendly error cards, model loading shown in the box, continue in a
  new chat, link previews, a / menu, peek at a chat, buttons show their shortcut, back where you left off, send while
  it's still replying, Stop puts your message back

## Idea batches, batch 11 (2026-12-05)

What the Claude look is still missing (UI overhaul, "Claude style" as a switchable UI style). Picked on the Burrow
idea picker cards, each showing Claude / Burrow today / Burrow Claude style side by side. Design sheet:
https://claude.ai/artifact/MygmtddCrQHuM5QhFayVF3 (design first, build only after Ben says go).
- **Yes (all 20):** 1 a font like Claude's (Lexend kept as "Easy to read"), 2 watch it think, 3 steps fold into one
  line, 4 example prompts on home, 5 a greeting that changes, 6 picture viewer, 7 files in this chat, 8 source
  previews, 9 settings like Claude's (Capabilities switches), 10 a memory page, 11 a usage page, 12 every tool page
  matches, 13 one Customize page, 14 sidebar peeks open, 15 one kind of pop-up, 16 thumbs down teaches it, 17 a
  Claude-style welcome, 18 ideas gallery for pages, 19 more models in the model menu, 20 soft motion
- Ben's note on 10: allow importing memory from other AIs, and give a prompt to use as a handoff.

## Idea batches, batch 10 (2026-12-04)

Speed and performance. Every idea keeps the fit checks. Picked on the Burrow idea picker cards.
- **Yes:** 1 "why was that slow?" (each step timed, Fix it), 2 instant return to long chats, 3 skip repeated work while
  drawing (step caching), 4 faster maths for the 3090 (SageAttention), 5 compiled once, faster after, 6 draw several
  at once (when it fits), 7 swap while you type, 8 you always go first, 9 models on your fastest drive, 10 Windows
  speed check, 11 real speed on every model, 12 slowdown alarm, 13 snappy pages, 14 re-rolls start faster,
  15 finishing steps in one go, 18 fresh engines, 19 read aloud starts at once, 20 instant search
- **No:** 16 opens in a second, 17 fast on your phone
- Ben's note on 19: make sure read aloud is a toggle.

---

## Idea batches, batch 9 (2026-12-04)

Tidying, saving time and smarter threads. Picked on the Burrow idea picker cards.
- **Yes:** 1 tidy now, 3 finished threads shrink to one line, 4 drafts fold away, 7 storage per project, 8 clear file
  names, 11 project decision list, 12 try two ways, 13 threads ask each other, 14 ask the project, 18 project from a
  folder, 19 continue in another AI, 20 undo a whole thread
- **No:** 2 memory checks itself, 5 stuck and forgotten threads, 6 shorter project instructions, 9 reuse before
  redoing, 10 cheap drafts first, 15 quick reply from the list, 16 thread map, 17 project report and export

---

## Idea batches, batch 8 (2026-12-04)

Project coordinator and threads (batch 2 idea 21 designed in full). Picked on the Burrow idea picker cards.
- **Yes:** 1 project layout (coordinator chat left, threads right), 2 thread cards that show progress, 3 thread page
  with a live checklist, 4 "Waiting on you" stack, 5 one-at-a-time graphics card line, 6 split a big ask into threads,
  7 handoffs between threads, 8 shared project memory, 9 project library, 10 result cards, 11 set a thread aside,
  12 new thread from anything, 15 coordinator never waits for the graphics card (CPU helper model), 16 pause, stop or
  change a thread, 20 coordinator tidies up
- **No:** 13 thread templates, 14 effort level per thread, 17 board view, 18 ask levels per project, 19 new project
  setup questions
- Ben's note on 20: "Find more ways to tidy."

---

## Idea batches, batch 7 (2026-12-04)

Deeper features and UI, no games or story. Picked on the Burrow idea picker cards.
- **Yes:** 1 every tool works inside the chat (step cards), 2 edit the plan before it starts, 3 rewind to here, 4 @ to
  bring anything in, 5 smart paste, 6 trip planner, 7 shopping helper, 8 job application kit, 9 email helper (never
  sends by itself), 10 read with me (PDF beside the chat), 11 picture into layers, 12 explain any setting, 13 chat
  outline, 15 theme maker, 16 mini job window, 19 highlight to act
- **No:** 14 tabs, 17 project pinboard, 18 Ctrl + K does things, 20 people page
- Ben's note on 2: "This is massive for saving usage."

---

## Idea batches, batch 6 (2026-12-04)

New areas. Picked on the Burrow idea picker cards. Voice mode was left out (already No twice).
- **Yes:** 5 calendar and to-dos (shown when Burrow is open), 7 fridge to meals, 8 language tutor, 12 share your own
  add-ons, 15 read aloud anywhere, 17 receipts and spending, 18 forms and letters, 19 3D printing helper, 20 photo
  memories (never moves or deletes), 21 make and train a look from one chat
- **No:** 1 game sidekick, 2 build guides for survival, 3 offline Wikipedia, 4 offline docs for games and code,
  6 private journal, 9 flashcards that come back, 10 smart home, 11 add-on store for Burrow, 13 helper PC, 14 reading
  comfort, 16 keyboard-only use
- Ben's note on 21: it asks at each stage if all looks good, with the same choices as the picture and LoRA pages, but
  it all happens inside that chat or thread.
- Ben (after batch 6): next batches go deeper, like idea 21 (features that join existing tools into one flow), plus
  brand-new features and UI changes. No game ideas for now.

---

## Idea batches, batch 5 (2026-12-04)

New mechanics, no story features. Picked on the Burrow idea picker cards.
- **Yes:** 1 level designer, 2 custom Minecraft biomes and dimensions, 3 quest book maker, 4 Bedrock add-ons, 5 card
  and board game maker, 6 game UI kit, 7 effects maker, 8 Roblox game maker (nothing published without an OK),
  9 video background remover, 10 dub a video into another language (own or allowed videos only), 11 voice changer,
  12 song to sheet music, 13 scan real objects into 3D, 15 game music that loops and adapts, 16 animated intro maker,
  17 font maker, 18 translate your game or mod, 19 stream kit
- **No:** 14 music video maker, 20 game trailer maker

---

## Idea batches, batch 4 (2026-12-04)

New mechanics, no story features. Picked on the Burrow idea picker cards.
- **Yes:** 1 video studio for real videos, 2 audio cleaner, 3 scan to text, 6 print-ready designs, 7 batch picture
  edits, 8 skybox maker, 9 puppet from a picture (2D), 10 rigged 3D characters, 11 3D to sprites, 12 voice lines for
  games, 13 Minecraft server in one click (OK before opening to the network), 14 modpack maker, 15 real Windows apps and
  Firefox add-ons, 16 Discord bot maker, 18 download safety scanner
- **No:** 4 screen recording to guide, 5 posters and signs with real words, 17 shrink any model to fit, 19 simple
  mode, 20 phone alerts when jobs finish

---

## Idea batches, batch 3 (2026-12-04)

New mechanics, no story features. Picked on the Burrow idea picker cards.
- **Yes:** 1 game maker (describe a game; Burrow makes art and sound, builds for browser and Godot, playtests and
  fixes), 2 3D props and level kits, 3 motion from your phone video, 4 mods for other games (Stardew Valley, Terraria,
  Skyrim), 5 teach me mode, 6 watch or listen for me (write out, summary, chapters, questions), 7 subtitles for any
  video, 8 photo studio for real photos, 9 logo and vector maker (SVG kit), 10 3D materials, 12 GIF and meme maker,
  13 mix your own picture model, 19 PC problem solver, 20 tidy any folder (nothing deleted), 21 publish a website
  (GitHub Pages, after OK)
- **No:** 11 hum to song, 14 borrow a cloud graphics card, 15 power and cost meter, 16 share a link with a friend,
  17 profiles for each person, 18 desktop buddy

---

## Idea batches, batch 2 (2026-12-04)

Automation first, no story features. Picked on the Burrow idea picker cards.
- **Yes:** 1 checks every picture against what you asked, 2 clips come with sound (Ben: a toggle to turn it off),
  3 smoother sharper clips, 4 sticker and emote pack, 5 job line that saves swaps, 6 speed tuner for pictures and video,
  9 build it in Minecraft (Ben: also for game design in general, not only Minecraft), 10 mob maker (Ben: also for other
  games), 11 ready-to-publish mod page (Ben: never upload to Modrinth by itself), 12 tileset maker, 13 game icon pack,
  14 split any song, 15 sound pack maker, 16 duplicate finder, 17 send to Burrow from your phone, 18 try any AI project
  from GitHub, 19 import a ComfyUI workflow without nodes, 21 project helper with threads (Ben: like this Claude
  project. Left side is the coordinator chat, which can write to and discuss with the threads; threads can talk to each
  other through the coordinator; right side shows the threads)
- **No:** 7 automations in plain words, 8 drop-in model import, 20 leave it running

---

## Idea batches, batch 1 (2026-12-04)

Ben asked for ideas in batches, kept in one running doc ("Burrow idea batches", a Claude Doc:
https://claude.ai/artifact/DvBw6ezxEpYUyB5DRvcqsY). He picks on cards with Yes, No and a note on the Burrow idea picker
page (https://claude.ai/artifact/G966wCQ3QvnHXDzjHVUj6M); every batch must come as cards like that. Nothing is built
until Ben says to build.

- **Yes:** 1 faces that react (Ben's note: "make the characters look better"), 2 scene backdrop, 3 book view,
  4 editor notes in the margin, 7 picture library that sorts itself, 8 paint to fix, 9 sketch to picture, 10 live draw,
  11 feel sliders, 16 characters remember you, 18 story to short film or trailer, 20 whole Minecraft resource pack,
  21 train your own writer, 22 story from pictures
- **No:** 5 plot board, 6 split view, 12 more like this one, 13 wallpaper maker, 14 adventure mode, 15 director mode,
  17 story soundtrack, 19 story to playable game
- Ben after batch 1: keep everything as automatic as possible, or have the AI ask with option cards. Leave story
  features alone for a while (he is testing the writing). Future batches cover other mechanics.

---

## Message box + and cog (2026-12-04) — Ben's own ask

Ben: the + looked like "add an image" but opened a settings menu, which was confusing. He asked for it to work like
Claude: **+ only uploads files or pictures**, and the settings go behind a **cog** in the message box.
- **Yes (built, v0.51.2):** + opens the file picker (also on the home screen); the cog holds modes, style,
  Research, Browser and the prompt library.

---

## Improvements to what's built (2026-12-04) — Yes to all 15

Sent after v0.45.0. Ben said yes to every one and "Build".
1. Test everything button (runs each big feature once on the real graphics card, report to paste to Claude) — **Yes**
2. Tidier More menu (pin favorites, the rest folds away) — **Yes**
3. Browser inside any chat (a Browser switch) — **Yes**
4. Browser that can see the page picture — **Yes**
5. Save the browser's finds into a project's notes — **Yes**
6. Matching texture sets (ore, raw, ingot, block, tools in one style) — **Yes**
7. Tiny pixel editor, and any picture to a texture — **Yes**
8. 3D preview of a texture on a block or held item — **Yes**
9. Animated textures — **Yes**
10. Test the mod in Minecraft (start it, read the log, fix a crash) — **Yes**
11. Folder stays up to date, and a source opens the file at the right spot — **Yes**
12. Better listening (chapters, pick up where you stopped, a voice per speaker) — **Yes**
13. Share a whole story in one file — **Yes**
14. Cool-down mode when the card runs hot — **Yes**
15. Pick up a stopped coding job from its checklist — **Yes**

Shipped: all 15 in v0.50.0. Test in Minecraft runs on the desktop app only (it opens the game on Ben's screen).

---

## Qwen4 (2026-12-04) — Yes, full support

Ben shared the Qwen4 release. Options shown: full support / coding pick only / wait for an uncensored version.
- **Yes:** full support. Qwen4 becomes the All-rounder and Coding pick, with the new engine, fit checks, fast mode
  and picture reading. Uncensored stories stay on Qwen3.8 27B abliterated until an uncensored Qwen4 exists.
- Ben also asked for borrowing RAM when a model doesn't fit (added safety: only when RAM has room).
- Not adopted: an unofficial "Qwen3.8 2B" as the helper (made by a stranger). The helper became Qwen3.5 2B instead.

---

## List 2 of more automation (2026-12-04)

Sent to Ben 2026-12-04, after he said yes to all of the first automation list. Ben answered the same day and
said "build all now".

- **Yes:** 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19, 20, 22
- **No:** 1 second opinion, 4 "while you were away" note, 21 home dashboard
- **Dropped:** 18 Windows/Docker memory check. Ben: "we are not using Docker anymore" (Burrow is a Windows app now).
- **Built so far:** 3, 16, 19, 20 in v0.43.0; 2, 5, 6, 7 (and list 1's group A) in v0.46.0; 8 to 15 (and list 1's
  story group) in v0.47.0; 17 and 22 (and list 1's "feels like Claude" group) in v0.49.0.

The list as sent:

**A. Smarter on its own**
1. Second opinion: a second model checks important answers (facts, code) before you see them.
2. Inbox for questions: when a job running while you're away gets stuck, the AI leaves you a question and keeps
   going with the rest instead of stopping.
3. One timeline of everything Burrow did by itself, with an Undo button on each item.
4. "While you were away" note: when you open Burrow, a short note says what it did (jobs, fixes, downloads).
5. Projects remember their goal: each project keeps its goal and progress and suggests the next step when you open it.
6. Makes its own tools: when the AI needs a tool it doesn't have, it writes a small one in the locked sandbox, you
   approve it once, and it is saved for next time.
7. Quick answers while the GPU is busy: a small model on the processor answers simple questions instantly while a
   picture or video is being made.

**B. Better stories and pictures, automatically**
8. Learns your writing taste from your edits on the Write page and turns it into a Style by itself.
9. Learns your picture taste from the pictures you keep and delete, and tunes prompts and settings to match.
10. Picks the best of the 4 pictures by itself (you can still change it).
11. Bad-hands and bad-face check: spots broken hands, faces or eyes and fixes them by itself.
12. Finds the right add-on (LoRA) for a style or character, checks that it fits your PC, and offers it.
13. Tests a new LoRA at a few strengths and saves the one that looks best.
14. Lore book fills itself: places, people and rules from the story are added as they come up (you can edit).
15. Book covers and chapter titles made by themselves when a story reaches a new chapter.
16. Repeat catcher: replies that start looping or turn into nonsense are stopped and redone by themselves.
17. Next reply drafted ahead: while you read, Burrow quietly writes a draft of the likely next reply so it appears
    instantly (only uses the model that is already loaded).

**C. Looks after your PC and itself**
18. Windows memory check: checks Docker/WSL memory limits and offers a one-click fix when they are wrong.
19. Problem report ready to paste: when something breaks, Burrow writes a cleaned-up report (no private text) you
    can paste to Claude, with a "copy" button.
20. Settings doctor: spots settings that slow Burrow down or waste memory and offers to fix them.
21. Home dashboard: running jobs, stories in progress and suggestions on one calm page.
22. Talk in any language: replies and the app's words in your language, translated automatically.

---

## Automation list (2026-12-04) — Yes to all 26

A. The AI does the work for you
1. Big-goal mode (plans, works, checks itself, stops when done) — **Yes**
2. One assistant, every button (chat uses any Burrow tool by itself) — **Yes**
3. How much to ask you (ask every time / big things only / just do it; deleting always asks) — **Yes**
4. While-I'm-away jobs (only while Burrow is open and idle; not a timer) — **Yes**
5. Memory that fills itself (Claude-style memory you can review) — **Yes**
6. Skills it writes itself after the same correction twice — **Yes**

B. Fixes itself
7. Crash recovery with safer retry — **Yes**
8. Out-of-memory retry at a smaller size, then upscale — **Yes**
9. Health check on open — **Yes**
10. Downloads that resume and re-download damaged files — **Yes**
11. Self-test after updates, roll back by itself — **Yes**
12. Safety copy before updates (only at update time, not a timer) — **Yes**
13. Plain-words errors with a Fix it button — **Yes**
14. Auto tidy of temp files when disk is low (never pictures or chats) — **Yes**

C. Models on autopilot
15. Better model swaps offered, old model kept until you say so — **Yes**
16. Blind taste test of new models on your own messages — **Yes**
17. Fit tuner: measure each new model on the 3090, save best settings — **Yes**
18. Unused model reminder after 30 days — **Yes**
19. Learns your habits and readies the next model in spare RAM — **Yes**

D. Stories and characters on autopilot
20. Auto character cards (card, look, reference picture) for new people in a story — **Yes**
21. Auto look (LoRA) training offer once a character has ~15 good pictures — **Yes**
22. Keep writing mode with Story keeper checks — **Yes**

E. Feels like Claude
23. Next-step buttons under replies — **Yes**
24. Artifacts update in place as new versions — **Yes**
25. Chats file themselves into the right project (undo possible) — **Yes**
26. Windows pop-up when a long job finishes (only while Burrow is open) — **Yes**

---

## Deeper trained looks and uncensored work (2026-12-04)

Asked in the "Make character LoRAs work better" thread, after the family-matching fix (v0.51.0).
- **Yes:** 1 train from your own pictures, 2 training that works on the whole model family, 3 strength tester,
  4 pick the best save from a training run, 5 one character in two styles (anime and realistic), 6 reference picture
  for untrained characters, 7 LoRA finder that knows your model (Ben: pull from Civitai Red properly, that's where the
  uncensored models are), 9 best uncensored model per job, 10 body and hands touch-up plus upscale, 11 heat level per
  chat (Ben: only shown with uncensored models), 12 private vault.
- **No:** 8 scene kits.
- Shipped: 1, 2, 3, 4, 5, 7 and 9 in v0.53.0 (plus Pony source tags, more Pony names and v-prediction models, found while checking). 6, 10, 11 and 12 come next.

## More Claude-like abilities (2026-12-04)

Being built in the "Find more feature ideas" thread.
- **Yes:** deep research, data and charts in chat, AI looks up past chats, plan + checklist for long coding jobs,
  browser use, Minecraft texture maker, crash log fixer, game sprite sheets, ask your folder, listen to anything
  (documents as audio), character share packs, GPU watcher.
- **No:** scheduled tasks, quick-ask hotkey.
- Shipped: deep research, charts in chat and past-chat lookup in v0.42.0 (Research and the asked-for past-chat
  lookup already existed from v0.23.0 / v0.28.0, so these were upgrades). Texture maker, crash log fixer, sprite
  sheets (new Game art page), ask your folder, listen to anything, share packs, GPU watcher, long coding job plans
  and browser use (new Browser page) in v0.45.0. All 12 picks are built.

## Code that works (2026-12-04) — Yes to all 4
Coding mode, official Minecraft starters, self-check before code is shown, Build and check. Shipped v0.41.0.

## Eight more features (2026-12-03) — Yes to all 8
Music and sound effects, talking characters, visual novel export, Make it move on chat pictures, AI draws missing
comic panels, story map, world map, Minecraft skin and 3D figure. Shipped v0.37.0 to v0.40.0.

## Seven new features + picture suite (2026-12-03) — Yes to all 8
Story keeper, EPUB export, Change with words, look check, voices with feeling and audiobooks, longer clips, comic
pages PDF, and (Ben's own idea) an anime model plus a realistic model picked automatically. Shipped v0.34.0 to v0.36.0.
- **No:** live voice mode.

## Desktop app plan (2026-12-03)
- **Yes:** ideas 1 to 9, 11 to 16, 19, 20 (game mode, whole-PC graphics check, quick chat key, notifications,
  taskbar progress, screenshot to chat, model folders on any drive, saving to your folders, Minecraft mods on the
  real PC, start with Windows as an option that is off by default, instant first reply in long chats).
- **No:** 10 tray icon, 17 Explorer right-click "Ask Burrow", 18 scheduled backups.

## Feel like the Claude app (2026-12-02) — Yes to all
Calm sidebar, "+" menu, Claude-style replies, artifacts panel, projects, settings polish, Incognito chats, reply
Styles, automatic modes, import ChatGPT/Claude history, prompt library, research mode, Skills, Connectors, quick-open,
CPU helper model + meaning search + Smart/Fast/Writer roles, search past chats, run code for answers, make real
files, smart mini-apps, never cut off, background replies, own app window. Shipped v0.17.0 to v0.31.0.
- **No:** voice mode. **Font:** AI replies in a book-style serif, the rest in Lexend.

## Ideas from other local AI apps (2026-12-01) — Yes to all
Recommended settings per model, anti-repeat, faster replies, picture reading, file attachments, About you, Write
page, compare two models, optional OpenAI-style API, https phone address. Shipped v0.11.0 to v0.16.0.

## Coding helper (2026-11-29) — Yes
A local coding agent after Stage 7, first test case: Minecraft mods end to end. Shipped v0.10.0.

## 24-idea list (2026-11-29) — Yes to all
Character cards, lore book, chapters, group scenes, picture tools, backups, PIN lock, phone access, read aloud and
talk to type, tutorials for every feature (Ben's own idea), and more. Shipped v0.5.1 to v0.5.8.

---

## Standing rules Ben set
- Burrow never starts with Windows. It only runs when Ben opens it (2026-12-03).
- Models swap one at a time so each gets the full 24 GB, with a visible loading status. Nothing may freeze the PC.
- Characters must always look the same in every picture.
- Story pictures: text first with placeholders, then one model swap draws them all.
- Change notes group each version into Additions, Changes, Performance fixes, Bug fixes.
- Change notes, PR text and commits stay plain headlines with no adult-content details.
- No node graphs. Claude does all code, git, merges and releases; Ben gets numbered click-by-click steps.
- Burrow is a Windows app. Ben uses only the Windows app since 2026-12-04, and asked on 2026-12-06 that nothing need
  Docker (done in v0.79.0). The Docker version stays as an optional extra for other people, never in beginner steps.
- Look: "Hearth" UI, default Ember Night, Tunnel logo, Lexend font.

## 2026-12-17 · Check chat answers: retire steady questions
- Ben: stop asking what consistently works and create new unique scenarios. Yes (built v0.90.6: retired cases with
  daily spot-checks, 38 new scenarios).

## 2026-12-18 · Check results follow-ups
- Make new test questions each round as well. Yes (v0.91.2: 42 steady chat questions retired, 34 new, 3 new
  project scenarios).
- Look for further things to improve. Yes (v0.91.3).
- Run two project threads side by side on the engine's two lanes. Yes ("Yes do that idea", built v0.91.4).

## 2026-12-18 · Version 1 makeover, batch 19: a new name
Ben asked for a big version 1 overhaul in batches: name first, then logo, then the redesign. Batch 19 on the idea
picker: 1 keep Burrow, 2 Warren, 3 Inglenook, 4 Holt, 5 Hearthwood, 6 Lanternfox, 7 Talefire, 8 Emberwell, 9 Oriel.
Dropped before showing because they're clearly taken: Sett, Kindred, Kiln, Loom, Forge, Nook, Lantern, Ember,
Vellum, Tinderbox. Pick (2026-12-18): **Keep Burrow** (Ben: "Keep Burrow"). No other names chosen.

## 2026-12-18 · Version 1 makeover, batch 21: a new logo
Ten logo ideas for Burrow on the idea picker (batch 21; batch 20 is a different thread's fix-and-add list):
1 Tunnel cleaned up, 2 Lit doorway, 3 Hill with a door, 4 Chat bubble home, 5 Ember in the arch, 6 Rooms underground,
7 B monogram, 8 Rabbit peeking out, 9 Moon over the burrow, 10 Spiral down. Pick (2026-12-18): Ben likes **10 Spiral
down** "a lot" and asked for different routes for it.

## 2026-12-18 · Version 1 makeover, batch 22: spiral logo routes
1 Original smoothed, 2 Thick to thin, 3 Dots spiralling in, 4 Square spiral, 5 Ground line curls in, 6 Arch that
spirals, 7 Broken rings, 8 Down the hole, 9 Two arms, 10 Spiral badge. Picks (2026-12-18): favourites **1, 2 and 8**;
Ben asked to make them far better.

## 2026-12-18 · Version 1 makeover, batch 23: polished spirals
1 natural curve, 2 line that lights up, 3 shell, 4 shell with depth, 5 thinner as it sinks, 6 light at the bottom,
7 vortex (2 and 8 mixed), 8 vortex badge. Outcome (2026-12-18): Ben decided **batch 22 idea 1, the basic even
spiral**, is the logo ("still the best with a basic spiral"). Logo is final.

## 2026-12-18 · Version 1 makeover, batch 24: redesign directions
1 Ember evolved, 2 One box light, 3 Midnight studio, 4 Paper and ink, 5 Windows glass, 6 Floating glass, 7 Chat plus
canvas (layout), 8 No sidebar, one dock (layout). Picks (2026-12-18): **1 Ember evolved, 5 Windows glass, 6 Floating glass**
("tinker more"). Ben also wants the logo colour changed and **no yellow-orange colour theme**.

## 2026-12-18 · Version 1 makeover, batch 25: colour themes
Each shown on looks 1, 5 and 6: 1 Teal lagoon, 2 Violet dusk, 3 Ocean blue, 4 Rose quartz, 5 Moss and fern, 6 Aurora
(teal to violet), 7 Ruby, 8 Silver. Ben was unsure of all and asked what it needs. Claude recommended Teal lagoon
colour, Solid dark as the default look, Windows glass as an option, and dropping Floating glass. Ben: "let's see full
mockups". Mockups (Home, Chat with pictures, Settings, each Solid dark and Windows glass):
https://claude.ai/artifact/NK5hLbc4R921jU7XZBtjpv . Waiting on Ben: changes or "build it".

## 2026-12-18 · Version 1 makeover, batch 26: cleaner look, navigation, settings areas
Ben asked if the Teal lagoon mockups were clean and modern enough, whether there was too much colour (not enough
neutral, too much colour in the glass), and for a batch on navigation and each settings area. 22 cards:
1 cleaner and calmer (neutral charcoal, teal only as accent, fewer borders, bigger sidebar text, quiet New chat),
2 glass but quieter (grey frost). Navigation: 3 clean sidebar, 4 pin main tools, 5 slim rail that opens on hover,
6 hide the sidebar (Ctrl+B), 7 projects as folders, 8 where-am-I bar, 9 All tools as a side drawer, 10 Settings as a
window over the chat. Settings: 11 fewer areas (11 to 8), then one redesign each for 12 Look and feel,
13 Capabilities, 14 Chat, 15 Memory about you, 16 Skills and connectors, 17 Pictures, 18 Graphics card and memory,
19 Usage, 20 Storage and backups, 21 Privacy and online, 22 Updates and help.
- **Yes:** 1 cleaner neutral, 2 quieter glass, 3 clean sidebar, 6 hide the sidebar, 7 projects as folders, 9 All tools
  drawer, 10 Settings as a window, 11 fewer settings areas (8), 12-22 every settings area layout
- **No:** 4 pin main tools, 5 slim hover rail, 8 where-am-I bar
- Ben liked both 1 and 2 and wants to see more before choosing. Full mockups of both, side by side, with the picked
  navigation and settings: https://claude.ai/artifact/NK5hLbc4R921jU7XZBtjpv .
- Outcome (2026-12-18, decision card): **Build both, switch in Settings**. Solid is the default, Glass is an option.
- Later the same day Ben said: "Let's make the default glass". Glass is the default from v1.0.0; Solid is the option.
  Built in v1.0.0.
- Ben (2026-12-18, after v1.0.0): wants a no-background version of the logo, and the centre white dot can go
  ("unless you can think of how to improve it"). Dot removed everywhere in v1.0.2; Windows icon now has no background.

## 2026-12-18 · Methods check-up

Ben asked for in-depth research on whether Burrow uses the best methods and models
(report: https://claude.ai/artifact/6pjZAZVmvX2LUvBmthrc6r).
- Card "Fix the six speed problems now, and put the new ideas on the picker?": **Fix now, ideas to picker**
  (not "Everything on the picker", not "Picture engine fix only"). Built in v1.0.5.
- Ben: keep this level of research going as a regular check-in. Set up as a scheduled check-up on the 1st and 15th
  of each month.
- Still open from 2026-12-04: "reference picture for untrained characters" (Yes, never built) is part of batch 27.
- Batch 27 (11, sent 2026-12-18, waiting on picks): 1 picture check test bank, 2 reference pictures for story
  pictures, 3 scene check with the chat model's eyes, 4 train looks for Z-Image, 5 look bank offers training at 15,
  6 instant-pictures story setup, 7 clips with sound (LTX-2.5), 8 character voices with moods, 9 AI judge in Check
  chat answers, 10 planner and writer test (story, later), 11 try Anima Turbo.
- Batch 27 picks (2026-12-18 22:29 UTC, "Picks made"): **YES all 11**, no notes.
- Then asked "Build all 11 batch 27 ideas now, in order?" on a card: Ben picked **Build them all in order**
  (2026-12-18). Built in four parts: checks, same faces, new models (each asks before download), story options.
- Ben (2026-12-18, after v1.0.3): the logo inside Burrow has the right line thickness; the taskbar and every other
  icon must match it. Done in v1.1.1 (make_logo.py STROKE = 5).

## 2026-12-19 · Faster updates and releases

- Ben asked whether updates and releases could be faster. Offered a "release train" (fixes merge without a version
  number, one release bundles everything waiting, quicker checks). Ben: **Yes**, "if it can be cut further and still
  work well". Built 2026-12-19 (the release train picks its number): tests on every core at once, quick Windows check on fixes, full
  Windows build once per release, release 10 quiet minutes after the last merge.
- Ben (2026-12-19): "remove the requirement for every time a photo is being made ... That takes too long. Let's have
  it make 1 good one." Done: one draw per picture by default; "Draw 4 of every chat picture" and "Draw again when a
  check finds a problem" are off-by-default switches (all redraw passes: look, words, face, hands, scene, group scenes).
