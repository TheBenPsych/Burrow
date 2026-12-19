<p align="center"><img src="docs/brand/burrow-icon.svg" width="96" alt="Burrow logo"></p>

# Burrow

**Your own private AI studio that lives on your PC.** Chat with AI characters, write stories, and make pictures
and short video clips, all in one simple app. No node graphs, no command lines, no cloud.

> **Status:** All eight stages are done: chat, characters, the model manager, pictures with LoRAs, automatic model
> swapping, pictures in stories, video clips, LoRA training, settings and updates, and a local coding helper. Burrow is
> a normal Windows app: no Docker needed for anything (since v0.79.0). What's next is in [ROADMAP.md](ROADMAP.md).

---

## What it does today

- 💬 **Chat** like Claude or ChatGPT (it opens on a blank chat, ready to type), with replies that stream in word by word, a Stop button, edit, retry and full history.
- 🎚️ **Every model at its best**: each chat model gets the settings its makers recommend (read from the model file
  or Burrow's list), story chats gently avoid repeating phrases, and replies come faster by guessing a few words ahead.
- ⏱️ **Tuned to your PC**: long chats are not read twice (Burrow keeps what the chat engine already read and reads
  ahead while you type), side jobs get their own lane, and while you're away a tune-up measures which engine
  settings are fastest for each chat model on your own hardware.
- 📎 **Pictures and files in chat**: attach PDFs, Word files and text and ask about them, or show a picture to a
  model that can see. Long files are searched on your PC for the parts that match your question.
- 🙋 **About you**: personas (who you are, or which character you play), memory across chats that you choose
  yourself, **Write my line** for when you're stuck, and one-click reply buttons.
- 📝 **Write page**: write your own story with the AI as your editor. Select a passage and ask it to rewrite,
  expand, shorten or fix it, or to keep writing; you decide what goes in. Turn any chat's story into a manuscript.
- ⚖️ **Compare two models**: one message, two replies side by side, with a blind test and a scoreboard.
- 🧪 **Test models**: give several of your models the same ready-made tests (coding, reasoning, following
  instructions, writing) and see a side-by-side table: score, coding tests passed, speed, time to first word, load
  time and memory. The code each model writes is really run against hidden tests in Burrow's sandbox.
- 🔌 **Other apps can use Burrow** (off by default): apps on this PC that speak "OpenAI-compatible", like SillyTavern,
  can use the loaded chat model with a private key.
- 📁 **Projects**: keep related chats together (a story world, or any other job), with shared instructions, a cast of
  characters and notes that every chat in it knows about. Burrow decides from your first message whether a chat is a
  story or a normal assistant chat (or pick one for the whole project).
- 🧠 **Long-chat memory**: when a chat gets long, Burrow summarizes the oldest messages so the AI never loses the
  thread. A small ring in the message box shows how full the AI's memory is.
- ✍️ **Story tools**: flip between versions of a reply, search all chats (Ctrl+K), pin favorites, let the AI add new
  facts to your project's notes, upload text files as notes, and export a story as a book page, an **e-book (EPUB,
  with its pictures)**, Markdown or text.
- 🗂️ **Story keeper**: in story chats Burrow keeps a sheet of what everyone is wearing, how they are and how they
  feel, plus what has happened, and updates it by itself every couple of replies so long stories don't forget details.
  Click the chat's name → **Story keeper** to see or fix it.
- 🗺️ **Story map**: click the chat's name → **Story map** to see every way your story went (each Retry keeps the old
  way, and you can go back to any of them), a timeline of what happened, a web of who likes or dislikes whom, and a
  drawn **map of the story's world** with its places pinned on it.
- 🎭 **Characters**: save a personality once (who they are, how they talk, how they say hello) and start chats with them.
  Write one from a single sentence ("a grumpy elf blacksmith"), make one from a picture (Burrow reads their look
  from it), or import character cards from SillyTavern and Chub.
- 🪟 **Artifacts and pick lists**: ask for a web page, small app, mockup, diagram, idea board or long document and it
  appears live in a panel beside the chat, with versions, Copy, Download and Open in tab. The AI can also offer choices
  as buttons you click. Burrow can switch to the recommended Coding model for these jobs and back (optional).
- 🖼️ **Pictures in chat**: the AI draws scenes right in the story, by itself or when you ask, and characters with a
  saved look keep looking the same, and with two or three people Burrow draws the scene first and then redraws
  each person with their own look, so their looks never mix. Each picture is drawn 4 times and you click the one you
  want in the story. Press **Draw this** under any reply to picture that moment.
- 👯 **Two-person pictures**: pick the characters, describe the scene, and Burrow handles the rest: it draws 4
  versions of the scene, keeps the one with everybody in it, works out who is who by their colours, and redraws each
  person with their own look and trained look.
- 🪪 **Faces that stay the same person**: every picture of a saved character gets a face match score against their
  portrait (on the processor). A face that misses is touched up or drawn again by itself, trained looks get the best
  strength for each picture model, and pictures that match very well fill a look bank that can retrain the look.
- 📚 **Library**: one page (in the sidebar) with everything Burrow made: pictures, clips, songs and sounds, Video and
  audio results and 3D models, newest first, with a search box. Each one opens the page it came from.
- 💬 **More from the chat**: "turn my last song into a ringtone", "make my last clip a GIF", "fix my last photo, a
  bit warmer", "make a Minecraft resource pack in a desert theme", "make a Discord bot that rolls dice", "write a
  letter to my landlord", "plan 3 days in Rome", "what can I cook with eggs and spinach". Then "again but darker" or
  "same but 10 seconds" does the last thing again with the change.
- 🔔 **New model alerts**: once a week Burrow checks the recommended list and leaves an Inbox card for a new model
  that fits your graphics card. Nothing downloads until you press Get it. Off when Burrow may not go online.
- 🎞️ **Long clips**: on the Video page, **Long clip from one picture** plays a scene forward for up to 20 seconds in
  one go (FastPAN2, about 38 GB once). The first time, a 2-second test clip checks that your PC has the memory for it.
- 🎞️ **Video clips**: press **Animate** under any picture and it becomes a short moving clip (2 to 5 seconds) that
  starts from that exact picture, so your characters and anime style stay the same. Fast clips take about 1 to 3
  minutes; press **Make HD** on the ones you like. Pick **10 s** or **15 s** for longer clips (each part starts where
  the one before ended, and you can say what happens next), or press **Keep going** under a clip to add 5 seconds.
  Clips save as MP4, which plays on any phone or PC. Uses Wan 2.2 (free licence, no built-in filter), one-time download.
- 🎬 **Director's note**: tell the AI where the story should go next, and every reply quietly follows it.
- 📚 **Lore book, chapters and group scenes**: notes that only reach the AI when their keywords come up, numbered
  chapters with automatic recaps, and chats with several characters taking turns.
- ❓ **Built-in guides**: a welcome tour, first-time tips, and a Help page (click your name at the bottom left → **Help and guides**).
- 🪄 **Recommended setups**: tell Burrow what you want to do (all-rounder, stories, anime, realistic pictures, coding)
  and it installs the best models for your graphics card in one click, standard or uncensored. The list is kept up to
  date on GitHub as new models come out.
- 📦 **Model manager**: search Hugging Face, see each file's size and **whether it fits your GPU before you download**,
  download with a progress bar (cancel any time, and Try again resumes where it stopped), check for updates, delete.
- 🛡️ **Freeze protection**: only one chat model is loaded at a time, Burrow refuses to load anything that would overfill
  your graphics card, and it always keeps 1.5 GB of VRAM free for Windows.
- 🎨 **Pictures**: text-to-image and "start from a picture", with SDXL, Pony, Illustrious, NoobAI, SD 1.5, Flux.1,
  Chroma and Z-Image models. Simple controls up front, an **Advanced** drawer for the rest, live progress and a gallery
  (press **Select** to delete, favorite, save or tag many pictures at once).
- ✏️ **Change pictures with words**: click a picture → **Change with words** and type "make her jacket red" or
  "add rain". **Characters in a new scene** draws your characters somewhere new, copying their faces from their
  portraits (no trained look needed). Uses Qwen-Image-2.1 (one-time download of about 18 GB, free for personal use).
  For changing one picture you can also get Ideogram 4.6 Dev (about 19 GB, free for personal use, needs a free
  Hugging Face sign-in): only what you ask for changes, and the face, pose and framing stay put.
- 🔀 **Picture suite**: install an anime model and a real-looking model together (Models → Recommended → Picture
  suite) and chat pictures pick the right one from your words: "manga panel" uses the anime one, "photo of a lake"
  the other.
- 🎭 **Voices with feeling and audiobooks**: an optional voice that whispers, laughs and shouts with the story, voices
  copied from a short clip, and Export → **Audiobook (.mp3)** to listen to a whole story anywhere.
- 📖 **Comic pages**: Export → **Comic pages (.pdf)** turns a story's pictures into comic pages with narration boxes,
  and the AI can draw the panels for parts of the story that have no picture yet.
- 🎞️ **Moving pictures in stories**: press **Make it move** under a story picture and it plays right there, looping.
- 🎮 **Visual novel**: Export → **Visual novel (.html)** turns a story into one file you double-click to play like a
  game: its pictures are the backgrounds, characters stand on the stage with name plates, every Retry becomes a choice,
  and each line can be read aloud in the character's own voice. It works offline, also on a phone.
- 🎵 **Music and sound effects**: **Music & sounds** (ask in a chat, or All tools → Music & sounds) makes songs with singing, background music and sound
  effects from one sentence (the AI writes the lyrics). Sound effects also download as .ogg for Minecraft mods, and a
  story chat can get its own theme (chat name → Music for this story) that plays in the visual novel.
- 🗣️ **Talking characters**: press **Talk** under a picture and the character says their line from the story in their
  own voice, lips in time. Two people in one picture can talk to each other, and characters can sing your songs.
- 🧊 **Minecraft skins and 3D figures**: turn a character into a Minecraft skin (with a walking 3D preview) or a 3D
  figure you can spin around, open in Blender or send to a 3D printer (.stl or .3mf). You pick the 3D model to get:
  TRELLIS.2 (with colours, free licence everywhere) or Hunyuan3D 2.1, plus an optional detail pass that sharpens the
  shape for printing.
- 🟩 **Game art**: **Game art** (All tools → Game art) makes 16×16 pixel-art Minecraft textures (items and blocks) that go straight
  into your mod's textures folder, and sprite sheets for games (one character in many poses, lined up in one PNG).
- 🎨 **Pixel Designer**: **All tools → Pixel Designer** designs Minecraft textures, 3D block models and whole buildings
  from a sentence. Your picture model draws a draft, your chat model fixes the real pixels or blocks and checks its own
  work, and you ask for changes in plain words. Ask a chat "what could my Minecraft item look like?" and you get a
  design sheet of real 16×16 textures. Buildings download as a data pack you place with one command. Ask any chat to
  "make a Minecraft grass block" and the whole block (side, top and bottom) appears right in the chat as a 3D cube,
  with a Download button and a "Change it" box.
- 🖍️ **Manga Colorizer**: **All tools → Manga Colorizer** colours black-and-white manga pages, a chapter folder or a
  .zip/.cbz. Lines and lettering stay exactly as drawn, a colour reference (or your saved characters) keeps everyone's
  colours the same on every page, and a before/after slider shows page 1 before the rest. Download as .cbz, .zip or PDF.
- 🩹 **Crash log fixer**: paste a Minecraft crash report or latest.log into any chat (or All tools → Game art → Fix a crash)
  and Burrow says which mod is to blame and how to fix it, step by step.
- 📁 **Ask your folder**: add a folder of your own files to a project and the AI answers from them, naming the file.
- 🎧 **Listen to anything**: turn a PDF, Word file, web page or any text into an MP3 (All tools → Music & sounds).
- 📦 **Character share packs**: one file with a character's look, trained look, outfits and voice, to share or keep.
- 🌡️ **Graphics card watcher**: live heat, power and memory graphs, and a warning when the card runs hot.
- 🌐 **Browser use**: **Browser** (All tools → Browser) gives the AI a job on the web; it clicks through pages for you in a fresh,
  locked browser (no logins, no downloads) and asks before anything that buys, signs in, sends or deletes.
- 🔍 **Automatic look check**: after a picture of one person with a saved look, Burrow checks their hair and eye
  colours; the drawing that matches best comes first, and if none match it draws once more by itself.
- 🖌️ **Picture tools**: more like this, small changes, upscale 2×, and "Fix an area" to redraw just a face or hands.
  Write in plain words and Burrow turns it into a prompt your image model understands. Pictures in the queue show
  the time left.
- 📊 **Memory meter**: in the model menu next to Send, open **Graphics card and memory** for VRAM and RAM details and a **Free memory now** button for when you want to game.
  Downloads can be paused and resumed, and a speed test shows how fast each chat model writes on your PC.
- 🧹 **Space used and clean up**: see how much room Burrow takes in total and on what, clear safe leftovers (old
  copies of Burrow, unfinished downloads) in one click, and pick your own things to delete one
  by one with a full list and a warning first.
- 🔊 **Voice**: replies read aloud with a different voice for each character, and talk-to-type with the microphone.
  Both run on the processor, so the graphics card stays free.
- 🔒 **Safe and private**: one-click backup and restore (trained looks included) into a folder you choose, an optional PIN lock, blurred pictures, and use from your
  phone on your home Wi-Fi over a secure (https) connection. Something broken? Every error has a **Copy for Claude** button.
- 🧩 **LoRAs**: stack as many as you like, each with a strength slider. Trigger words are one click away. Each LoRA
  says how well it fits the picked model (LoRAs only work well on models from their own family, like Illustrious or Pony).
  Press **Test** to see one LoRA at four strengths side by side. The Civitai search (including Civitai Red) starts
  with LoRAs that fit your model.
- 🐴 **Pony and newer anime models just work**: Burrow adds the tags Pony models need and sets up "v-prediction"
  models for you. No node graphs, nothing to wire up.
- 🌸 **Anime style**: one-click JANKU v7, tuned settings, quality tags added for you, adult-only safety tags always on.
- 🧑‍🎨 **Locked looks**: make test pictures of a character, lock the best one, and every later picture reuses its
  model, style, LoRAs and settings so they keep looking the same.
- 🎓 **LoRA training**: teach Burrow a character's face for good. It makes practice pictures, you untick the bad
  ones, and it trains a LoRA (about 45 minutes) that's added to every picture of them by itself. Tick **Learn them,
  not the outfit** so they stay the same person in any clothes. You can also add your own pictures, train on a
  family's base model so the look works on every model of that family, pick the best save when training ends, and
  give a character a second look for another family (for example anime and Pony).
- 🔄 **Automatic swapping**: big chat model and big image model? Burrow takes turns on the graphics card for you
  and shows each step at the top of the screen.
- 🌗 **Burrow 1.0 look**: calm neutral greys with one accent colour (six to pick from), the spiral logo, and two
  styles: **Solid** or **Glass**. Change them any time in **Settings → Look and feel** (Dark, Light or Match computer,
  chat text size, a wide chat and less motion are there too).
- 💻 **Coding helper**: the **Code** page has a helper that writes and fixes code with a local model, like a
  small Claude Code on your own PC. It plans, edits files and runs builds in a locked sandbox (offline unless you
  allow internet), and you approve every change and command. Starters for Minecraft mods (Fabric, NeoForge) and web
  pages; download the result as a ZIP or the built mod file.
- 🌐 **Private web search**: when a question needs fresh facts (news, prices, newest versions), the AI searches and
  reads pages by itself, through Burrow's own private search box. Every search is shown. Turn it off for all chats in
  Settings → Privacy, or per chat behind the **cog** in the message box.
- ✨ **Automatic modes**: like Claude, the AI decides per message whether to think first, search the web or draw a
  picture. The **cog** in the message box can set each one to Always or Off. The **+** next to it adds files and pictures.
- 🔎 **One search for everything**: ask a chat "when is the dentist?" or press Ctrl+K, and Burrow looks through your
  chats, files, notes, calendar, to-dos, spending, drafts, pictures and characters at once, and says where it found it.
- 💳 **Forgotten subscriptions**: add your bank statement (.csv) on Helpers → Spending and see every repeating charge,
  what it costs a year, and get a reminder to cancel the ones you don't use. It never leaves your PC.
- 🗑️ **Trash**: deleted chats wait 24 hours in **Chats → Trash**, so you can bring one back or delete it for good.
- 💡 **Answers that explain themselves**: choices come as cards with each option's upside and downside and why one is
  recommended, "which should I get?" gets one clear pick with reasons, answers from the web end with what was checked,
  and the thinking box shows short titled steps you can open.
- 🧱 **Minecraft art kit**: whole texture sets in one style, a pixel editor, a 3D preview, animated textures, and
  **Test in Minecraft**, which opens the game with your mod and fixes a crash by itself (desktop app).
- 📂 **A folder that stays up to date**: link a folder to a project and the AI always reads the newest version of
  your files. Click a file under an answer to see the exact part it used.
- 🎧 **Audiobooks with chapters**, a voice for each character, and pick up where you stopped.
- 📦 **Share a whole story** (chats, characters, lore and pictures) as one file.
- ⌨️ **A smarter message box**: type **@** to bring in a character, project or earlier chat. Pasted code gets a
  code box and spreadsheet cells become a table. Highlight words in a reply to Ask, Explain, Rewrite, Draw, Save or
  Read them aloud. The chat menu has an **Outline** to jump to any question, every setting has a **?** that explains
  it, and **Make your own theme** checks your colours stay easy to read.
- 🧵 **Coordinator and threads**: in a project, talk to a coordinator that starts threads for bigger pieces of work.
  Each thread works on its own with a live checklist; questions wait for you at the top, results land on the right.
  Threads take turns on the graphics card, hand work to each other, share the project's notes, and can try two ways
  so you keep the better one. The Library tab collects everything they made.
- 🧹 **Tidy**: one button tidies a project (with Undo all), every choice made lands on a decision list, a duplicate
  finder spots pictures you have twice, and **Tidy any folder** sorts a messy folder like Downloads (nothing deleted).
- 🔌 **Works with other tools**: make a project from a folder, carry a chat over to another AI, share your skills
  and tools as one file, try a GitHub project in the sandbox, run ComfyUI workflow files as a simple form, send
  things from your phone, and every model download is checked for hidden programs.
- 🗓️ **Everyday helpers**: a calendar with reminders and to-do lists, meals from what's in your fridge, receipts and
  spending, letters and forms, a trip planner, a shopping helper, a job application kit, and an email helper that
  never sends anything by itself.
- 🎓 **Learn**: a language tutor that fixes your mistakes, any topic as a short course, flashcards from any chat,
  a PDF beside the chat that answers with page numbers, photos of paper to text, summaries of videos and recordings,
  and a step-by-step PC problem solver.
- 📷 **Studio**: fix and restore your own photos, a library that sorts itself, "on this day" memories and collages,
  batch edits, pictures split into layers, sketch to picture (even live), blend two models into your own, and
  print-ready files for posters, t-shirts, stickers and mugs.
- 🎞️ **Video & audio**: put clips together with titles and music, remove a video's background, subtitles and
  dubbing into another language, clean up sound, change a voice, split a song into parts, turn a tune into sheet
  music, smoother and sharper clips, copy the movement from a phone video onto your character, GIFs and memes, and
  clips that come with matching sound (you can turn that off).
- ✏️ **Design**: logos that turn into clean vectors (SVG) and a full icon pack, your handwriting as a real font,
  animated video intros, a stream kit for OBS and Twitch, and sticker and emote packs (with new expressions of
  your characters).
- 🧊 **3D**: props and whole level kits from a description, seamless materials, rigged characters with
  animations, 3D models from photos of real things, a 3D printing checker and fixer, skyboxes, sprites from 3D
  models, and 2D puppets from a picture. 3D models now come out in colour.
- ⛏️ **Minecraft**: themed resource packs, pictures and 3D models built from real blocks, new mobs, your own biomes
  and dimensions, quest books, Bedrock add-ons, a Minecraft server in one click, modpacks from Modrinth, mod pages
  ready to publish (Burrow never uploads), and mod translations.
- 🎮 **Game maker**: describe a game and get it built with its own art and sounds, mods for Stardew Valley,
  Terraria and Skyrim, a level designer, card and board games ready to print, UI kits, effects, Roblox places,
  looping music, voice lines, tilesets, icon packs and sound packs.
- 🧩 **Apps, bots and websites**: real Windows apps (.exe), Firefox add-ons, Discord bots that run safely in the
  sandbox, and websites published with GitHub Pages after you say yes.
- 🩺 **Test everything**: one button checks every big part of Burrow and makes a report to paste to Claude.
- ✅ **Check chat answers**: Burrow asks itself 123 everyday questions (news, coupons, car fixes, how-tos, sums…) and saves the answers for Claude to check (Settings → Updates and help).
- ✅ **Check project chats**: Burrow runs a few test projects through the coordinator and its threads and saves how they worked together for Claude to check (Settings → Updates and help).
- 🔔 **Model updates**: Burrow tells you when a newer version of a model is out, whether it still fits, and updates
  it in one click.

## Built for

Windows 10/11 with an NVIDIA graphics card (made and tuned for an **RTX 3090 24 GB**, 32 GB RAM). Nothing else is
needed: no Docker, no WSL, no Python.

**Other PCs (since v0.75.2).** Chat also works with an **AMD or Intel Arc** graphics card (Burrow fetches the chat
engine built for it and reads the card's memory through that engine) and on a PC with **no graphics card at all**
(chat runs on the processor: slower, and the Models page suggests a small model that suits it). Pictures, clips and
training still need an NVIDIA card.

---

## Install (first time, about 15 minutes)

Burrow is a normal Windows app. It runs only while its window is open, and closing the window frees your graphics
card and RAM.

### Step 1: Check your graphics driver
Open the **NVIDIA App** (or GeForce Experience), go to **Drivers**, install any update, then restart your PC.

### Step 2: Install Burrow
1. Open https://github.com/TheBenPsych/Burrow/releases/latest/download/Burrow-Setup.exe in your browser. It
   downloads **Burrow-Setup.exe**.
2. Open your **Downloads** folder and double-click **Burrow-Setup.exe**. If Windows says "Windows protected your PC",
   click **More info**, then **Run anyway** (the installer isn't signed yet).
3. Windows asks **"Install for all users"** or **"Install for me only"**. Pick **Install for all users** if more than
   one person uses this PC (Windows then asks to allow changes: click **Yes**). Then click **Next** until it says
   **Finish**, leaving **Open Burrow now** ticked.

### Step 3: First start
1. Burrow asks where your things should live. The suggestions are fine; click **Change** to pick another drive (your
   fastest drive is best for models).
2. Click **Next: get the engines** and wait while it downloads the chat and picture engines (about 3 GB, once).

Open it later from the Start menu (type **Burrow**). To **update**, use **Update now** in Burrow (or turn on automatic
night-time updates in Settings). Running a newer Burrow-Setup.exe by hand also works: it goes over the copy you have,
so never delete Burrow first. To uninstall: Windows Settings → Apps → Burrow → Uninstall (your chats and models are
kept).

### One Burrow for every Windows account (v0.54.0)
Installed **for all users**, Burrow is shared by every Windows account on the PC:

| Shared (downloaded once) | Private to each Windows account |
| --- | --- |
| The app and its updates, the chat and picture engines, the models (in `C:\ProgramData\Burrow`, unless an account picked its own models folder) | Chats, projects, characters, settings, pictures, logs (in that account's `%LOCALAPPDATA%\Burrow`) |

Already installed "for me only"? Open **Settings → Storage → Every Windows account on this PC** and click **Share
Burrow with every Windows account**, then **Yes** when Windows asks. Burrow reopens by itself, moves your engines (and
models) into the shared folder, and removes the old copy. In the other account, open **Burrow** from the Start menu
once: it does the same there, and removes models it already has in the shared folder (same name and size). Chats and
settings are never touched. Updates ask Windows' **Yes** once, and wait if Burrow is open in another account.

### Step 4: Get your first models (the easy way)
1. Open Burrow. With no models yet, the home screen shows a **To start** card with the setup that fits your graphics
   card.
2. Click **Get it**. The download progress shows on the same card (it can take a while: it's several GB, once).
3. When the card goes away, type in the box and press Enter. Burrow loads the model by itself.

Want something else (stories, anime, uncensored)? Click **Other choices** on the card, or later click your name at the
bottom left, then **All tools** → **Models** → **Recommended**. Or just ask in a chat: "what models fit my PC?"

Prefer to choose yourself? Do this instead:
1. In Burrow, click **Models → Chat models** (or **Picture models**, or **Video, voice & more** for everything else).
2. Search for something (try the quick buttons like **story** or **uncensored**), click a result.
3. Click the orange **Download** button next to the ⭐ file. It's the best pick for your GPU.
4. When it says **✓ Installed**, go to **Chat**, pick a character, click **Load**, and start typing.

### Step 5: Make your first picture
1. Click **Images**. If you have no image model yet, click **Get JANKU v7 for anime** (6.5 GB), or
   **Browse image models** to pick something else from Civitai or Hugging Face.
2. Wait for **✓ Installed** on the Models page, then go back to **Images**.
3. For anime, click the **Anime** style, pick **1girl** or **1boy**, and type what's happening using short tags,
   for example `sitting at a cafe counter, reading a book, warm morning light`.
4. Click **Make picture**. The first picture takes a minute or two while the picture engine starts; after that it's quick.

Some Civitai downloads need a free Civitai account. If a download says it was refused: log in at civitai.com, go to
https://civitai.com/user/account, scroll to **API Keys**, click **Add API key**, copy it, and paste it in
Burrow's **Settings → Civitai API key**.

---

## Everyday use

| To… | Do this |
| --- | --- |
| Start Burrow | Start menu → type **Burrow** → Enter |
| Stop Burrow and free your GPU | Close the window, or click your name at the bottom left → **Shut down**. Your chats and models are kept. |
| Free the GPU but keep Burrow open | Click **Unload** at the top of the chat, or **Unload image model** on the Images page |
| Give a game your whole PC | Click the model name next to Send → **Graphics card and memory** → **Free memory now** |
| Pause a big download | Models → press **Pause** next to it (Resume carries on where it stopped) |
| Find any setting | Settings → type in the **Search settings** box (top left) |
| See what changed in each update | Settings → Updates and help → **See every change** |
| Let updates install by themselves at night | Settings → Updates and help → **Install updates by themselves at night** (off unless you turn it on) |
| See how much room Burrow uses, or free some up | Settings → **Space used and clean up** |
| Back up everything (also your trained looks) | Settings → Backup and restore → paste a folder such as `D:\Burrow backups` and press **Use this folder** once (another drive is best), then **Back up now** |
| Lock Burrow with a PIN | Settings → Privacy → **Set a PIN** |
| Choose what Burrow checks online | Settings → **Going online** |
| Use Burrow on your phone | Set a PIN, then Settings → **Use from your phone**, and follow the steps it shows (including the one-time secure-connection setup) |
| Forgot your PIN | Close Burrow, then Start menu → type **Reset Burrow PIN** → Enter → **Yes**. Open Burrow again: the PIN is gone and phone access is off |
| Hear replies out loud | Settings → Voice → **Install** next to Read aloud, then press the speaker under a reply |
| Give a character their own voice | Characters → **Edit** → Voice for reading aloud → **Try it** → Save |
| Talk instead of typing | Settings → Voice → **Install** next to Talk to type, then press the microphone in the message box |
| Report a problem | Press **Copy for Claude** on the error and paste it into your chat with Claude |
| Make pictures draw faster | Settings → Pictures → **Speed** → **Run speed test** (and **Install speed add-ons** for the extra ones). For Illustrious and Pony models, switch on **Quick draw** there too |
| Check Windows settings that slow AI down | Settings → Graphics card and memory → **Loading and swaps** |
| Move models to your fastest drive | Settings → Graphics card and memory → Loading and swaps → **Measure my drives** |
| Hear any text | Select it and press **Alt+R** (again to stop). In a chat: **+** → **Read replies aloud** |
| Find out why something was slow | Under a reply, click the steps (or **Why was that slow?**) |
| Train a character's look without leaving the chat | Ask: "train Mira's look" and follow the card under the reply |
| Go back to an earlier point in a chat | Hover a message → the **rewind** button (Undo brings the rest back) |
| See what's running | The small window in the bottom-right corner |
| See how fast a chat model is | Models → My chat models → load it → **Speed test** |
| Have the AI draw pictures in a chat | Pictures are on by themselves when you have a picture model (the **cog** in the message box → Pictures to change it). Ask: "show me…" or "draw…". Or press the picture button under any reply (**Draw this**) |
| Start a story world | Sidebar → **Projects** → **New project**. Add instructions, tick your characters under **Cast**, add notes under **Knowledge**, then type in the box to start a chat |
| Make replies faster | Click **Think** in the message box so it's no longer highlighted |
| See how full the AI's memory is | Look at the small ring next to **Think**. Click it for details and **Summarize now** |
| Find an old chat | Press **Ctrl+K** (or **Search** in the sidebar) and type a word from it |
| See every keyboard shortcut | Press **Ctrl+/** (or click your name at the bottom left → **Keyboard shortcuts**) |
| Open Burrow with a key press from anywhere in Windows | **Settings → Look and feel → Quick open from anywhere**: download the helper, double-click it once, then press **Ctrl + Alt + Space** |
| Let a small helper model do quick jobs (titles, search words) on the processor, and set Smart / Fast / Writer models | **Settings → Chat → Model teamwork**. The role buttons then show at the top of the model menu |
| Make a Word, Excel, PowerPoint or PDF file | Just ask in a chat ("make me an Excel sheet for…"). Press **Download** on the file card |
| Have the AI look through past chats | Ask "remember what we talked about…". With **Search by meaning** on (Settings → Chat), the AI also checks past chats by itself when they clearly fit |
| Get a chart from your numbers | Attach a spreadsheet or CSV (or type the numbers) and ask "make a chart of…". Above the chart: **Copy data** and **Save picture** |
| Use Burrow in its own window, like a desktop app | **Settings → Look and feel → Burrow in its own window** |
| Change the colour or the style | **Settings → Look and feel → Look**: pick a colour dot, **Solid** or **Glass**, and **Dark**, **Light** or **Match computer** |
| Make everything bigger or smaller | Press **Ctrl** and **+** or **Ctrl** and **−** (Ctrl and 0 goes back). Burrow remembers it |
| Quick actions while chatting | Type **/** in the message box and pick one (new chat, saved prompts, styles, shorter, longer and more) |
| Start fresh but keep the gist of a long chat | Chat title menu → **Continue in a new chat** |
| See every file, picture and page in a chat | Chat title menu → **Files in this chat** |
| Start from a ready-made idea | **Artifacts** → **Ideas** → **Remix** on the one you like |
| Tell the AI what was wrong with a reply | Press the **thumbs down** under the last reply, pick what went wrong, then **Write it again** |
| Switch the AI's skills, pictures, web search, memory or the done sound on and off | **Settings → Capabilities** |
| Bring what ChatGPT or another AI knows about you | **Settings → Memory about you → Bring your memory from another AI** |
| See how full your graphics card, RAM and drive are, and what Burrow did today | **Settings → Usage** |
| Skills, connectors, styles, prompts and characters in one place | Your name (bottom left) → **Customize** |
| Move a chat into a project | Drag it from the sidebar onto a project in the **Drop into a project** box. Projects show in the sidebar as folders with their chats |
| Find old chats | **Chats** page: filter by project, date or **Has pictures**. Double-click a name to rename it |
| Make a small app that uses the AI and remembers things | Ask for one in a chat ("make me a flashcard app that keeps my score"). It opens in the side panel |
| Bring your old ChatGPT or Claude chats | **Settings → Storage and backups → Bring your chats from ChatGPT or Claude** |
| Save messages you use often | The **cog** in the message box → **Prompt library** |
| Stop the chat model loading by itself at start | **Settings → Chat → Ready when you open Burrow** |
| Chat without saving anything | On the home screen, click the ghost at the top right (**Incognito**) |
| Make replies shorter, simpler or more formal | Click the **cog** in the message box and pick a **Style** |
| Get a researched report with sources | Click the **cog** in the message box, pick **Research**, then ask your question (takes a few minutes; needs going online switched on in Settings → Privacy). Press **Word** or **PDF** under the report to save it |
| Teach the AI a way of doing something | **Settings → Skills → New skill**. It is used by itself when a message is about those words, or type **/** and the skill name |
| Let the AI use tools from another app | **Settings → Skills and connectors → Add a connector**, then paste the MCP server address (for one on this PC, use localhost) |
| Bring back a chat you just deleted | Click **Undo** in the note at the bottom of the screen (it shows for a few seconds) |
| Get the story out of Burrow | Click the download icon at the top of a chat (or project) → **Book page** → Print → Save as PDF |
| Keep your world's notes up to date | In a story or project chat, click **Story facts** (top right; in any chat it's also in the menu under the chat's title). Suggested facts wait there until you **Add** or **Dismiss** them; saved ones are listed below |
| See an older version of a reply | Use the small **‹ 1 / 2 ›** arrows under it |
| Hide the sidebar | Press **Ctrl+B**, or click the panel icon at the top of the sidebar (do it again to bring it back) |
| Keep a character looking the same | Characters → **Edit** → fill in **Appearance for pictures** → **Make 4 pictures** → click the best → **Lock this look** |
| Make a character's face the same every time (best) | Lock their look first, then sidebar → **LoRA training** → pick them → **Make 24 practice pictures** → click the bad ones to leave them out → **Start training** (about 45 minutes; chat and pictures wait meanwhile) |
| Train with your own pictures | Sidebar → **LoRA training** → pick them → **Use your own pictures** → pick the files (you can mix them with practice pictures) → **Start training** |
| Keep the best save after training | When training ends, the **Pick the best save** row draws the same picture with each save. Click the one that looks most like them → **Use this one** |
| Picture a character from an anime, manga or game | Just name them with the series in a chat ("show Albedo from Overlord"). For a lasting character: Characters → **New character** → type their name under **From an anime, manga or game?** → click them. A green dot means anime models know them well; a red one means get a LoRA from Civitai |
| Turn a picture into a moving clip | Press **Animate** under the picture (in a chat or in Images). The first time, the Video page asks you to press **Get it** on **Wan 2.2 Animate** (about 37 GB, once). Then type what should move (optional) and press **Make clip** |
| Make a longer clip | Pick **10 s** or **15 s** under Length and (optional) type what happens next in each part. Or press **Keep going** under a finished clip to add 5 more seconds |
| Make a clip better | On the Video page, press **Make HD** under the clip (same picture, words and seed, sharper; several times slower) |
| Add a move or effect to clips | Video page → **Find video LoRAs** → **Get** → tick it under **Video LoRAs** |
| Put words in speech bubbles | Ask for a manga page, comic panels or speech bubbles (the bubbles come out empty). Open the picture → **Add words** → click a bubble → type what they say → **Save as a new picture** |
| Find the right tag while typing a picture | On Images (anime models), start typing in **Describe the picture**: pick a suggestion with the arrow keys and Enter |
| Make a character from a picture | Characters → **New character** → drop the picture into **Start from a picture** → check the **Appearance for pictures** tags → type a name → **Save**. The first time, it downloads the picture reader (about 470 MB) |
| Make a character from one sentence | Characters → **New character** → type your idea → **Write it for me** → **Save** |
| Use a character card from the internet | Characters → **Import card** → pick the .png or .json file |
| Start the next chapter of a story | In a project chat, click **Next chapter** at the top |
| Add a place or fact the AI only needs sometimes | Project → Notes → **Add** → fill in **Keywords** |
| Have several characters in one scene | On the start screen click **Group**, click two or more characters under the box, then type how the scene starts. In a chat that's already open: **Group** under the message box, tick the characters, **Start group scene** |
| Steer where the story goes | Click **Director** under the message box, write a few words, **Save note** |
| See a web page, app or diagram the AI made | It opens by itself on the right. Click its card in the chat to open it again; **‹ ›** at the top flips between versions. 3D pages (Three.js) work too. If a red bar says the page has an error, press **Fix it** |
| Turn off artifacts or model switching | **Settings → Artifacts and building** (or one chat only: the sliders button at the top of the chat) |
| Fix a face, hands or anything in a picture | Click the picture → **Fix an area** → paint over it → **Redraw painted area** |
| Make a picture bigger and sharper | Click the picture → **Upscale 2×** |
| Not sure how to describe a picture | Write it in plain words → **✨ Turn into a prompt** |
| Want a list of things to avoid (blurry, extra fingers…) | Press **Suggest** under "Things to avoid". It stays empty unless you do (one exception: when you ask for other clothes, a character's usual outfit pieces are added there so they don't come back) |
| Get the coding helper ready (once) | Sidebar → **Code** → **Set up the sandbox** (about 1 GB, a few minutes) |
| Make a Minecraft mod with the helper | Code → click **Minecraft mod (Fabric)** or **(NeoForge)** → type a name → **Make project** → wait for "The starter is ready" → type what you want (for example "Add a ruby item with its own texture, then build the mod") → **Send**. Press **Allow** on each change and command (the first build asks for internet and takes 10+ minutes) |
| Get the mod file out | On the project, press the orange button with the mod's name at the top (it appears after a build worked). Put the file in your Minecraft `mods` folder |
| Let a chat look things up online | Just ask: it searches by itself when a question needs it. To force it, click the **cog** in the message box → Web search → **Always**. The first time, Burrow downloads its private search box (about 200 MB) |
| Plan a coding project by talking first | Code → type your idea in **What do you want to make?** → **Start talking**. Ask questions; when the plan looks right, press **Start building** |
| Turn a chat idea into code | Press the **</>** button under the reply → talk it through → **Start building** |
| Make code from a chat actually build | Press **Build and check** under a reply that has code. Burrow opens it in Code, sets up the project, runs the real build and fixes the errors until it compiles. Press **Allow** if it asks for internet (the first build of a mod downloads Minecraft's files) |
| Ask for code in any chat | Just ask (for example "make a Fabric mod with a glowing mushroom block"). Burrow switches to coding mode by itself and checks the code before it's final. Under the answer, click **Build and check** (or **Build, then test in Minecraft** for a mod) and watch the steps tick off right there. Switch coding mode off in Code → **Helper settings** |
| Stop the coding helper | Press **Stop** next to the message box |
| Learn how something works | Click the **?** at the bottom left for step-by-step guides |
| Get the newest Burrow | When an orange **Update** button appears at the bottom left, click it. That's it. |
| Fix a broken install | Double-click **Rebuild Burrow.bat** (only if Claude asks). It rebuilds from the newest version on GitHub |
| Something broke | Double-click **Burrow Logs.bat**, copy the text, and paste it to Claude |

### Words you'll see
- **Model**: the AI "brain" file. Bigger = smarter but needs more VRAM.
- **VRAM**: your graphics card's memory (24 GB on a 3090). The bar at the bottom left shows how full it is.
- **Q4_K_M, Q6_K, Q8_0…**: the same model squeezed to different sizes. Q4_K_M is the usual sweet spot.
- **Memory (context)**: how much of the conversation the model remembers at once. 8k is a good default; more uses more VRAM.
- **Summary**: when a chat gets long, the AI reads a short summary of the oldest messages instead of all of them.
- **Artifact**: something the AI made for you to look at or use as a whole (a web page, app, diagram or document). It shows in the panel on the right, and every one you have made is listed on the **Artifacts** page in the sidebar.
- **Project**: a folder of chats that share instructions, characters and notes (great for one story world).
- **Thinking**: some models "think" before answering. It makes replies better but slower. The **Think** button switches it.
- **Checkpoint / image model**: the picture "brain" file (SDXL ones are about 6.5 GB).
- **LoRA**: a small add-on file that teaches an image model a style or a character. The slider sets how strong it is.
- **Trigger word**: a made-up word (like `maren_burrow`) that a trained LoRA learned to connect with your character.
  Burrow adds it to their pictures for you.
- **Clip**: a short video Burrow makes from a picture. **Fast** is 480p; **HD** is 720p.
- **Steps, CFG, sampler**: picture-quality knobs. The recommended values are filled in for you.

## Where your stuff is kept

You pick the folders on the first start (change them later in **Settings → Storage → Desktop app folders and
engines**). By default your chats, characters, settings and pictures are in `%LOCALAPPDATA%\Burrow`, and models in the
models folder you chose. They survive restarts and updates. Nothing is ever uploaded anywhere (see **Your privacy**
below). **Settings → Storage** shows how fast each drive is (**Test speed**), and **Settings → Faster** can move your
models to a faster drive for you.

## Your privacy

Burrow is built so that what you write and make stays yours:

- **Nothing leaves your PC.** Chats, characters, pictures, videos and trained looks are only stored on this PC. There
  is no account, no tracking and no usage statistics, and Burrow switches off the ones built into the engines it uses.
- **Only this PC can open it.** Burrow listens on `localhost` only. With **Use from your phone** on, devices on your
  home Wi-Fi can reach it too, and then a PIN is required. Phones can use a secure (https) address with a certificate
  made on your PC that only works for home-network addresses. Other websites open in your browser can't reach Burrow.
- **You decide what it checks online.** Settings → **Going online** shows everything that can ever go online and lets
  you turn automatic checks off completely. Model searches and downloads only happen when you press the button.
- **Safe downloads.** Models are only downloaded as `.gguf` or `.safetensors` files (formats that can't run hidden
  code), and each download is checked against the fingerprint the website lists.
- **Keys stay put.** Your Hugging Face token and Civitai key are never shown in full, never put in backups, and hidden
  in **Copy for Claude** reports. Hugging Face searches are sent without your token.
- **Pictures carry no hidden text.** New pictures don't have the prompt stored inside the file, and older ones have it
  removed when you download them.
- **Web search** only happens when a chat question needs it (turn that off in Settings → Privacy), when you set Web
  search to Always in a chat, or when you allow it for a coding task. Stories and role-play only search when you ask. Searches go through Burrow's own
  private search box (no account, no cookies, no log), and Burrow never opens pages on your PC or home network.
- **The coding helper's commands** run in a locked box: Windows only lets them change that project's own files (and
  the box's own download cache), and downloads are blocked unless you allow internet for that one command. Every
  command waits for your **Allow**. Code projects aren't in backups: use the project's **ZIP** button to keep a copy.
- **Backups** contain your chats and pictures, so keep them on another drive or a USB stick rather than a cloud folder.
  Burrow warns you if the backup folder you pick is synced to the cloud.

## Fast model swaps

Burrow lets one big model use the whole graphics card at a time and swaps them for you. To make swaps fast it keeps
the other model "warm" in your computer's RAM and preloads the one you'll probably want next. The bar at the top
shows how long each swap took. Rough times on an RTX 3090:

| Swap | From the drive | Warm in RAM |
| --- | --- | --- |
| Pictures → chat (17 GB chat model) | 5 to 15 s | 2 to 5 s |
| Chat → pictures (SDXL) | 15 to 60 s (engine start + load) | 2 to 4 s |

---

## How it works (for the curious)

| Part | What it is | Why |
| --- | --- | --- |
| Chat engine | [llama.cpp](https://github.com/ggml-org/llama.cpp) `llama-server`, build b12973 (CUDA 12) | The engine Ollama and LM Studio are built on. Burrow starts and stops it directly, so unloading really frees the GPU. |
| Image engine | [ComfyUI](https://github.com/comfyanonymous/ComfyUI) 0.46, hidden, with PyTorch (CUDA 12.8) | The best open engine for SDXL, Flux and video. Burrow builds the workflows for you, so you never see a node. Burrow only starts it when you make a picture. |
| Image recipes | `backend/burrow/recipes.json` | Settings, helper files and styles per model type, as data, so new model types can be added easily. |
| App | Python (FastAPI) + a React web page | Small, fast, easy to keep updated. |
| Packaging | A Windows app (PyInstaller) with an Inno Setup installer | One download, one double-click. The engines live in Burrow's own folder, so nothing messy is installed on Windows. |
| Coding sandbox | Git for Windows' bash, Python, Node.js and Java in Burrow's tools folder, run at Windows' "low integrity" level inside a Windows job | Commands can only change their project, with memory, process and time limits. |

Developer notes are in [docs/DEVELOPING.md](docs/DEVELOPING.md).

---

<details>
<summary><b>The Docker version (optional, for advanced users)</b></summary>

Burrow can also run in **Docker Desktop** (WSL 2) instead of as a Windows app, for example on a server. You don't need
this on a normal Windows PC. It keeps working, but new features are made for the Windows app first.

1. Install **Docker Desktop** and wait until it says **Engine running**.
2. Get this repository: **Code → Download ZIP** on https://github.com/TheBenPsych/Burrow, then **Extract All…**.
3. Double-click **`Start Burrow.bat`** in that folder. The first start downloads about 10 GB and builds Burrow
   (10 to 30 minutes). Your browser opens **http://localhost:7700**.
4. **Stop Burrow.bat** stops it; **Burrow Logs.bat** shows its log. Update with **Update now** inside Burrow.

In Docker, Burrow keeps its things in Docker volumes (`burrow-data`, `burrow-models`) on Docker's disk; **Settings →
Storage** explains how to move that disk to a faster drive. Docker only gets half your RAM unless you say otherwise:
**Settings → Fast model swapping** shows a tip with a command to give it more. To move from Docker to the Windows app,
install the app and click **Bring my stuff from Docker** on its first start.

</details>
