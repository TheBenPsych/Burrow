# Changelog

All notable changes to Burrow, newest first. Each version is sorted into **Additions**, **Changes**,
**Performance fixes** and **Bug fixes**.

## [1.5.1] – 2026-12-19 · Steadier Windows checks for look training

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- A look-training check that sometimes failed on Windows now waits for the clean-up after a run, so every Windows build is checked properly again.

## [1.5.0] – 2026-12-19 · Memory slider for models; fit numbers for every graphics card

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- Models → Recommended and Chat models have a "Memory for models" slider. It fills your graphics card first, then adds
  normal RAM. The file lists, fit marks and recommended picks change with it. Burrow keeps its safety margins, so
  even the top of the slider is safe.

### Changes
- Each model size now says how much of it goes in normal RAM and how much RAM your PC has, how much stays on the
  drive, and which graphics card the sums are for. A size that would need more RAM than you have says so.
- The RAM sums use your PC's own RAM, not what happened to be free while you browsed.

### Performance fixes
- Opening a model's sizes no longer makes Burrow lag: Burrow reads only as much of each file as it needs, two at a
  time, and remembers it after a restart (it used to read up to 16 files of up to 48 MB at once).

## [1.4.1] – 2026-12-19 · Fold away "Recommended for your PC; Everything a reply makes is easy to find

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **"Made in this reply"**: when an answer makes more than one thing (documents, pages, pictures, sounds), a strip at
  its end lists them all. Click one to open the page, download the document or jump to the pictures.
- **Library has Pages and Documents**: pages and documents the chats made (Word, PDF, Excel and more) are in the
  Library now, next to pictures and clips. A page opens beside its chat; a document downloads.
- **Files in this chat** lists the documents the chat made, each with a download.

### Changes
- Models → Chat models: click "Recommended for your PC" to fold it away. Burrow remembers it, even after updates.
- Check chat answers: two new multi-part questions check that every made page and document is complete, that
  numbered asks get no plan card, that there's no stray "Search again" button and that pictures keep the asked style.

### Bug fixes
- The Word document card no longer squashes its name and buttons on top of each other.
- The closed "Thought process" line no longer shows raw page code; code in the thinking gets the heading
  "Drafting the code".
- A list of numbered asks no longer gets a "Doing these in order" card that leaves most of them out, and a plan
  card says "Started all of these" once its answer is written.
- No "Search again with different wording" button under an answer that also made pages, files or pictures.
- A picture keeps the style you asked for (pixel art, watercolor, anime and more), even when the AI's picture
  description left it out.

## [1.4.0] – 2026-12-19 · One picture per ask, so pictures come back faster; Continued chats show as one long chat; Train looks in the Windows app; talk to type and songs fixed

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **One long chat.** After "Continue in a new chat" or "Next chapter", the new chat shows everything from the earlier
  parts above it, with a thin line where each part starts. You can read, copy and open pages from the earlier parts.
  The AI still works only from a short summary of them, so it stays fast and uses less memory.
- The chat list shows only the newest part. Opening an older part (from Search) shows a button to jump to the newest.
- The Windows app can now set up the look trainer for Illustrious, NoobAI, Pony and other SDXL-type models: one
  "Get the trainer" press on the LoRA training page. Before, it only said "Update Burrow", which didn't help.

### Changes
- **Each picture is drawn once.** Chat and story pictures no longer draw 4 versions to pick from, and a picture is no
  longer drawn again by itself when a check finds a problem. The checks still run and tell you if something looks
  off. Pictures come back several times faster.
- Two new choices in Settings → Pictures bring the old way back: "Draw 4 of every chat picture" and "Draw again when a
  check finds a problem". You can still ask for more versions of one picture from its Redo menu.

### Bug fixes
- Talk to type failed on every recording ("Couldn't understand that recording (TypeError)"). It works again.
- Picture to 3D with TRELLIS.2 stopped with "no 3D shape came out": the newer picture engine's workflow has new
  kinds of settings (a colour picker, a list that adds its own settings) that Burrow read one place off.
- The Songs and music download stopped with "isn't on the server any more": its files moved to a new place.

## [1.3.1] – 2026-12-19 · Safety: signed updates and locked build steps

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Updates are signed.** Each new Burrow installer carries a signature made with Burrow's own release key, and
  Update now refuses an installer whose signature doesn't match. Burrow also never installs an older version than
  the one you have.
- The steps that build Burrow on GitHub are pinned to exact versions, so a hijacked build tool can't slip in.

## [1.3.0] – 2026-12-19 · Burrow answers questions about itself; Steadier training finish; and 5 more

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Drag to resize the thread side.** The bar between the coordinator chat and an open thread can be dragged to make
  the thread wider or narrower, like Claude. Burrow remembers the width; double-click the bar to reset it.
- **The project check has a new test** built from your Pocket Tavern run: questions asked first, a picture-style
  mockup, pixel art, a page that works when it's played, and steps that each have their own work.

### Changes
- Check chat answers: three new questions comparing Burrow with other apps, and a check that every citation has a
  source.
- **Setups with a picture model from Civitai ask for your free Civitai key before downloading**, with three short
  steps and a paste box right in the setup window. The setup then installs by itself.
- **A download Civitai refused now shows the same paste box.** Saving the key starts every refused Civitai download
  again on its own.
- **Pages, code and pictures a thread made open right beside the coordinator chat**, in the same half of the screen,
  instead of moving the thread to the main window. Close the page to go back to the thread.
- **"Ask me 3 questions first" asks all three on one card** before any thread starts. The work starts once you answer,
  with your answers in it.
- **Mockups and games are drawn.** A mockup is now a page that looks like the real screen, not text boxes, and pixel art
  is drawn as real pixels.
- **Pages are played before they count as done.** The page check now presses Start and clicks around for a few seconds.
  A thread with a page that still has errors is sent back to fix it before it can finish, and the same check runs on
  pages in normal chats.
- **Get better models in one press**: when the Models page says better models are recommended for a setup, each
  setup now has its own **Get it** button, instead of having to open the setup and find its Install button.

### Bug fixes
- **"How does Burrow differ from …?" is about this Burrow**: the answer used to search the web for "Burrow", find a
  different project with the same name and describe that one. Questions that name Burrow now answer from what
  Burrow knows about itself, the web search only looks up the other thing you named, and results about other
  things called Burrow are left out.
- **No citation numbers without a source**: a number like [4] with no matching line in the Sources list is taken
  out of the answer.
- Training in fast mode could be stopped and started again with the memory saver while it was saving the finished
  look, if saving took a while. Saving no longer counts as a slow step.
- **The faster picture engine now downloads by itself.** It was waiting for a picture to be timed first, so a PC
  that hadn't drawn since the update stayed on the slow engine. It is still tried out and rolled back if it's slower
  or won't start.
- The problem report (Copy for Claude) now says which picture engine is in use and why.
- **Installing a recommended setup took minutes to start**, and meanwhile the Models pages stopped loading. Burrow
  was checking every size of the chat model on Hugging Face first. It now starts all of the setup's downloads at
  once, in a second or two.
- **The setup window stayed open** after pressing Install. It now closes and shows what is downloading at the top
  of the page.
- A stray "0" no longer shows under Downloads.
- Thread names no longer start with "And" (for example "And build a small browser game").
- A thread no longer plans steps like "Ask 3 questions" or "Split into threads", which only the coordinator does.
- Steps are no longer ticked off together from one written part. Each step needs its own work, and steps with nothing
  done stay open instead of being ticked at the end.
- **"A better model for your Realistic pictures setup" can be used right away**: the card only had "Not now". It
  now has a **Switch now** button, and new pictures use that model from then on (a chat's own picture model and a
  character's trained look still come first). Better chat models already had this button; it now stands out too.

## [1.2.2] – 2026-12-19 · Safety: the chat engines only answer Burrow; Music asks make music, no blank pages, and suggestions you can use; Faster updates

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **The chat engines now ask for a key that only Burrow knows.** Before, a web page open in your browser could have
  talked to the chat model on your PC behind Burrow's back. The key is new every time Burrow starts and is never
  written to a log. Nothing looks or works differently for you.
- **A list of the engines and tools Burrow uses and their licences**: docs/THIRD-PARTY.md.
- **Suggestions only for tools you have**: in All tools, a tool whose model isn't installed says "Needs a model
  first" instead of offering an example to ask. Next-step buttons like "Make it move" or "Make a song" only show
  when that model is there.
- **Short answers about speeches, poems and songs**: Burrow quotes a line or two and offers the full text, instead of
  pasting a whole speech (unless you ask for all of it).
- **"What does X do?"** questions get the short-answer budget too.
- Check chat answers: the diamonds question accepts "Y −59" written with a real minus sign, and a question that was
  asked twice is replaced with a new one. New questions check that music asks use the music tool and that pages
  come out whole.
- **Updates come together.** Fixes made close together now arrive as one update instead of several in a row, about
  10 minutes after the last fix is finished.

### Performance fixes
- Burrow's own checks run about three times faster, so fixes reach you sooner.

### Bug fixes
- **"Make a calm piano loop" makes music**: it used to write a web page instead (which came out blank). Music asks
  now go to the music tool, and with no music model installed you get a card with a Get it button.
- **Missing models are offered, never faked**: when you ask for a picture, clip, music or a sound effect and the
  model for it isn't installed, a card under the reply offers ones that fit your PC, each with a Get it button
  (nothing downloads until you press it). For pictures it also offers "Try without it" (a simple drawing made with
  code). For clips, music and sound effects the reply says plainly they need the model, instead of making a stand-in.
- **Broken pages are caught**: a page whose code was cut off partway, or that shows nothing but its background, is
  found when it's made, with a Fix it button under the reply.
## [1.2.1] – 2026-12-19 · New models to try and story options (batch 27, parts 3 and 4)

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept. Nothing new is downloaded
by itself: each new model has its own Get it button and says its size first. Story work is paused, so the two story
items are an option and a test only: nothing about how stories are written changes by itself.

### Additions
- **Clips with sound.** Video → "Clip with sound and connected shots" makes a picture move with matching sound
  (voices, footsteps, rain) using LTX-2.5, and can join up to four shots into one scene. It's a big download (about
  37 GB, from a Hugging Face page whose terms you accept once). Part of the model waits in RAM, so the first time a short
  test clip runs while Burrow watches your PC's memory; if memory gets too tight it stops and keeps using Wan.
- **Try Anima Turbo.** Settings → Pictures → More → "Try Anima Turbo": a small, fast anime model (about 5 GB) that
  understands both tags and sentences. Burrow draws six test pictures with it and the same six with your current anime
  model, side by side, with how long each took. Then Keep it or Remove it (Remove deletes its files).
- **Characters get their own voices.** When a story is read aloud with Character voices installed, a character with no
  voice yet is given one that fits their description (a woman's or a man's voice, older or younger), different from
  the other characters where possible, and it's saved so they always sound the same.
- **Read-aloud moods.** Before an audiobook is recorded, the chat model reads the story and marks how each line should
  sound (happy, sad, angry, whispering and more), so the voices follow the scene. Both have switches in
  Settings → Pictures.
- **Instant pictures story setup.** The Story setup for 24 GB cards now has an "instant pictures" choice beside it: a
  mid-size writer and an anime picture model that fit on the card together, so story pictures appear in seconds
  instead of after a 1 to 2 minute swap. The writing is a little simpler than the main pick, which stays the default.
- **Story writer blind test** (Settings → Updates and help → More): your chat model writes three short chapters on its
  own and also plans them, then a second model you pick writes the same chapters from those plans. You see both
  versions without knowing which is which, pick the better one, and only then see who wrote it. The result is saved in
  your logs folder.

## [1.2.0] – 2026-12-19 · A new Models page: recommended setups, every kind of model, the whole window

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Recommended setups live on the Models page now**, as the first tab. Each setup is a card that shows what it is
  for, every model in it, the download size and whether it fits your graphics card. Click a card for the full
  details: what you get, how the models share the card, other strong picks you can get one by one, the recommended
  settings and tips, and one Install button. Filter by Chat & stories, Pictures, Video or Coding.
- **New "Video, voice & more" tab**: every other kind of model Burrow's tools use, in one place: video models, long
  clips, read aloud, talk to Burrow, voices with feeling, songs and sound effects, picture editing, talking pictures,
  the Manga Colorizer, 3D models and the small helpers. Each one shows its size, whether it fits, whether you have it,
  a Get it button and a link to the tool that uses it.

### Changes
- **The Models page uses the whole window.** On wide screens the setups, tool models and search results spread into
  more columns instead of one narrow strip.
- New, cleaner tabs: Recommended, Chat models, Picture models, Video voice & more, and My models (chat and picture
  models you have). "Get more models" in the model menu opens Recommended.
- The old Recommended setups page opens the new tab.
## [1.1.4] – 2026-12-18 · Project threads talk in their own chat and open beside the coordinator

### Changes
- **A thread opens in the right half of the screen**, next to the coordinator chat, the way Claude's projects do,
  instead of on a page of its own. You see its checklist, everything it wrote, its questions with answer buttons and a
  box to reply to it. A back arrow returns to the thread list; the expand button still opens it as a full page.
- **Every thread starts with its own reply**: its plan, step by step, and either "press Start" (when the plan waits for
  you) or "on it". Questions a thread asks now show in its chat too, and your answer appears under them.
- **Typing in a thread's own chat goes to the thread** (as an answer or a change) instead of getting a separate reply.

### Bug fixes
- **A thread's plan could turn into 20 lines of a document.** The plan writer sometimes did the work instead of
  planning it, and every line became a step. It now asks again, and if it still gets no real plan it builds the steps
  from the items in your ask. Plans are at most 10 steps.
- **Picking an option in the coordinator didn't start the thread** waiting for Start, though the reply said it had.
  A go-ahead (an option you tapped, "yes", "go ahead") now starts the waiting plan, and the coordinator is told plainly
  when a plan is still waiting so it can't claim otherwise.
- A change sent to a plan that waits for Start now rewrites the plan with the change.
- Pressing Start while a plan was still being written could put it back to waiting.
- Threads no longer show "This message didn't get a reply" under their first message.
- A subscriptions test failed on any day more than two weeks after its sample statement; it now uses a fixed date.
## [1.1.3] – 2026-12-18 · What you make shows up in the chat, and real Minecraft blocks

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **What the chat makes appears right in the chat**, like Claude shows its work: textures, blocks, 3D block models,
  buildings, logo ideas, icon packs, game tiles, sound effects, game music and 3D props now fill in under the reply
  as they are made, with Download buttons and sound players. The page button is still there as an extra, not the
  only place to see the result.
- **Change a design from the chat**: a block, model or building made in the chat has a "Change it" box under it
  ("more moss", "darker top"), so you don't have to open the Pixel Designer.
- **"Make a Minecraft grass block" makes a whole block**: its side, top and bottom, shown as a 3D cube from a corner
  next to the flat side, and downloaded as every face ready for a mod.

### Performance fixes
- Blocks Burrow knows (grass, dirt, stone, cobblestone, ores, logs, planks, bricks, sand, gravel, leaves, snow) skip
  the slow, blurry picture-model draft and start straight from a real Minecraft-style block.

### Bug fixes
- **Blocks came out as one flat, blurry square.** Textures asked for in a normal chat used the old picture-shrinking
  maker. They now go to the Pixel Designer, which starts from a proper material (grass hanging over dirt, stone
  streaks, plank seams, ore clusters) and lets the chat model add the details and check its work.
- The chat model can now paint those materials itself too, so new blocks start from real texture instead of flat colour.

## [1.1.2] – 2026-12-18 · Same faces (batch 27, part 2)

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept. Nothing new is downloaded
by itself: the Z-Image trainer has its own Get it button.

### Additions
- **Reference pictures keep characters the same.** A character with no trained look is now drawn from a reference
  picture (their portrait) when you use a word-prompted picture model such as Z-Image. It goes through the picture
  editor's "same person, new scene" mode, so the face stays the same from picture to picture. The first picture of a
  character on their own becomes their reference by itself, and a note in the chat says so. This needs the picture
  editor (Qwen-Image 2.1) to be installed, and there's a switch for it in Settings → Pictures.
- **Train looks for Z-Image.** Trained looks used to work only with SDXL-type models. The Train look page can now
  train on the full Z-Image file too. It takes about an hour on an RTX 3090. Press "Get the Z-Image trainer" once
  first: it gets the trainer and a small add-on that keeps Z-Image Turbo fast. The look also works on the smaller
  INT8 copy.
- **The look bank offers training sooner.** Once a character has 15 pictures with a very good face match, a card in
  that chat (and in the Inbox) offers to train their look, and says how long it will take. A character who already
  has a trained look is offered a retrain at 30, as before.


## [1.1.1] – 2026-12-18 · One logo thickness everywhere

### Changes
- **The logo has the same line thickness everywhere**: the taskbar, Start menu, desktop icon, browser tab and logo
  files now match the logo inside Burrow (the taskbar one was drawn thicker).

## [1.1.0] – 2026-12-18 · Picture checks (batch 27, part 1)

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Check pictures** (Settings → Updates and help): draws a fixed set of test pictures (places, one, two and three
  people, hands, words on signs and your first saved character) and scores each one: does the face match, are the right
  number of people there and does it show what was asked. It also notes the picture engine's speed per step, so every
  update can be compared. The test pictures don't go into your gallery; they and the scores are saved in your logs
  folder.
- **The chat model checks its pictures.** When your chat model can see pictures, it looks at each chat picture once it
  is back and checks it shows what was asked: the right number of people, the main things, the place and the action.
  This covers models such as Z-Image that the picture tagger can't check. When something is clearly missing, the
  picture is drawn once more with that part spelled out (a switch in Settings → Pictures turns the redraw off).
- **AI judge in Check chat answers**: after the fixed checks, the chat model grades each answer out of 5 for how
  helpful, correct, clear and kind it is. The summary shows the average and lists the lowest-scored answers.

## [1.0.5] – 2026-12-18 · Faster pictures and replies (from the methods check-up)

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept. The faster picture engine
is a separate download of about 2 GB, fetched in the background after you have made a picture.

### Performance fixes
- **Faster picture engine on RTX cards.** Burrow had been installing the picture engine package meant for old
  10-series cards, which switches its fast maths off. RTX 20-series and newer cards with an up-to-date graphics
  driver now get the normal, faster package. Burrow times a picture on the old engine and on the new one; if the new
  one is slower or doesn't start, it goes back to the old one by itself.
- **Faster replies come back on.** One failed engine start used to switch the "guess ahead" speed-up off for good.
  It is now tried again after a few days, and it guesses 2 words ahead, which tested best.
- **More chat memory for expert models** (such as Qwen4): their chat memory is stored at 8-bit, about half the
  graphics memory for the same length. The room it frees goes to a second lane and faster reading.
- **Small jobs use the big model's second lane** (titles, search words, summaries) when it has one, instead of the
  small helper on the processor. They run beside your reply, so they don't wait for it. While project threads are
  writing on both lanes, small jobs go back to the helper so they never slow the threads.
- **Lighter picture picks on PCs with 32 GB of RAM or less**: the INT8 copy of a picture model (half the size)
  becomes the main recommended pick, so switching from chat to pictures reads half as much.

### Changes
- Check project chats now says exactly why threads took turns (for example how much graphics memory the second lane
  needed and how much was left).
- Voices with feeling set themselves up again automatically after the picture engine changes.

## [1.0.3] – 2026-12-18 · Update box on top, Ask buttons and text that ran outside its box

### Bug fixes
- **The "Update now" box opened behind the Settings window.** Boxes that ask you something (update, shut down and
  others) now always open on top of Settings and the All tools drawer.
- **Ask in All tools did nothing** when the home screen was already open. It now opens a new chat with the example in
  the box, from anywhere. The click-through check now tests this.
- **A long download button ran past the edge of its hint box** (Pictures page). It now wraps inside the box, and long
  names in drop-downs end in "..." instead of being cut off.

## [1.0.2] – 2026-12-18 · Logo and focus fixes

This update takes about 1 to 2 minutes for the desktop app.

### Changes
- **The logo has no centre dot** any more, and its curve is smoother at every size.
- **The Windows icon has no background**: just the teal spiral, on the taskbar, Start menu and desktop.
- New logo files with no background (teal and white) for you to use elsewhere, in the brand folder.

### Bug fixes
- **Text boxes showed two boxes** when you clicked into them (for example the New project name). Now there is one.
- The "Fits" tag on a model in the model menu is a soft label, not a second box inside the row.
- **The taskbar kept the old logo** after updating. The installer now tells Windows to refresh its saved icons.

## [1.0.1] – 2026-12-18 · Two threads really work at once, and fixes from the fourth checks

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **Two threads at once actually happens now**: one failed engine start, long ago, switched off the engine's second
  lane for that model for good, so threads still took turns (in your last check the waits added up exactly). Burrow
  now tries the second lane again after a few days, and Check project chats says on top whether threads ran together,
  and why not if they didn't.
- **No more doubled headings** in a thread's work ("Handling" then "Handling" again in the hamster guide).
- **No extra "assemble it" thread**: "3 dinners for a booklet" no longer adds a fourth thread that copies the other
  three, and the recipes no longer wait for each other.
- **"Can you make pictures?"** gets a short yes and how to ask, instead of a picture drawn as a demo.
- **Laptop questions** ("my laptop fan is loud") no longer get told about the PC Burrow runs on.

### Changes
- Fewer needless web searches: "What can you help me with?", "Tell me something interesting", tip and bedtime sums.
- When you ask which piece is quickest or cheapest, the project chat lists each number before it picks.
- Check chat answers: 22 questions that kept passing are retired and 22 new ones added. Check project chats: 2 steady
  scenarios retired, 3 new ones (two pieces written at the same time, a right answer about the work, a rename midway).
## [1.0.0] – 2026-12-18 · Burrow 1.0: a new look, a new logo and simpler navigation

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept. Your colour choice resets to
the new Teal lagoon once (the old colour schemes were retired); pick another in Settings → Look and feel.

### Additions
- **New spiral logo** everywhere: the app icon, the browser tab, the Windows taskbar icon and the welcome screen.
- **Two looks, switch any time** in Settings → Look and feel: **Glass** (the default, soft frosted panels over a quiet grey backdrop)
  and **Solid** (plain neutral greys, the clearest).
- **Six accent colours**: Teal lagoon (default), Violet dusk, Ocean blue, Rose quartz, Moss and fern and Silver. The
  colour is only used for small things (the New chat button, Send, links), so the rest stays calm and neutral.
- **Projects in the sidebar are folders**: click the arrow to open one and see its chats. Burrow remembers which are
  open.
- **All tools in the sidebar**, opening as a drawer from the right, so the chat you're in stays put.
- **Reply length** as a simple Short / Normal / Long choice in Settings → Chat.
- **Projects open like Claude's**: click a project in the sidebar and its coordinator chat opens on the left with all
  its threads on the right, grouped into Working, Plans, Idle and Done, each with a one-line status and how long ago it
  changed. Things the threads made show in a row at the top, you can search threads, and the **Context** tab shows
  the project's instructions, pinned notes (read by every chat and thread) and everything the project holds, with
  its storage at the bottom. Click the instructions to change them, and drag a text file in to pin it.
- **A simpler New project box**: a name (click the icon in the name box to pick an icon and a colour), what you want
  to work on, and any files to start with. What you want to work on goes straight to the coordinator.
- **Each project gets its own colour**: eight colours for project icons, shown in the sidebar and on the Projects page.
- **A new project's coordinator says hello** with a few ways to start (plan it with me, ask me questions first, split
  it into threads, write the instructions).
- **The Projects page is a calm two-column list**: icon, name and when it was last used, with a pin to keep favourites
  at the top. Opening a story file or starting from a folder is under the "..." button.

### Changes
- **A cleaner, more modern look**: neutral charcoal greys instead of warm brown-orange, one font for titles and menus.
- **Settings opens as a window over your chat**. Press Esc or the close button to go straight back to where you were.
- **Settings has 8 areas instead of 11**: Look and feel, Chat, You and memory, Skills and connectors, Pictures and
  video, Your PC, Privacy and online, Updates and help. Each area shows its main choices first; the rest are under
  **More**. Searching settings still finds everything.
- **Ctrl+B hides the sidebar completely** (and brings it back). The button at the top left does the same.
- The graphics card and memory meter moved from the bottom of the sidebar into the model menu next to Send.
- The sidebar lists your projects (starred first). The small arrow on a project shows its chats; Recents only lists
  chats that aren't in a project, grouped by day.
- The welcome screen asks for Dark, Light or Match my computer, Glass or Solid, and a colour.

### Bug fixes
- A new project only sends "What do you want to work on" to the coordinator when a chat model is ready; otherwise the
  coordinator's first suggestion offers it once you pick a model.
## [0.100.0] – 2026-12-18 · More from the chat, one Library and new model alerts

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **More pages from the chat**: ask in any chat and it starts the work on its page, with an Open button under the
  reply. New: a ringtone from your latest song (its liveliest 30 seconds, with soft ends), a GIF from your latest
  clip, a fixed-up copy of your latest photo ("warmer", "black and white", "sharper"), a Minecraft resource pack in a
  theme, a Windows app, Discord bot or Firefox add-on that the coding helper starts building, and a letter, trip plan
  or meal ideas saved on the Helpers page.
- **"Again but darker"**: after the chat makes something (a page job, a song or a clip), say "again but darker",
  "another one" or "same but 10 seconds" and it does the last thing again with your change.
- **One Library**: a new Library page in the sidebar shows everything Burrow made in one place: pictures, clips, songs
  and sounds, Video and audio results and 3D models, newest first, with a search box and a filter for each kind.
  Songs play right there, and every item opens the page it came from or downloads.
- **New model alerts**: once a week, while Burrow is open, it checks the recommended-models list and leaves an Inbox
  card for each new model that fits your graphics card and that you don't have (three at most). Nothing downloads by
  itself. It's off when Settings → Privacy says Burrow may not look anything up online.

## [0.99.0] – 2026-12-18 · Long clips from one picture, and pictures into 3D models with colours

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Long clips from one picture (FastPAN2)**: on the Video page, press **Long clip from one picture**, pick a picture
  and say what happens ("she walks to the window, then turns and smiles"). It plays the scene forward for up to 20
  seconds in one go instead of joining 5-second clips. It's a one-time download of about 38 GB, free for anything.
  Burrow writes the long scene description with your own chat model, which saves a 16 GB extra download. Nobody has
  said yet how much memory it needs, so the first time Burrow makes a 2-second test clip and watches your PC's memory.
  If it gets too tight, Burrow stops and keeps your 5-second clips. The longest clip it allows depends on what the
  test found, and every clip is stopped if the RAM runs low, so the PC never freezes.
- **Pictures into 3D models with colours (TRELLIS.2)**: the 3D figure screen now lets you pick which 3D model to get.
  TRELLIS.2 (free licence everywhere) makes the model with its own colours; Hunyuan3D 2.1 (what Burrow had) still
  works. 3D printing files now come as **.3mf** too, which slicers open at the right size.
- **Sharper shapes for printing (detail pass)**: an optional Direct3D-V3 pass sharpens the rough 3D shape. It shows up
  on the 3D figure screen when Burrow's picture engine has it.

### Changes
- New picture-engine tools run the engine's own ready-made workflows, so they always match the engine you have. When
  an engine is too old for one, Burrow says to update it instead of failing.

## [0.98.0] – 2026-12-18 · Change a picture with one sentence, sharper cut-outs and a faster first picture

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Change a picture with one sentence (Ideogram 4.6 Dev)**: open a picture, press Change with words and type what
  should change ("make the sky stormy red"). Only that changes: the face, pose and framing stay put, and you can keep
  changing the new picture one sentence at a time. It's a one-time download of about 19 GB (less if you already have
  the picture editor, which shares its text reader), and it's free for personal use. Its maker asks for a free Hugging
  Face sign-in and an "agree" click first; the Get it box walks you through it in four steps. Once it's in, it's used
  for every change to a picture, and you can still pick the older editor on the same screen. Making a new scene from
  your characters' portraits still uses the older editor.
- **Sharper cut-outs (BiRefNet v2)**: stickers, game sprites, visual novel characters, figures and "remove the
  background" now cut people out with a newer, sharper model that keeps fine hair, wires and thin straps. It runs on
  the graphics card for a moment (about 3 GB, with the usual room checks) and is fetched by itself the first time you
  cut something out (625 MB). Until then, or when the graphics card is busy for a long time, the old cut-out tool does
  the job as before.

### Changes
- Two of the biggest code files were split into smaller ones, so fixes and new features are quicker and safer to make.
  Nothing looks or works differently.

### Performance fixes
- **Faster first picture**: picture models that have a lighter copy of their text reader (about 5.6 GB instead of
  8 GB) now use it, which cuts the wait for the first picture after opening. Burrow only keeps it after a test: it
  draws the same picture with both, and keeps the light one only if the two look the same. If they don't, it stays on
  the full one. You can see the result (and undo it) in "What Burrow did by itself", and turn it off in
  Settings → Pictures → "Faster first picture".

### Bug fixes
- Every "Get it" button in Burrow is now checked on GitHub with each update: the check presses each one for real
  (only the download itself is pretend) and fails if any of them stops starting a download. Six of these buttons were
  broken for weeks in early December without anyone noticing, which is what this stops.

## [0.97.0] – 2026-12-18 · Three looks, take over the browser, and one search for everything

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Three looks before a new page**: ask a chat for a new web page, website or app and it first shows three looks on a
  card, each with its colors and font as a little swatch. Pick one (or say what to change) and the page is made in that
  look. A switch on the Code page.
- **Take over the browser**: while Burrow is doing something in its browser, press Take over. It stops and the page is
  yours: click on the picture of the page, type, press keys, scroll or go back. Press Hand it back and it carries on
  from where you left it, knowing what you did.
- **Research that weighs both sides**: a Research question with more than one fair answer (should I, A or B, is it
  worth it, does it really work) gets searches for each side, then a report with the case for, the case against, where
  they agree and what tips it, and how strong each side's sources are. A switch in Settings → What the AI can do.
- **Forgotten subscriptions**: Helpers → Spending has a new Repeating charges list. Add a bank statement (.csv from your
  bank's website) and Burrow finds everything that comes back every week, month or year: what each costs a year, when
  it's next due, and which went up in price. "Remind me to cancel" puts it on your to-do list 3 days before the next
  charge. You can also drop the statement in a chat and ask "any subscriptions I forgot?". It stays on this PC.
- **One question across all your things**: ask "when is the dentist?" or "what did I pay the garage?" and Burrow looks
  in your past chats, files you put in chats, project notes, calendar, to-dos, spending, Helpers documents, Write
  drafts, pictures, characters and what it remembers about you, and says where it found each bit. The search box
  (Ctrl+K) shows these too, under "In your other things". Hidden and deleted chats are never searched.

### Bug fixes
- The health check no longer takes models off the list when the drive they're on is unplugged.
- The Audio and video job list no longer grows for as long as Burrow stays open.

## [0.96.2] – 2026-12-18 · Chat model loads at full speed after an update

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Performance fixes
- **The picture engine update waits its turn**: after an update, the newer picture engine (about 2 GB) used to
  download and unpack while your chat model was loading from the same drive, so Qwen4 took 75 seconds. It now starts
  once the chat model is ready.

### Bug fixes
- **Load times stay honest**: a load slowed by Burrow's own downloads no longer counts toward the "loads in" time in
  the model menu, or toward picking the quicker way to read a model. Old timings are cleared once so they start fresh.

## [0.96.1] – 2026-12-18 · Fixes from the third project and chat checks

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **"First do X, then Y using it"** in a project now always starts both threads, in order. Before, only the first one
  started.
- **One list stays one thread**: a single checklist "grouped by person" no longer splits into a thread per person.
  The project chat also stops checking on threads it has just started.
- **Fewer needless web searches** for short general questions (what something is, amounts, a time sum). Named
  products, places, prices and anything current still search.
- **Right-sized answers**: "in plain English" and "keep it simple" answers stay short, yes/no questions get a word
  budget, and "I'm bored" gets a friendly few lines instead of a whole game page.
- **Vague follow-ups** like "dig into a specific size" give best picks first, then ask one question.
## [0.96.0] – 2026-12-18 · Videos Burrow watches, and big goals that keep at it

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept. The first video you attach
may download the speech reader once (about 500 MB, runs on the processor) if you haven't used talk to type.

### Additions
- **Burrow watches and listens to videos**: attach a video or a recording to a chat (any size, MP4, WebM, MOV, MP3,
  WAV and more). While you type, Burrow writes down what's said with times, notes the sounds (music or noise without
  talking, sudden loud sounds, quiet parts), and, when your chat model can see pictures, what's on screen every few
  seconds. A short overview says how many people seem to talk and how they sound. Then ask anything about it.
- **Jump to the moment**: answers about a video give times like ▶ 1:23 as buttons that jump the player under your
  message to that moment. When a question needs more detail, the AI looks closer at those few seconds.
- **Clips check themselves**: after a clip is made, Burrow looks at a few frames on the processor: does it really
  move, does it have what you asked for, and do characters still look like themselves. A Fast clip that fails is made
  once more and the better one is kept; others say what's off under them. A switch in Settings → Pictures.
- **Pages checked at phone and PC size**: a web page Burrow makes in a chat is opened at phone and PC size before you
  see it (offline, on the processor). Sideways scrolling, parts sticking out, text too small to read, buttons too small
  to tap, missing pictures and script errors show on a card with a Fix them button. A switch on the Code page.
- **3D parts that fit, and a measured drawing**: 3D → 3D printing has a front, side and top drawing with sizes in mm
  (download it as a picture), and a fit check for two parts exported where they go together: it measures the gap
  where they meet and says whether they'll overlap, be too tight, fit well or be loose, and by how much to change them.
- **Shot list before a longer clip**: ask a chat for a 10 or 15 second clip and you get a shot list first, one line
  per 5 seconds, with Start and Change buttons. Nothing is made until you press Start.
- **Keep at it with a time limit**: say "keep at it for 2 hours" (or 45 minutes, half an hour) when you start a big
  goal and it works until the job is really done or the time is up, then wraps up with what's done and what's left.
  The clock only runs while Burrow is open. The Inbox shows the time used.
- **Tell a running goal more**: write in the chat where a big goal is working, or in the new box on its Inbox card,
  and it reads your words at its next step without starting over.
- **Proof for "done"**: when a goal finishes, its last message lists every step with what shows it was done (the part
  it wrote and how long, or what a tool gave back). A goal that says it's done with steps still open is sent back
  once to do them or say why they aren't needed.
- **Rules for each kind of action**: Settings → The AI does the work has a rule for each kind of action (making
  things, saving to memory, long jobs on the graphics card, its own tools, settings, web searches): always ask, just
  do it, or follow the usual choice.

### Performance fixes
- **Long goals don't re-read**: a look-up a goal already did (a web search, past chats, the calendar) is answered from
  what it found the first time, and when old steps are trimmed a short "work so far" note takes their place, so long
  goals stop redoing work.

## [0.95.0] – 2026-12-18 · Newer picture engine, long songs and faster big clips

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept. After it, Burrow fetches a
newer picture engine in the background (about the same size as the one you have) and switches to it the next time
pictures start.

### Additions
- **Songs up to 10 minutes**: a new song kit on the Sounds page (ACE Music V1 Flash, about 7 GB) writes the music as
  a score first, then plays it. Songs longer than 4 minutes use it by themselves, and so does any song when it's the
  only song kit you have. It goes through the usual memory checks.
- **Spark Attention for big clips**: the newer picture engine can make a clip's attention skip the parts that matter
  least. Burrow times a few clips with it and without it on your PC and keeps it only when it's at least 10% faster.
  The result shows in Settings → Speed, with a switch to turn it off.

### Changes
- **Newer picture engine (up to 0.49.2, the newest one with a Windows download)**: downloaded next to the old one
  and load-tested before it's used. The first
  picture after the switch is a trial: if the engine won't start, Burrow goes straight back to the old one and won't
  try that version again. The old copy is removed once a picture comes out fine.

## [0.94.0] – 2026-12-18 · Learns your usual answers and your best models

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Stops asking what you always answer the same**: when you pick the same option on the same kind of question card
  three times in a row (a mod loader, a picture style, a time limit), Burrow uses it by itself next time and says so
  in one line under the reply ("Using your usual: NeoForge") with a Change button. Settings → Chat lists your usual
  answers, each one can be cleared, and a switch turns it off.
- **Best model for each job, from your own tests**: the Test models tab now shows which installed model did best at
  coding, at long writing and at quick questions on your PC. Building and coding jobs switch to your best coder, and a
  chat that starts with a story, essay or letter switches to your best writer, always inside the usual memory checks.
  The step line under the reply says why ("best coder in your tests, 84%"). A model you pick in Settings → Building
  still wins, and a switch on the Test models tab turns the picks off.

## [0.93.0] – 2026-12-18 · Faces that stay the same person

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept. The first pictures of your
characters after it download two small face checkers once (about 190 MB, they run on the processor).

### Additions
- **Face match score**: every picture of a saved character is compared with their portrait and locked look (one
  checker for drawn and anime faces, one for real-looking ones). The score shows under the picture in chat, like
  "Mira · 94% match". A close-up face that doesn't match is drawn again (at most twice), and any face that still
  misses gets one more touch-up. If it still misses, the picture says so with Try again and Retrain the look.
- **Look bank**: pictures whose face matched very well go into the character's look bank (only ones you keep). When
  it holds 30 good, varied pictures, one card in your inbox offers to retrain the look from them. Train look also
  has a "Retrain from these now" button.
- Two new switches in Settings → Pictures to turn the face check and the strength tuning off.

### Changes
- **Trained look strength tuned per picture model**: the first time a character's trained look is used with a picture
  model, Burrow quietly draws four small test pictures afterwards (not kept) and remembers the strength whose face
  matched best while still following the request. Train look lists the tuned strengths. A strength you set by hand
  still wins, with a link to let Burrow tune it again.

## [0.92.0] – 2026-12-18 · Safer jobs and steadier tools

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Carry on where Burrow stopped**: if Burrow closes, crashes or the PC restarts while pictures, clips or a look's
  training are waiting or running, the next time it opens one card asks "Carry on" or "Keep what's done and stop".
  Finished pictures and clips were already saved; nothing restarts by itself.

### Changes
- **Tool calls that don't break**: when a chat model makes a small slip in a tool call (a missing bracket, a wrong
  type, a tool name in the wrong case), Burrow fixes it before it runs. If something needed is missing, the model is
  told exactly what and calls again, instead of the step failing or running with blanks.
- **Measured memory for pictures and clips**: Burrow now measures how much graphics memory each picture and clip setup
  really uses on your PC and uses that next time, instead of a guess. Higher than the guess counts at once; lower
  counts after two runs. Fewer needless chat model unloads, and still a hard stop before the card could overload.
- **New chat engines are tested before they're kept**: a newer chat engine must start before it's put in place, and
  the old one is kept until your model really loads with the new one. If it can't, Burrow goes back to the old engine
  by itself and doesn't try that build again.

### Performance fixes
- **Expert cache for mixture models** (like Qwen4-35B-A3B) when part of the model has to sit in normal RAM: the most
  used parts are kept on the graphics card, only in room the fit check already left spare.

## [0.91.5] – 2026-12-18 · Qwen4 loads the quicker way again

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Performance fixes
- **Chat models load the quicker way on your PC**: the "read straight from the drive" switch from 0.90.3 turned out
  slower on your PC (Qwen4 took 44 seconds instead of about 21). Burrow now starts with the usual read, tries the other
  way once, times both, and keeps whichever is faster for each model.

### Bug fixes
- **The "loads in" time in the model menu is current**: it now shows the last three loads instead of a long average
  that still counted slow loads from weeks ago.
- **The model that's running shows "Fits"**: a model already running fully on the graphics card no longer says
  "Tight fit".

## [0.91.4] – 2026-12-18 · Two project threads at once

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Performance fixes
- **Two threads work side by side**: when a project job is split into separate pieces (like a food list and party
  games), both threads now write at the same time instead of one waiting for the other. The chat model already keeps
  room for two at once, so this uses no extra graphics card memory. Threads that must wait for another (like a scene
  that needs the characters) still wait. On smaller setups with only one lane, threads still go one at a time.

## [0.91.3] – 2026-12-18 · Faster, tidier project threads

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Threads stick to their own piece**: when a job is split, each thread is told what the others are doing, so the
  "characters" thread no longer writes the scene too.
- **A thread that's handed earlier work** knows it already has all of it, and doesn't ask for it again.
- **The project chat starts threads sooner**: it no longer searches the web first for work it hands to threads (the
  threads search if they need to), and its short status replies leave out the "Checked:" line.

### Performance fixes
- **Fewer steps per thread**: each part a thread writes now ticks its checklist by itself, so the AI spends less time
  re-sending its plan.

### Bug fixes
- **"Not enough free memory" errors on quick sums** (like counting letters): a quick sum now asks for 1 GB instead of the
  coding sandbox's 7 GB, and if it still can't run, the answer is worked out without showing an error.
- **False "looks like a misspelling" warnings** on pages with plain words like "Balloon" and "balloons".

## [0.91.2] – 2026-12-18 · Fixes from the second project and chat checks, and new test questions

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **New test questions**: Check chat answers sets aside 42 questions that passed every time (a few still come back
  each day as spot checks) and adds 30 new ones. Check project chats has three new test projects: a recipe booklet,
  facts handed over to a story, and asking how a thread is doing while it works.

### Changes
- **How-to answers keep their numbered steps** while staying short, and more kinds of quick questions get a word
  budget.
- **Follow-ups like "narrow it down"** keep what you were talking about in the new search.

### Bug fixes
- **A reply or thread stopped with "Loading model" or "Lost the connection"** when the chat engine restarted in the
  middle of it. Burrow now waits for the engine and carries on. It also no longer refreshes a slowed-down engine while
  threads, goals or a check are still working.
- **Chapters waiting on a stopped chapter** made Check project chats wait 20 minutes for nothing.
- **Check project chats missed a thread change** when the AI described the step in its own words.

## [0.91.1] – 2026-12-18 · Fixes from the first project check and the eleventh chat check

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **The project coordinator hands work to threads**: asks like a story in chapters, a guide or characters plus a
  scene now start threads instead of being written straight into the coordinator chat. If the AI forgets, Burrow
  reminds it once, then starts the thread itself. Changes like "add a fifth section" go to the thread doing that work.
- **Shorter everyday answers**: quick questions ("is it bad to…", "X or Y?", "what's the difference…") get a word
  budget right beside your message, so they stop running long.
- **Trip plans come day by day** (Day 1, Day 2…).
- **Fewer needless web searches** when you ask to reword your own text or to convert a time between cities.

### Bug fixes
- **A thread stopped with an engine error** when it tried to save a very long list in one go. Threads now write in
  parts, and a step that's too long is retried shorter.
- **Thread checklists stuck at 1 of 6** even when every part was written. Written parts and a finished thread now tick
  their steps.
- **"This chat model can't use Burrow's tools"** showed after tools had already worked. It now only shows when the
  model really can't use them.
- **"What about the deluxe one?"** after a product search now keeps the product's name in the new search.

## [0.91.0] – 2026-12-18 · Check project chats

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Check project chats** (Settings → Updates and help): Burrow makes a few test projects and gives each coordinator a
  job, like a story in chapters, a party plan in two pieces, a quick question, a change halfway through, and characters
  handed over to a scene. The threads run to the end by themselves and their questions are answered for you. It saves
  how the coordinator and threads worked together (threads started, steps, time, words, what they wrote) in the logs
  folder for Claude to check. Nothing outside the test projects changes, no pictures are drawn, and the test projects
  are deleted afterwards.

## [0.90.8] – 2026-12-17 · Fixes from the tenth chat check

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Fewer needless web searches**: riddles, plans, recipes and swaps, captions, rewrites, first aid, rules of thumb
  and "how many days until New Year's" are answered straight away.
- **Stands by a right answer**: when you say "No, it's Sydney", the AI checks first and kindly keeps a correct
  answer instead of agreeing.
- **Shorter answers** for "explain it to a kid" and "X or Y?" picks.

### Bug fixes
- **"Make me a meal plan"** answers in the chat instead of starting a big background goal.
- **No more "let me search again"** endings that never search.

## [0.90.7] – 2026-12-17 · No more false "out of room" errors on finished replies

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **False "ran out of room" errors**: when the chat model's memory was only busy for a moment (often with a quick side
  job's leftovers), a reply that came through could still end with an error about the memory or context being full.
  Burrow now clears that memory and tries again by itself, with no error.
- **A reply stopped part-way by the chat engine** is kept and offered Continue, instead of ending without a word.
- **Continue on a long chat** trims the oldest parts to fit, like a normal reply, instead of stopping with an error.
- **Long answers that keep going by themselves** keep the answer so far (with its pictures and sounds) when the
  memory runs out, instead of a "memory is full" note.
- **Compare models** tries once more when the engine's memory was briefly busy.

## [0.90.6] – 2026-12-17 · Check chat answers asks new questions

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Check chat answers asks new questions**: 101 questions that passed every recent run are retired (10 of them are
  still spot-checked each run), and 38 new scenarios were added: trick questions, pushing back on a right answer,
  "which should I pick", plans, explaining simply, writing with limits, times and units, everyday health and money,
  questions about Burrow, new follow-ups and Minecraft.

### Bug fixes
- **"What about the deluxe one?"** after an answer from the web now searches again for it, instead of answering
  without a search.

## [0.90.5] – 2026-12-17 · Next-step buttons always show under web answers

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **Next-step buttons under web answers**: when the helper can't think of one, the answer's own closing offer
  ("Want me to narrow these down by size?") becomes the button, or "Search again with different wording".
- **Check chat answers** counts steps written inside a page as steps.

## [0.90.4] – 2026-12-17 · Fixes from the seventh chat check

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **No story buttons outside stories**: "Draw this scene from the story" no longer shows under answers like TV deals
  or flight prices.
- **Check chat answers judges fairer**: steps written as bold-headed paragraphs count as steps, and a few answers
  that were right are no longer marked wrong.

## [0.90.3] – 2026-12-17 · Faster start for the chat model and the first picture

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Performance fixes
- **The chat model loads faster when you open Burrow.** Before, the model was read from your drive in small 1 MB
  pieces through Windows' file cache. On a 3090 test PC that took 21 of the 24 seconds the engine spent getting
  ready, at about 0.9 GB a second. Burrow now has the engine read straight from the drive in 64 MB pieces, which fast
  SSDs handle much better. This helps every chat model on every Windows PC, not just one model.
  - If Burrow has just put the model in spare RAM (for example after drawing pictures), it still uses the cached
    read, because that is quicker then.
  - If the engine can't start this way, Burrow loads the model the usual way and remembers to do that for that model.
- **About 1 to 2 seconds less before loading starts.** Burrow used to ask the chat engine which switches it knows
  every time it opened (which starts the engine's graphics parts). It now remembers the answer until the engine
  changes, and starts loading sooner after opening.
- **The first picture after opening Burrow starts much sooner.** Starting the picture engine took 52 to 86 seconds
  on a 3090 test PC. Burrow now starts it quietly in the background once the chat model is ready, with no picture
  model in it. It only does this when the graphics card and RAM have room for it next to the chat model, and it is
  closed again if a bigger chat model or low RAM needs the space.
- **More of the last picture model is read into spare RAM ahead of time.** Before, a picture model bigger than the
  spare RAM was skipped completely. Now as much as fits is read in, so less has to come from the drive.
- **The "Starting the image engine" message shows the real wait on your PC** (for example "about 40 seconds")
  instead of always saying "the first time takes about a minute".
- **The start-up health check waits for the chat model to finish loading**, so it doesn't use the drive at the same
  time.

## [0.90.2] – 2026-12-17 · Bug hunt: tool tabs, "Get it" buttons and the Trash

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Deleting a project together with its chats sends those chats to the Trash** for 24 hours, like any deleted chat.
  Bring one back from **Chats → Trash** and it returns as a plain chat. Before, they were gone at once.

### Bug fixes
- **Tabs on the tool pages stay on the page.** Clicking a tab on Minecraft, Game maker, 3D, Studio, Audio and video,
  Design, Learn, Helpers or Apps and bots used to throw you back to the home page.
- **"Get it" works for the add-on tools.** The download button for the Manga Colorizer, the picture editor, music and
  sound effects, talking clips, figures and 3D from photos did nothing (an error behind the scenes). The downloads
  now start.
- **The Trash keeps what you put in it.** A chat you deleted while Burrow was still finishing a reply (or saving a
  setting) could pop back out of the Trash, and a chat you restored could slip back in. Now only Delete and Restore
  move a chat in or out.
- **The Artifacts page no longer lists pages from chats that are in the Trash.**
- **Uploaded files no longer stay behind when a project is deleted with its chats.** They now go when those chats
  leave the Trash.
- **3D print helper: a file it can't read gets a plain message** instead of "Internal Server Error".

## [0.90.1] – 2026-12-16 · A Trash for deleted chats, and fixes from the first test of the new answers

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Trash for deleted chats**: a deleted chat waits in the Trash for 24 hours before it's gone for good. Open
  **Chats → Trash** to bring one back, open it again, delete it for good now, or empty the whole Trash. Incognito
  chats are still deleted straight away.

### Bug fixes
- **Asking for a mod plan no longer opens the Minecraft page.** That page is for resource packs, builds, mobs and
  servers; mods are made right in the chat. Asking for a plan or advice also no longer starts a project by itself.
- **The thinking summary says what it decided**, not a note about how long or how formatted the reply should be.
- **No second row of buttons** under a reply that already shows a choice card.
- **No "let me search again" in a reply** (it can't search mid-reply) and no sending you off to check a website.
- **No "Great pick!" openers**, and several questions go on one card instead of a list at the end.

## [0.90.0] – 2026-12-16 · Manga Colorizer

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Manga Colorizer** (All tools → Manga Colorizer, or ask a chat to colour your manga): drop in black-and-white
  pages, a whole chapter folder, or a .zip/.cbz file, and Burrow colours them with an installable picture model.
  - **Clean lines and lettering**: the colours go under your original full-size page, so every line, letter and bit
    of screentone stays exactly as drawn. Speech bubbles can stay paper-white.
  - **Same colours on every page**: add a coloured cover or character sheet, or pick your saved characters (their
    portrait and colours are used). With no reference, coloured page 1 guides the rest.
  - **Page 1 first**, with a before/after slider, then "Colour the rest". Each page is saved as soon as it's done, so
    if Burrow closes, it carries on where it stopped.
  - **Downloads** as a comic file (.cbz), pictures (.zip, optionally with the originals) or a PDF.
  - Two download sizes: Burrow picks the one that suits your graphics card, and it goes through the usual memory
    checks (the chat model is put away while it works).

## [0.89.1] – 2026-12-16 · Blocks shown as 3D cubes, and fixes from the sixth chat check

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Blocks as 3D cubes**: block designs on a design sheet show the block from a corner, with its top, side and
  bottom next to it. The designer can draw a different top and bottom (grass, logs), and a block with its own top or
  bottom downloads with every face.

### Changes
- **Fewer needless web searches**: well-known explanations and everyday how-tos ("SSD vs NVMe", "how do I boil an
  egg") and changes to the last answer ("make it for 8 people", "simpler") are answered straight away.
- **"Near me" asks where you are** instead of guessing a town from search results.
- **Shorter answers from web results**, and "simpler" gives a clearly shorter answer.
- **The speed alarm says why** when the chat model was loaded differently (part of it in normal RAM, or a much
  longer memory), and test chats from Check chat answers no longer count toward speeds.

### Performance fixes
- **Check chat answers no longer slows replies**: it only gives the chat model more memory while the whole model
  still fits on the graphics card.

### Bug fixes
- **Design sheets no longer stop with "No chat model could be loaded"** while the chat model is still loading.
- **Design sheet titles fit** instead of being cut off.
- **Next-step buttons show under sourced answers** again.

## [0.89.0] – 2026-12-16 · Answers and thinking more like Claude's

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Choice cards explain themselves**: a line on what's going on, each option's main upside and downside, and why
  the recommended one fits you.
- **Thinking you can read**: the thinking box is split into short titled steps (tap one to read it), and when it's
  done the closed line says what it settled on.
- **Progress lines say why**: "Searching the web for … since prices change", and tools carry a few words on why
  they're being used.

### Changes
- **A clear pick, with reasons**: "which should I get?" answers name one pick first, the reasons, the main downside,
  and when the other choice is better.
- **Says what it checked**: answers built from web results, your files or tools end with one "Checked:" line, and
  guesses are called guesses.
- **Better thinking habits**: when thinking is on, the model gets a short guide (what's asked, what it knows, two
  ways, pick one, check every part) and is told not to go round in circles.
- **Plans and fixes explain why** each step is there, and say what caused a problem before the fix.
- **One offer at the end** of a reply instead of a list of questions.

## [0.88.3] – 2026-12-15 · Easier-to-read design sheets, and fixes from the fifth chat check

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Design sheets are easy to read in the chat**: versions show two to a row, bigger, with clean pixels (no grid
  lines) and bigger names.
- **"Check chat answers" makes sure the chat model has its usual memory** before it starts, and the summary says how
  much it had. The fifth check ran with only 4K, which made 5 answers fail and 2 follow-ups forget the question.

### Bug fixes
- **A turn that's still too big after trimming gets a second, tighter try** instead of an error.
- **Real photos aren't followed by a drawn map or picture of the same thing.**
- **The check's own answers**: "days until Christmas" is worked out on the day of the run, and "What graphics card
  do I have?" passes with a short, right answer.

## [0.88.2] – 2026-12-15 · Ready for new model kinds

A small update. Nothing you see changes.

### Changes
- **Recommended model lists keep working when new model kinds arrive.** If a newer Burrow adds a kind of model this
  version doesn't know yet (3D models are planned), this version skips those entries instead of ignoring the whole
  updated list.

## [0.88.1] – 2026-12-10 · Lighter automatic checks on GitHub

Nothing changes inside Burrow. This update only makes the automatic checks that run on GitHub after each change
use less time.

### Performance fixes
- **Fewer, shorter automatic checks.** Changes that only touch notes or docs skip the app tests, a newer change
  stops the older check that was still running, downloads are reused between checks, and a stuck check stops on its
  own instead of running for hours.

## [0.88.0] – 2026-12-09 · More image models download and run

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **GGUF image models work.** Many image models on Hugging Face come as GGUF files: the same model packed smaller,
  in sizes like Q4, Q5 and Q8. Burrow now lists those files, downloads them and draws with them, so smaller graphics
  cards can run models that were too big before. The add-on that reads them comes inside Burrow (nothing extra to
  install), and it's the only add-on the picture engine ever loads.
- **"Best for you" and fit labels on each file**, worked out from your own graphics card: fits, runs slower (part of
  it waits in normal memory), or too big.
- **The full Z-Image, not just Turbo.** Recommended setups that offer Z-Image Turbo now also offer the full Z-Image
  (and its quick INT8 copy): more varied pictures and finer detail, about 30 steps a picture instead of 8. It gets its
  own settings and a working "things to avoid" box by itself.

### Changes
- **Models that can't run in Burrow say so in the Hugging Face list**, with the reason in plain words, and sit at the
  bottom so the ones that work come first. Repos in the "diffusers" folder layout (made for other programs) get a
  button to open a ready-made one-file copy when there is one, for example Z-Image Turbo or Flux.1.

### Bug fixes
- **"No .safetensors model files here" on GGUF image repos**, and the "needs a single .safetensors file" message on
  repos that also had GGUF files: those files are now offered for download.

## [0.87.0] – 2026-12-09 · Pixel Designer for Minecraft

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Pixel Designer** (All tools → Pixel Designer). Describe a Minecraft texture, a 3D block model or a whole building
  and Burrow designs it. Your picture model draws a first draft, then your chat model edits the real pixels, boxes or
  blocks with drawing tools. A chat model that can see pictures looks at every version and fixes what's wrong. Ask for
  changes in plain words ("make the handle darker"), undo, or edit the pixels by hand.
- **Design sheets from a chat.** "What could my Minecraft item look like?" now comes back as a sheet of several
  different real 16×16 Minecraft textures, not ordinary pictures. "Build me a cabin in Minecraft" and "make a 3D chair
  block model" go to the Pixel Designer too. This works with any chat model, including ones that can't see pictures.
- **Buildings as data packs**: drop the ZIP in your world, type one command, and it builds.
- **3D block models as mod files or a resource pack** (it can also wear one of your designed textures).
- **Memory check before each design**: Burrow checks that the chat model and the picture model each fit on this PC's
  graphics card and that there's enough RAM to swap between them. If not, the chat model designs by itself and says why.
- **Pixel-art add-ons suggested for your picture model's family**, plus a chat model that can see pictures when yours
  can't, picked to fit your own PC.

### Changes
- Minecraft texture requests in a chat go to the Pixel Designer. With no chat model that can run, they still use the
  Game art texture maker.

## [0.85.2] – 2026-12-09 · Model menu fits in project chats

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **The model menu no longer gets cut off on a project page.** When there isn't room above the button, it opens
  downward instead, and it always fits the visible area and scrolls inside. The same fix applies to every drop-down menu.

## [0.85.1] – 2026-12-09 · A Story facts list for every project chat

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Story facts button** at the top right of story and project chats (and **Story facts** in every chat's title
  menu). It shows how many suggested facts are waiting. It opens one list with two parts: **Waiting for you** (facts
  Burrow suggested: tick, fix the wording, then Add or Dismiss) and **Saved** (every fact already kept, which you can
  fix or remove). **Look for new facts** reads the newest messages.
- **Story facts in chats outside a project.** They're kept with that chat and the AI keeps the story true to them.
  In a project they're still shared by every chat in it.
- **Burrow knows where its own buttons are.** Ask the chat "where do I see the story facts?" (or the Story keeper,
  Story map, Next chapter, project notes, chat settings, export, flashcards) and it answers with the clicks.

### Changes
- **Suggested facts are kept.** Closing the window no longer throws them away: they stay under Waiting for you
  until you add or dismiss them. A fact that's already saved isn't suggested or saved twice.
- **"Story notes" in the chat title's menu is now "Story facts"**, opens the same list, and is there in every chat.

## [0.85.0] – 2026-12-09 · Clear steps for models that need a sign-in

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **"Login needed" now explains itself.** Models whose makers ask for a free Hugging Face sign-in say so in plain words,
  with three steps to get access and a button that opens the right Settings card. Download stays greyed out until a
  token is saved, so it can't fail halfway.
- **Files without a size name show "Unlabeled"** (hover to see the file name) instead of a bare "GGUF".
- **The file list no longer mentions the picture-model icon**, which went away with the new star rules.

## [0.84.1] – 2026-12-09 · Trusts the version you name; "show me" for game things

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Burrow trusts the version you name.** Ask for a mod for Minecraft 26.1.2 and it writes it for 26.1.2, instead of
  asking whether you meant an older version it remembers. It picks small details (mod id, names) itself and asks
  at most one question.
- **NeoForge mods use the starter for your Minecraft version**, or the closest one that isn't newer, instead of
  always the newest (a 26.1.2 mod got the 26.4 beta starter, and the reply asked you which one you meant).
- **No promises of work Burrow can't start**, like "I'll start a cleanup thread".
- **"Check chat answers" has 4 new questions** (two Minecraft 26.1.2 mods, what's new in Minecraft 26.1, and the
  grass block texture), 123 in all.

### Bug fixes
- **"Show me the texture for a Minecraft grass block"** links where you can see the real one, instead of showing
  unrelated grey photos and starting to make a new texture.

## [0.84.0] – 2026-12-09 · Test models: ready-made tests on several models, side by side

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Test models.** Compare models now has a second tab, **Test models** (also under Models and All tools). Tick the
  models you want and the kinds of test, press Start, and Burrow gives each model the same ready-made prompts, one
  model at a time. You get a table side by side: overall score, a score for each kind of test, coding tests passed,
  writing speed, time to the first word, reading speed, load time, graphics card memory, PC memory, context and
  total time, with the best in each row in green. Open any test to read every model's answer next to each other.
- **Coding answers are really checked.** 15 coding prompts (Python and JavaScript, easy to hard, including fixing a
  broken function). Burrow takes the code from each answer and runs it against hidden tests in its locked sandbox
  (no internet, no access to your files), so "passed 6 of 6" means the code actually works.
- **Reasoning, following instructions and writing tests** with right answers or exact rules (JSON only, exactly 3
  bullets, a word limit, banned words, all capitals).
- **Everyday questions as an extra.** The quick set from Check chat answers can run on each model through Burrow's
  real chat, with web search and tools (slow, so it's off by default).
- **Safe on your PC.** Models load one at a time through the usual fit checks; a model that doesn't fit is skipped,
  never forced. Your chat model is put back afterwards. Past results are kept, and **Copy summary** gives Claude
  the whole table and every miss.

## [0.83.9] – 2026-12-09 · Civitai search works again

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **Models → Get image models → Civitai works again, for both Models and LoRAs.** Civitai changed how its search
  checks one of Burrow's settings and turned every search down with "error 400". Burrow now notices that, asks the
  other way, and remembers what works.
- **Civitai problems are explained in one plain sentence.** Civitai's own message is folded under "Details", and
  Copy for Claude still includes it.
- **The "What's new" notes show arrows and other symbols correctly.** An arrow like "Models → Get chat models"
  showed as jumbled letters on Windows. Long notes also no longer break in the middle of a sentence.

## [0.83.8] – 2026-12-09 · Model picks worked out for your own PC

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Every model pick now shows how much of your own graphics card it takes** ("Fits your card · about 12 GB"), and
  the RAM picks show "about X GB on your card + Y GB in RAM" with a speed note for your PC.
- **Pick descriptions no longer mention one particular graphics card or memory size.** Sizes and speeds come from the
  PC Burrow is running on.

### Bug fixes
- **Gemma models no longer show "Fits (just)" when they fit easily.** Burrow counted their chat memory as if every
  layer remembered the whole chat; most Gemma layers only keep the last thousand or so words. This also fixes the
  sizes shown for Gemma models after download.

## [0.83.7] – 2026-12-09 · Clearer model errors, no models that can't run, no false "chat is too long"

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Model errors are short and readable.** When a chat model can't start, the box now says why in one plain sentence.
  The chat engine's own log sits under "Details" in a box that scrolls, with a "Copy details" button. The box is
  solid, so the greeting behind it no longer shows through.
- **Models that need a different program are marked.** Some GGUF downloads (for example "Strata" builds) are made
  for another program with its own engine, so Burrow's chat engine can't run them. Burrow now reads the kind of model
  before you download: search puts these at the bottom with the reason, their files can't be downloaded, and one
  already on your PC shows "Won't run" in the model menu instead of failing after a long wait.
  Repos that are tagged GGUF but hold no GGUF model file (only files for other programs) are marked the same way.

### Bug fixes
- **No more false "This chat is too long".** Any error that mentioned "context" or "tokens" showed that title, even a
  short chat. Now it only shows when the model's memory really is full.
- **A turn that doesn't fit is trimmed and answered.** Web pages read for a reply could fill the model's memory on
  their own. They now take at most half of it, and if the engine still says it's full, Burrow trims the oldest parts
  and tries again by itself. If the reply was already written, it's kept with a Continue button instead of an error.
- **The same message isn't saved twice.** Sending a message again after it got no reply now answers the one already
  in the chat.

## [0.83.6] – 2026-12-09 · Fixes from the third chat check

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Everyday questions get shorter answers**: "is it OK to…", "is it bad to…" and "how often should I…" lead with
  the answer and keep to the few points that matter.

### Bug fixes
- **"What graphics card do I have?" gets a real answer.** Burrow tells the chat this PC's graphics card, memory and
  processor when you ask about your own PC, instead of the model trying to run a command.
- **Suggested next-step buttons show up more often.** Suggestions written as a numbered list were thrown away.
- **"Write a complaint email about my internet…" no longer searches the web first** ("internet" was read as "search
  the internet").
- **"Who is the current CEO of…" is checked on the web.**

## [0.83.5] – 2026-12-09 · Two kinds of model picks: on the card, and card + RAM

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Picks that use your normal RAM too.** Models → Get chat models and Recommended setups now show two lists: models
  that fit on your graphics card (fastest), and bigger, higher-quality sizes that keep part of themselves in normal
  RAM (smarter, a little slower). Each shows about how much goes in RAM, and says so if your PC doesn't have enough.
- **A second badge in a model's file list.** The star marks the best quality that fits on your graphics card, and
  "Uses RAM" marks the best quality that still runs well with part of it in RAM.

### Bug fixes
- **The star no longer goes to a very small size.** It used to prefer sizes that left room for a picture model, so
  it could star a low-quality IQ2 file. Burrow swaps chat and pictures by itself, so the star now goes to the best
  quality that fits.
- **Look-alike rows in a file list now say how they differ** (for example "v2" or "split download") instead of
  showing the same size name twice.
- **Every size in a file list now shows its real memory use.** Burrow read the true size of only the first six
  files; it now reads them all.

## [0.83.4] – 2026-12-09 · Web search runs again for news, prices and deals

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **News, prices, deals and "what's the latest" questions search the web again.** In 0.83.3 about 20 of them got
  no search at all and replied "the search didn't finish". The small model that picks the searches sometimes wrote
  only a heading, or said no search was needed. Now Burrow searches the question's own words whenever that happens
  on a question that is plainly about something that changes.
- **When the reply itself asks for a web search, Burrow does that search** and writes the answer again from what it
  found, instead of giving up.
- **"Are you sure? Check online" checks your earlier question**, not the words "are you sure".
- **Answers that used the chat's own search tool list their sources too.**
- **Replies no longer tell you to switch a setting** when a search finds nothing; they offer to try other words.

## [0.83.3] – 2026-12-08 · Cleaner web answers, from reading every answer of the chat check

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Sources are numbered 1, 2, 3** in the order the answer uses them, like Claude, instead of the search's own
  numbers ([6], [7], [8]).
- **Quick how-tos are shorter**: the best way first, a short numbered list for steps, not every possible way.
- **Searches use your country** for prices, rules and services (a US user got UK and Australian passport fees).

### Bug fixes
- **No more unrelated sources.** Results that have nothing to do with the question (Excel help pages under a car
  answer) are dropped before Burrow reads them, and never added to the Sources list.
- **Wikipedia and Wikimedia pages open again**, so "show me…" can find real photos (they refused Burrow before).
- **Fewer "search said 202" failures**: searches are spaced out and retried once.
- **No raw "<tool_call>" text in replies.** When the model writes a tool call instead of an answer, it's taken out.
- **"Make it move" is only suggested under a picture**, not under a list of TV deals.
- **"Write a batch file…" puts the file in the reply** instead of saving it as one of your tools.
- **"Draw…", "generate an image…" and "what's today's date?" don't search the web first.**

## [0.83.2] – 2026-12-08 · Fixes from the first full chat check

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **"Show me…" never draws an AI picture of a real thing.** When Burrow can't fetch real photos, it now looks the thing
  up on the web and links real photos instead of drawing one. The step now says why the photos couldn't be fetched.
- **Web searches no longer search for "NEW queries:".** The model sometimes copied a word from its instructions into
  the search box; those words are now cleaned out.
- **Sums are worked out, not looked up.** Tips, unit conversions, pay, mortgage and fuel sums with all their numbers in
  the message answer straight away instead of searching first. Well-known explanations, rewrites and changes to a
  recipe it just gave don't search either.

## [0.83.1] – 2026-12-08 · Check chat answers: a test bank of everyday questions

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Check chat answers (Settings → Updates and help).** Burrow asks your chat model 119 everyday questions by itself,
  one after another: news, prices and coupons, car and home fixes, "show me…" real things, how-tos, sums and units,
  local questions, health basics, PC help, code, writing, and follow-ups (including pressing a suggested button).
  Each answer gets quick checks (did it search, list sources, use today's date, stay on topic, skip hedging, avoid
  making AI pictures of real things, avoid UK-only answers…). Everything is saved in the logs folder so Claude can
  read the answers and judge them. The test chats change nothing (tools only pretend, no pictures are drawn) and are
  deleted afterwards. A quick check (2 questions of each kind) takes about 20 minutes, the full one about an hour.
- **The same questions are checked on every change, without a model.** For each question, Burrow's automatic test
  run checks what the app itself decides (search or not, tools or not, story or not, code or not), so a change that
  breaks everyday routing is caught before release.

### Bug fixes
- **Quick questions answer sooner.** Simple sums, unit questions ("how many ounces in a pound"), name ideas, messages
  to write for someone, rewrites and "what can you do?" no longer stop to decide whether to search the web first.
- **"Make this sound more professional" just rewrites it**, instead of offering clips, songs or settings.
- **Coding help is spotted in more ways**: a pasted error message, "write a batch file", or "fix this:" with a line of
  code now get coding mode's careful settings and self-check.
- **"Show me what … looks like"** now finds real photos too, like "show me …" already did.

## [0.83.0] – 2026-12-08 · Smarter replies, part 2

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **"Show me" a real thing shows real photos.** "Show me the Eiffel Tower" now shows real photos from Wikimedia
  Commons, each linked to where it came from, instead of four AI drawings. Burrow still draws when you ask it to draw,
  make or imagine something.
- **Several jobs from one message.** "Draw her at the harbor, make it move, and add calm music" shows a plan card and
  starts every job in order (the clip starts as soon as the picture is drawn).
- **Long writing goes in a document.** A long guide, plan or report opens in the side panel as a document you can
  edit and download, and the chat keeps a short opening.
- **A heads-up before big jobs.** Clips, music and 3D models say how long they take before they start, with Go, "Go,
  and don't ask again", and Not now.
- **It learns from your corrections.** "No, it's AWD" is remembered for the rest of the chat.
- **It understands your photos.** Send a photo of a part, a plant or an error with "what is this?" and Burrow looks at
  it first, then searches the web for exactly that.
- **One card for vague big asks.** "Make me a game" gets one card with two or three quick choices and a Start button.

### Changes
- **New base instructions, in the style of Claude's.** Warm and direct, answer first, no flattery, says when it's
  unsure, owns mistakes without long apologies, and uses the least formatting that's clear. They're sized to the model:
  small models get a short core, big models with room to spare get the fuller guidance.
- **It knows where you are.** Burrow tells the model your country from Windows, so prices, shops, units and services
  fit (no more UK-only discounts for a US user). You can set it yourself with the `region` setting.
- **No more either/or guesses.** It states what a source says, or says it isn't sure.
- **Numbers get checked.** Questions about prices, specs and release dates search the web first; prices that no search
  backed up are marked as rough.
- **"Make it move" is one button.** The separate "Animate" and "Make it move" links under a chat picture are merged.
- Plain chats no longer show story wording on pictures ("In the story", "Click the picture you want in the story").

### Bug fixes
- When a picture needs a second try, or fails, the chat now says what happened in one line, with Try again. A clip
  that runs out of graphics memory is tried once more as a shorter clip.

## [0.82.0] – 2026-12-08 · Smarter replies, closer to Claude

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **The AI knows what Burrow can do.** Every chat gets a short list of what Burrow can do on your PC, kept short so
  it fits small models too, so it never says it can't make clips, textures or mods when it can.
- **It checks its own pictures.** When a picture is done, a small picture reader (on the processor, not the graphics
  card) checks it shows what was asked. Of four, the best match goes first. If none does, the next reply says so and
  offers to redraw.
- **Blanks get a question.** A message with a blank left in it, like "chat with NAME", gets a quick question or a pick-one
  card first instead of a story about "NAME".
- **Web answers always show their sources**, numbered like the results.

### Changes
- **Answers come first, without filler.** Plain chats lead with the answer or the result and say plainly what worked
  and what didn't. Characters and stories keep their own voice.
- **Big jobs get every part done.** "A mod with five copper tools, textures and recipes" covers all five, not a sample.
- **Searches again by itself.** When the first search finds little, Burrow searches again with other words instead of
  asking you to reword it. "Search again with different wording" now searches your earlier question.
- Web answers compare dates with today (nothing in the past is called upcoming), keep leaks and rumors apart from
  official news, and prefer official sources.
- The reply always matches what its tools did ("started a clip" never turns into "I can't make clips").
- Mods, apps and code get deeper thinking; logo, picture and texture asks skip it, so they start sooner.
- Takes your words as you wrote them (no "you probably misheard"), asks the one fact that changes the answer early,
  doesn't make up prices, and searches known problems for a specific car or device (make, model and year).
- Next-step buttons under replies suggest things to do next ("Make it move" under a new picture) before questions.

## [0.81.4] – 2026-12-08 · Right-click to fix spelling

### Bug fixes
- **Right-click a misspelled word to fix it.** In the chat box (and every other text box), right-clicking a word with
  a red squiggle now shows spelling suggestions to pick from, plus Cut, Copy, Paste and "Add to dictionary", like any
  normal Windows text box. Right-clicking selected text lets you copy it. Right-clicking a picture still copies it.

## [0.81.3] – 2026-12-08 · Model picks on the Models page, and truer sizes before you download

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **"Recommended for your PC" is back where you look for models.** Models → Get chat models now starts with the chat
  models Burrow recommends for your graphics card, with the same Standard switch as the setups page and a Get button on each.
  "See full setups" opens the whole Recommended setups page (also in All tools).

### Bug fixes
- **Expert models (like Qwen4 35B-A3B) no longer show red "too big" when they fit.** Before you download, Burrow now
  reads the first few MB of the file on Hugging Face to see what really goes on the graphics card, instead of
  guessing from the file name. Builds that keep a bigger table on the drive than Burrow guessed now show the right
  size, and expert models that are a bit too big say they fit with some experts in normal RAM, the same as after
  the download.

## [0.81.2] – 2026-12-08 · Fixes from the first chat-first test

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Copy a picture.** Right-click any picture to copy it, then paste it anywhere with Ctrl+V. The picture viewer has a
  Copy button too.
- **A swap log.** Each switch between the chat model and the picture model is written to `logs/swaps.log`, step by
  step with seconds and free RAM, so slow switches can be tracked down.

### Changes
- "Make it move" before a picture exists now shows a line under the reply saying the picture starts moving once it's
  drawn, and the AI no longer says it can't make clips.
- After a card (models to download, a logo or texture started on its page), the reply stays short instead of also
  building its own page of the same thing.

### Performance fixes
- **Faster switching between chat and pictures on 32 GB PCs.** Burrow now counts the part of Qwen4 that stays in RAM
  (its word table, 14 to 22 GB) before keeping the picture model in RAM too. Before, both were kept, Windows ran out of
  RAM and swapped to disk, and each switch took 40 to 150 seconds.

### Bug fixes
- "Make me a Minecraft mod … with their own textures" made a single texture instead of the mod. Whole mods go to the
  mod builder again; "make a texture for …" still goes to Game art.

## [0.81.1] – 2026-12-08 · Updates you can see, and no "missing files" message while updating

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Update now shows the installer's progress bar.** Before, the update ran with nothing on screen for a minute or two,
  so it was easy to think Burrow had closed and open it again too early.

### Performance fixes
- **Updates are about a minute faster** when Burrow is installed for every Windows account. Setup no longer resets the
  sharing rights of the shared engines and models folder on every update (only the first time it makes the folder).

### Bug fixes
- **Opening Burrow while an update is installing no longer says "This copy of Burrow is missing some of its files".**
  It now says Burrow is updating and opens by itself when done.

## [0.81.0] – 2026-12-07 · Ask for settings and page tools in the chat

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Change settings by asking.** Say "make the text bigger", "switch to light mode", "turn on read aloud" or "zoom to
  125%". It changes right away, and a small card under the reply has an Undo button.
- **Start page tools from the chat.** "Make a logo for my bakery", "make 3D models of a sword and a shield", "a ruby
  ore texture", "an icon pack for potions", "game tiles for a snowy forest", "sound effects for a space game", "looping
  music for a boss fight" and "teach me guitar chords" start on their page, with an Open button under the reply.
- **A first-run card on the home screen.** With no AI model yet, the home screen shows the setup that fits your
  graphics card and one Get it button, with the download progress right there. Other choices are one click away.

### Changes
- **The chat only looks at the tools a message is about.** "Put the dentist on my calendar" offers the calendar tools,
  not all 25, so smaller models answer faster and pick better. Messages that match no area still get every tool.
- The help guides no longer point at the old More menu.

## [0.80.1] – 2026-12-06 · Make it move in stories, and a tool log for testing

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **A tool log for checking how the chat picks tools.** Burrow writes one line per message to
  `logs/chat-tools.log` in its folder: whether it offered the chat its tools, and which ones the AI used. It stays
  on your PC, so Claude can read it when checking test results.

### Changes
- **Story and character chats understand "make it move", "turn this into a clip", "get me a faster model",
  "train her look" and "write the next 3 chapters".** Other story messages still skip the tools, so stories stay as
  fast as before. In any chat, "a 5 chapter story" now gets a plan card before it starts.

## [0.80.0] – 2026-12-06 · Chat-first: just ask, Burrow does the rest

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept, and every page is still there.

### Additions
- **"Pick one" cards in the chat.** When there's a real choice to make, the AI shows 2 to 4 options as buttons, with
  the best one marked Recommended. Your tap goes back as your next message.
- **Ask for a better model.** Say "get me a faster story model" (or a picture, LoRA or video model). Burrow checks
  the recommended models against your graphics card and shows the best three that fit, each with a Get it button.
- **Make it move, from the chat.** Say "make it move" or "turn it into a clip". The latest picture in the chat
  becomes a 5 second clip right where it is. With no picture yet, the next picture the AI draws starts moving by
  itself. With no video model yet, a card offers to download one.
- **The chat opens the right page for you.** For work that needs a full page (a Minecraft mod, a logo, subtitles), an
  Open button shows up under the reply.
- **All tools**, in your name menu at the bottom left: every page Burrow has, grouped, with an example of what to
  say in a chat instead and an Ask button.
- **Name a character to start with them.** "Chat with Mira" or "@Mira" on the home screen starts a chat with that
  character, without using the picker.

### Changes
- **The sidebar shows only what Claude's does:** New chat, Search, Chats, Projects and Artifacts, then your chats.
  The 17 pages under More moved to All tools. The Inbox only shows up while something is waiting for your answer.
- **The home screen is just the box.** The Write / Story / Picture / Learn / Code idea buttons are gone, and the
  character picker hides until you ask for it (+ menu → Talk to a character).
- The AI now uses Burrow's tools for you instead of telling you where to click.

## [0.79.0] – 2026-12-06 · Everything works in the Windows app, no Docker needed

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **The coding helper's sandbox works in the Windows app.** Builds, tests, "run code" answers, tool-making and
  Discord bots used to need Docker. Now **Code → Set up the sandbox** downloads the tools it needs (Git's bash,
  Python, Node.js and Java, about 600 MB, once) into Burrow's own folder. Commands run locked down by Windows itself:
  they can only change the project's own files, downloads are blocked unless you allow internet for that command,
  and each one has a memory, process and time limit.
- **Use from your phone works in the Windows app.** Turn it on in Settings → Privacy (with a PIN). Burrow restarts
  once; when Windows asks, allow Burrow on Private networks.
- **Backup folder works in the Windows app.** Settings → Backup and restore can save into any folder on your PC.
- **Reset Burrow PIN** in the Start menu, for when you forget the PIN.

### Changes
- The README now only shows the Windows app. The Docker version stays as an optional extra at the end.
- Windows app screens no longer show Docker steps (storage, clean up, RAM tips, connectors, shut down).

### Bug fixes
- **Night-time automatic updates now run in the Windows app.** A leftover Docker check stopped them from ever
  starting.

## [0.78.4] – 2026-12-06 · Chats in a project know the project

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **Chats inside a project now always know the project.** Its name, what it's for (the description), its
  instructions and the names of its notes and files go to the AI in every chat in that project. Before, a project
  with only a description sent nothing, so asking "what is this project for?" got "what project?". The quick
  helper that answers while pictures are being made, and coding answers in a story chat, get it too.
- **The suggested next messages under a reply fit the chat.** They no longer repeat sample ideas like "Add a dark
  mode" in chats that have nothing to do with them, and in a project they know what the project is about.
- **Suggestion buttons are small again.** A style from the Studio page made them show as big empty-looking squares.
  The buttons with choices the AI offers in a reply had the same problem and are fixed too.

## [0.78.3] – 2026-12-06 · Qwen4 loads much faster on Windows

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Performance fixes
- **Qwen4 chat models load much faster on Windows.** Burrow used to map the whole 20 GB model file into memory,
  which could make loading crawl for 2 minutes or more when RAM was busy (the chat engine itself warned about it).
  Now the model is read in once, like every other model, and only Qwen4's big word table stays on the disk. If an
  engine ever can't start that way, Burrow quietly goes back to the old way for that model and remembers it.

## [0.78.2] – 2026-12-05 · Testing mods in Minecraft 26.x works again

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **Build, then test in Minecraft** and **Test in Minecraft** now fetch Java 25 for mods made for Minecraft 26.1 and
  newer (what new Fabric mods use). Before, Burrow fetched Java 21, so the game could not start and the fix-it helper
  chased the wrong problem. The one-click Minecraft server gets the same right Java for 26.x.

## [0.78.1] – 2026-12-05 · Updates go over the Burrow you have

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **Updating no longer installs a second Burrow.** Since v0.54.1 the installer asked "for all users" or "for me only"
  every time, and its default could put a new copy in a different folder next to the old one, so people had to delete
  Burrow before each update. Now Burrow-Setup.exe updates the copy you already have without asking. It asks only on a
  first install (or if two copies are already there).
- If Burrow is installed for everyone and an update is started "for me only", it updates the shared copy instead
  (Windows asks to allow changes) rather than adding a second one. The Update button does the same.
- A stray copy never opens an older shared copy instead of itself any more. Extra "for me only" copies are still
  removed by themselves the next time the shared Burrow opens. Chats, characters, settings and models are never touched.

## [0.78.0] – 2026-12-05 · Claude style, part 5: every tool page

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- **Every tool page matches the Claude style**: a big title at the top, one roomy column in the middle, and a big
  box to describe what you want on Video, Music and sounds, Studio, Browser, Game maker, Apps and Code, plus the
  picture prompt on Images.
- Calmer cards, labels and tabs on tool pages in the Claude style.

### Bug fixes
- Some text boxes on tool pages (Design, 3D and others) had no border or padding. They now look like every other box,
  in every look.

## [0.77.0] – 2026-12-05 · Claude style, part 4: settings and projects

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Thumbs down teaches**: under the last reply, say what went wrong (too long, wrong tone, made things up and more,
  or your own words) and it's written again with that fixed. Tick "Keep this in mind" to keep it for the whole chat.
- **Think longer** and **More models** in the model menu, with a tag that says how each model fits your graphics card.
- **Settings → Capabilities**: one switch each for pages and apps, pictures, web search, memory and the done sound.
- **Settings → Memory about you**, with **Bring your memory from another AI**: copy one message into ChatGPT or another
  AI, paste its answer back, and pick what Burrow keeps.
- **Settings → Usage**: how full the graphics card, RAM and drive are, and what Burrow did today and this week.
- **Customize page** (your name, bottom left): skills, connectors, styles, prompts and characters in tabs.
- **Welcome** for brand-new installs: your name, what you'll use Burrow for, and light or dark.
- **Projects remember** the model, reply style and Think and Web settings their chats used last.
- **New chat from inside a project**: the + next to the project's name at the top of a chat.
- **Drag chats into projects** from the sidebar.
- **Chat filters** on the Chats page: project, date and "Has pictures".
- **Double-click to rename** a chat in the sidebar, the Chats page or the chat's title.
- **Peek at a chat**: rest the mouse on a chat in the sidebar to see how it ends.
- **Spinner on chats still replying** and a dot on chats that finished while you were elsewhere.
- **Back where you left off**: Burrow opens on the page you were on, at the spot you were reading.
- **Soft done sound** when a reply finishes (off until you switch it on in Settings → Capabilities).

## [0.76.0] – 2026-12-05 · Claude style, part 3: panels and files

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Picture viewer**: click a picture in a chat to see it big, with arrows for the others and Download, Redo, Change
  with words and Animate.
- **Drag pictures out** of Burrow onto your desktop or into another app.
- **Files in this chat** (chat title menu): every file you added, picture drawn and page made, in one panel.
- **File cards** show the start of each file you added; click one to read it in a panel beside the chat.
- **Source previews**: hover a numbered source in a reply to see its title and website.
- **Change a part** of a page: say which part and what should change, and the rest stays the same.
- **Restore an older version** of a page so it becomes the newest one again, without the AI writing it out.
- **Research reports open as a tidy document** beside the chat, ready to read or download.
- **Ideas gallery** on the Artifacts page: ready-made starting points with Remix, which puts the idea in a new chat's
  box so you can change it before sending.

## [0.75.2] – 2026-12-05 · Any PC

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Chat on AMD and Intel Arc cards (desktop app).** On a PC without an NVIDIA card, Burrow now fetches the chat
  engine built for other cards and reads the card's name and free memory through that engine, so the fit checks,
  the memory meter and the recommended picks work there too. Pictures, clips and training still need an NVIDIA
  card.
- **Chat with no graphics card.** A PC with no separate card (or only the graphics built into the processor) gets
  the processor-only chat engine. Models must fit in free RAM with room left for Windows: a long chat memory is cut
  down first, and Burrow refuses rather than let the PC crawl. The Models page shows a "No graphics card" set of
  picks with a small model (Qwen3.5 4B) that a processor runs at a usable speed.
- **A lighter picture model for 12 GB cards**: the quick INT8 version of Z-Image Turbo (6.2 GB) is listed under
  "Other strong picks" on the 12 GB picture setups.

### Performance fixes
- **The helper model uses the graphics card when there is clearly room.** The small helper (titles, summaries,
  quick checks) ran on the processor only. When its whole size fits in graphics memory that is free right now,
  with a margin on top of the usual safety margin, it now runs on the card and answers several times faster. It
  leaves the card the moment a chat model loads or a picture or clip starts, and its memory counts as free in
  every fit check, so nothing else gets less room. Otherwise it runs on the processor as before.

### Changes
- Nothing changes on PCs with an NVIDIA card apart from the helper: the new paths are only taken when the NVIDIA
  tools aren't there.

## [0.75.1] – 2026-12-05 · Faster pictures and clips, round 2

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Quick draw** (Settings → Pictures → Speed, off by default): Illustrious, Pony and other SDXL-type models draw in
  8 steps instead of about 25, roughly 3 times faster per picture. It uses the DMD2 speed-up file (394 MB, fetched
  when you switch it on). Things to avoid in the prompt count for less and pictures look a little different, so it
  is your choice. Steps or a sampler you set yourself always win, and few-step models are left alone.
- **A quick version of Z-Image Turbo (INT8)** is listed under "Other strong picks" on the picture setups: the same
  model stored in a way RTX 20, 30 and 40-series cards work through faster, at half the size (6.2 GB). It is made
  by the picture engine's own team. The full version stays the main pick.

### Performance fixes
- **Newer faster maths, nothing to install.** The picture engine now has its own version of the "faster maths"
  speed-up built in. The speed test tries it first and keeps it only if it is at least 10% faster and the picture
  looks the same; the older add-on is only tried when this one isn't kept. Press **Run speed test** once to try it.
- **Light decoder for Fast clips.** The last step of a clip (turning it into frames) used the full decoder, which
  needs a lot of graphics memory. Fast single clips now use a 45 MB light decoder that takes seconds and far less
  memory (fetched by itself; on by default, with a switch in Settings → Pictures → Speed). HD clips, longer clips
  and continued clips keep the full decoder. If the picture engine can't use it, the clip is made again with the
  full one and the light one stays off.

### Bug fixes
- **A black picture is no longer the end of it.** If a picture comes out black while faster maths is on (it can
  happen on some models), Burrow switches faster maths off and draws that picture again the normal way.
## [0.75.0] – 2026-12-05 · Claude style, part 2: chatting

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Watch it think**: while the AI thinks, its newest thought shows next to the timer. Afterwards it says "Thought
  for N seconds".
- **Steps fold into one line**: once a reply has used two or more tools, they fold into "Used N tools".
- **Retry with options**: the arrow next to Retry now offers Try again, Shorter, Longer, More detail and Simpler
  words, as well as trying another model.
- **Up arrow edits your last message** when the box is empty.
- **Unsent text is kept per chat**, so a half-written message is still there when you come back.
- **Send while it's still replying**: your next message waits and goes as soon as the reply ends (Edit or cancel it).
- **Stop puts your message back** in the box when you stop before any words were written.
- **Esc stops a reply**, and **typing anywhere** on the chat page goes straight into the box.
- **The / menu**: type / in the box for quick actions (new chat, saved prompts, reply styles, files, research,
  try again, shorter, longer, outline and more).
- **Copy options** next to Copy: plain text, with formatting (for Word, Docs or email) or Markdown.
- **Tables** in replies have Copy (pastes into Excel or Sheets) and Save as spreadsheet.
- **Code boxes** have Wrap, Download (with the right file name), Open (a roomy side panel) and Copy.
- **Pretty maths**: formulas in replies are drawn properly.
- **Long messages you sent fold** with Show more.
- **A bigger box** for long writing: the expand button appears once your text gets long.
- **Friendly error cards** with Try again, instead of raw error text.
- **Model loading shows in the box** while the chat model starts.
- **Continue in a new chat**: starts a fresh chat with a short summary of this one (chat menu, the / menu, and the
  "getting long" note).
- **Link cards**: a link on its own line shows as a small card with the site's name and address.

## [0.74.3] – 2026-12-05 · Bug fixes from a check of recent updates

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **Video LoRA search works again.** Searching Civitai for video LoRAs (Video → LoRAs) always failed since v0.53.0.
- **Minecraft → World no longer blanks the whole app.** Opening that tab before its options loaded crashed Burrow's
  window to a white screen until you reloaded.
- **One broken page can't blank the app any more.** If a page hits a problem, only that page shows a short message
  with a Try again button. The sidebar and every other page keep working.
- **Plain message when a website doesn't answer.** Minecraft server versions, Modrinth search, video LoRA search,
  GitHub publishing and a few others showed a bare error when the internet was down. They now say to check the
  connection and try again.
- **Safer graphics card sums.** After each load Burrow measures what a chat model really uses. A reading taken while
  something else let go of graphics card memory (another program, or Burrow closing in your other Windows account)
  could make the next load too big. Burrow now trusts a measurement to trim at most a tenth of its own estimate.
- **No chat model swap-back while your other Windows account has Burrow open.** Bringing the chat model back after
  pictures now checks this too, like every other load already did.
- **"Fresh engines" restart keeps your settings.** The quiet restart of a slowed-down chat engine now keeps the chat
  memory size you picked and picture reading, and never starts during a swap to pictures.
- **Your reply really goes first.** Chat titles, filing chats into projects and story notes started by a reply now
  wait behind your next reply instead of competing with it.
- **Long jobs can't vanish halfway.** 3D kits, Minecraft server downloads, game maker batches, studio jobs, comics and
  lessons are now held safely until they finish.
- **A failed model mix no longer leaves a big half-written file** on your drive.

## [0.74.2] – 2026-12-05 · Tuned to your PC

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Tune-up for your PC.** The best chat engine settings differ per PC and per model, so Burrow now measures them.
  While you're away (Burrow open, nothing touched for 10 minutes, nothing running) the loaded chat model is timed
  with a short fixed reply, then started again with each setting worth trying: how far "faster replies" guesses
  ahead, and reading in bigger or normal bites. The fastest is kept for that model. Every start goes through the
  normal fit checks, and it stops the moment you touch Burrow. Results are at `http://localhost:7700/api/tuneup`,
  and a gain shows in the automatic actions log. It runs once per model and again after a chat engine update.
- **A side worker for digging (Code page).** The coding helper can hand a question like "where is this handled?" to
  a side worker that reads the files itself and gives back a short answer. The main job's memory no longer fills up
  with whole files it only needed one line from, so long jobs stay quick for longer.

### Performance fixes
- **Ready before Send.** When older messages are summarized after a reply, the start of the chat changes and the
  chat engine would read the whole chat again before your next reply. It now does that reading straight away, in
  the background, while you read or type. Sending cancels it at once. If it turns out not to help on a model, it
  switches itself off for that model.
- **Thinking levels.** On automatic, a simple "why" or "explain" now gets a short think and hard work (code, sums,
  long requests) a long one, on models that have levels (Qwen4). Burrow first checks with the engine that the level
  only changes the very end of the prompt, so nothing already read is read again. Other models think as before.
- **Several steps at once.** When the tool pass, a connector, a big goal or the coding helper needs a few things
  that don't depend on each other (read three files, look up two things), the model can ask for them in one go
  instead of one model turn each. The coding helper only does this for look-ups that change nothing.

## [0.74.1] – 2026-12-05 · Chats that are not read twice

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Reuse meter**: after every reply, Burrow notes how much of the chat the chat engine had to read again and how
  much it reused. The tally per model is at `http://localhost:7700/api/reuse`, so slow starts can be traced to
  their cause.

### Performance fixes
- **Qwen4 and Qwen 3.5-type models no longer read the whole chat again because of Burrow's notes.** These models can
  only reuse what they read if nothing earlier in the chat changed. Burrow's notes for a reply (memories, the story
  keeper, short web results) now stay with the message they were sent with, in the engine's copy only. Your saved
  chat looks the same. Very large notes (a whole file) are still sent once only.
- **Side jobs have their own lane.** The tool pass and other quick checks used to push your chat out of the chat
  engine, so it was read back in before the reply. With 16K of chat memory or more and room on the graphics card,
  they now run in a small second lane.
- **Long text is read in bigger bites** when the fit check shows room on the graphics card (about 0.8 GB), so pasted
  chapters, files and long chats are read faster.
- **Real token sizes.** Burrow guessed 3 letters per token; it now measures each chat model on your own chats. More
  of a chat is kept word for word before anything is summarized, and the memory meter is closer to the truth.
- **More chats kept warm, sized to your RAM.** The engine's memory of chats it read lately was a fixed 2 GB. It is
  now 1 GB on 16 GB PCs, 4 GB on 32 GB and 8 GB on 64 GB, and smaller whenever RAM is nearly full.

### Changes
- If the chat engine does not start with the second lane or the bigger bites, Burrow loads the model the plain way
  and does not try them again for that model.

## [0.74.0] – 2026-12-05 · Claude style, part 1: the look

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Claude style**: a new UI style that looks and feels like Claude's app, with Burrow's own logo. Turn it on in
  Settings → Look and feel → UI style. Today's look stays the default and nothing else changes when you switch.
- **Light, dark or match your computer** for Claude style.
- **A Claude-like font** (Inter) for buttons and menus, with Lexend kept as the "Easy to read" choice.
- **A greeting that changes** each time you open a new chat.
- **Sidebar peeks open**: in Claude style, rest the mouse on the closed sidebar and it slides out over the page.
- **Recent chats grouped by date** (Today, Yesterday, Previous 7 days and so on) in Claude style.
- **Buttons show their shortcut** in a small dark label when you hover them (Claude style).
- **Zoom with Ctrl + and Ctrl −** (Ctrl 0 resets). Burrow remembers your zoom.
- **Time on hover**: hover a message to see when it was sent.

### Changes
- Every "are you sure?" question now uses the same Burrow pop-up (Enter says yes, Esc cancels) instead of the
  browser's grey box.
- Claude style softens motion: pages and messages fade in gently. Less motion turns it off.

## [0.73.0] – 2026-12-05 · Apps, bots and websites

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Apps & bots page** (sidebar → More → Apps & bots). Describe what you want, the coding helper builds it on the Code
  page, and this page does the last step.
- **Windows apps**: a new Code starter for real Windows apps (a web page as the screen, Python behind it). Build .exe
  makes the program when Python is on the PC; otherwise build.bat does it in one double-click.
- **Firefox add-ons**: a new Code starter. Burrow checks the add-on and packs the .xpi, with steps to try it and to get
  it signed. Burrow never uploads it.
- **Discord bot maker**: a new Code starter with slash commands. Burrow runs the bot in the locked sandbox (it can
  reach the internet but nothing else on your PC) until you press Stop. The bot's token stays on this PC and is never
  put in the project or in backups.
- **Publish a website**: any Code project with an index.html goes on the internet with GitHub Pages (free), only after
  you confirm. Or download it as a ZIP for Netlify Drop.

### Changes
- Long-running sandbox jobs (like a bot) can run past the usual 20-minute limit.

## [0.72.0] – 2026-12-05 · Game maker

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Game maker page** (sidebar → More → Game maker), with twelve tools:
- **Make a game**: describe it. Burrow plans it, draws the sprites, makes the sounds, then the coding helper builds it
  for the browser or Godot 4 and plays it to check it works.
- **Mods for other games**: new items (and food, and Terraria weapons) for Stardew Valley and Terraria from your
  pictures, and texture swaps for Skyrim. Each comes with install steps.
- **Level designer**: paint a level on a grid or describe it. Export for Tiled and Godot, as JSON and CSV, a page to walk
  the level in, and a Minecraft data pack that builds it.
- **Card and board games**: the chat model writes the cards and rules, Burrow draws each card's picture, and you get
  every card, A4 print sheets with backs, the rules and an optional board.
- **Game UI kit**: buttons, panels, bars, slots, tabs, checkboxes and a cursor in one of five styles, with 9-slice
  sizes and a live preview. The chat model can pick the colours.
- **Effects**: fire, smoke, sparkles, explosions, magic, hits, healing, lightning, rain, snow, portals and poison as
  sprite sheets, with a live preview. Made on the processor in a moment.
- **Roblox**: a place file for Roblox Studio (an obby course with checkpoints, or your own idea) with scripts the chat
  model writes. Burrow never publishes anything.
- **Music that loops**: game music that repeats without a gap, and optional calm and intense layers that line up,
  with small scripts to fade between them.
- **Voice lines**: lines for your characters (the chat model can write them) spoken by the read-aloud voices, as WAV
  and OGG files with a script.
- **Tilesets**: ground tiles in one style, plus the 16 in-between tiles for each pair of ground types.
- **Icon pack** and **sound pack**: a whole set of icons (four sizes and a sheet) or sound effects (trimmed and
  evened out) from one description.

## [0.71.0] – 2026-12-05 · Minecraft, deeper

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Minecraft page** (sidebar → More → Minecraft), with ten tools:
- **Resource pack**: pick a theme and the blocks and items to redraw. They are drawn in one style, one at a time,
  and download as a pack for the Minecraft version you pick.
- **Build it in Minecraft**: a picture as pixel art (standing or flat, any block set), or a 3D model as a coloured
  statue, as a data pack. One command builds it where you stand, and a list says how many of each block it uses.
- **Mob maker**: for Java, a named version of an existing mob with its own health, speed, damage, size and held
  item. For Bedrock, brand new mobs with their own shape, texture, walk animation and spawn egg.
- **Biomes and dimensions**: your own biomes (sky, fog, water, grass and leaf colours, trees, ores, mobs) and a new
  dimension to visit with one command. Describe them and the chat model fills in the settings.
- **Quest book**: quests as advancements (get, defeat, find a biome) with item and XP rewards, one after another or
  in any order, plus a book that lists them. The chat model can write a whole quest line.
- **Bedrock add-ons**: items, food, blocks (with light) and mobs from your pictures as one .mcaddon file.
- **Minecraft server in one click**: plain or Fabric, the right Java fetched once, a memory check so the PC never
  runs short, start and stop (saves first), console commands, who is playing, add mods, data packs and modpacks,
  and download the world. At first only this PC can join; letting friends on your network join asks you first.
  You accept the Minecraft EULA yourself first. It never starts with Windows.
- **Modpack maker**: search Modrinth, pick mods, and Burrow adds the mods they need and makes a .mrpack for Prism
  Launcher or the Modrinth App.
- **Mod page**: description, summary, tags, changelog, icon and gallery pictures for Modrinth or CurseForge, with
  steps. Burrow never uploads anything.
- **Translate your mod**: the language file in up to 20 languages (and Bedrock .lang files). Lines where a code like
  %s would break stay in English.

### Bug fixes
- Cleaning up after training a look now retries for a moment on Windows when a file is still in use.

## [0.70.0] – 2026-12-05 · 3D

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **3D page** (sidebar → More → 3D).
- **Props and level kits**: pick a theme (dungeon, forest, sci-fi, village, cozy room, or your own) and its parts.
  Each part is drawn, then made into a 3D model, one at a time, and the whole kit downloads as one ZIP.
- **Materials**: any picture, or one drawn from a description, as a seamless material with colour, normal, height,
  roughness, shadow and metal maps, plus a preview ball.
- **Rigged characters**: a 3D figure gets a skeleton placed from the pose in its picture, and wave, idle and walk
  animations, in one GLB for Blender, Unity, Godot and Unreal.
- **Scan real things**: photos of a real object from the front (and left, back and right for a better shape) into
  a 3D model. Several photos use a new model, **3D from photos** (about 5 GB, asked before downloading).
- **3D printing helper**: check an STL, OBJ or GLB for size, holes and overhangs, with filament, cost and time
  guesses. Repair closes small holes, faces the surface the right way, flattens the bottom and sets the height.
- **Skybox maker**: draw a 360 sky or use a wide picture, and get the panorama, the six cube sides and a cube cross.
- **3D to sprites**: any 3D model drawn from 1 to 16 sides as a sprite sheet, smooth or as pixel art.
- **2D puppet from a picture**: a character cut into body parts with joints, as layers, a rig file, a preview page
  that moves (idle, wave, walk) and GIFs.

### Changes
- **3D figures come out in colour**: the colours are taken from the picture (front and back). The 3D viewer shows
  them and plays animations.

## [0.69.0] – 2026-12-05 · Design kit

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Design page** (sidebar → More → Design).
- **Logo and vector maker**: the picture model draws four logo ideas in the style you pick (flat, mascot, emblem,
  letter, line or pixel). Any picture turns into a clean **SVG** that scales to any size, and a **logo pack** with
  app icon sizes and a browser tab icon.
- **Font maker**: print a sheet, write the letters with a black pen and add a photo, or draw the letters right in
  Burrow. You get a real font file (.ttf) to install on Windows and use in any app.
- **Animated intro maker**: a title (and your logo) that zooms, fades, slides, types itself or glitches in, with an
  optional whoosh, for wide, tall or square videos. It lands on the Video & audio page.
- **Stream kit**: starting soon, be right back, offline and ending screens, an overlay with a webcam box, a webcam
  frame, an alert box and channel panels, all in matching colours taken from your art, in one ZIP with OBS steps.
- **Sticker and emote pack**: pictures cut out, given a white sticker edge and sized for Twitch, Discord, WhatsApp
  and Telegram. It can also draw new expressions of one of your characters first (happy, laughing, sad and more),
  looking the same every time.

## [0.68.0] – 2026-12-05 · Video and audio

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Video & audio page** (sidebar → More → Video & audio). Almost everything runs on the processor, so the graphics
  card stays free. Your files are never changed: every result is a new file you can play and download.
- **Video studio**: put clips one after another, trim each one, speed up or slow down, mute, shape it for phones
  (9:16), square or wide, a title at the start, and music underneath that fades out at the end.
- **Remove a video's background**: see-through (WebM), green screen, blurred, or a plain colour behind the person.
- **Subtitles**: the speech written out with times as .srt and .vtt files, translated by your chat model if you like,
  or written onto the video.
- **Dub into another language**: the speech is translated and read aloud in the new language, sped up to fit where
  needed, with the original sound turned down underneath.
- **Clean audio**: less hiss, mains hum removed (50 or 60 Hz), and an even volume.
- **Voice changer**: deeper, higher, giant, chipmunk, robot, old radio, phone call, echo, big cave and ghostly.
- **Split any song**: vocals, drums, bass and the rest as separate files, plus a karaoke version.
- **Song to sheet music**: the notes of a tune as MusicXML (opens in MuseScore, free) and MIDI.
- **Smoother and sharper clips**: twice the frames for smoother motion and twice the size.
- **Motion from a video**: record yourself moving and your character copies it. A new video model, **Copy motion**,
  makes the clip with the usual one-at-a-time loading and fit checks.
- **GIFs and memes**: a GIF from any clip (with words if you like) and memes from any picture.
- **Clips with sound**: after each new clip, Burrow makes a matching sound and puts it under the clip (needs the
  sound effects model). There's a switch on the Video & audio page to turn it off.

## [0.67.0] – 2026-12-05 · Picture and photo studio

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Studio page** (sidebar → More → Studio). Your originals are never changed: every edit is a new copy.
- **Photo studio for your own photos**: Auto fix, light, contrast, warmth, colour, sharpen, clean up grain, black and
  white, darker edges, turn, mirror, crop to a shape, and remove, blur or recolour the background, with a live
  preview. **Restore an old photo** cleans grain and colour; **Sharper and larger** redraws it at twice the size.
- **Paint to fix**: paint over a part of any picture or photo and say what should be there.
- **Picture into layers**: the person or thing in front on its own layer and the background with the gap filled in,
  as PNGs and an .ora file that GIMP and Krita open with layers.
- **Library that sorts itself**: pictures get a few words about what's in them (on the processor), so albums make
  themselves and you can search by what's in a picture. Also by month, by character, and your own photos.
- **Photo memories**: "On this day" from earlier years, and a collage maker (square, wide or tall, with a title).
- **Batch edits**: the same change to many pictures at once (Auto fix, size, shape, file type, background, a name in
  the corner), as a ZIP or as copies in the gallery.
- **Sketch to picture and live draw**: draw rough shapes and colours, say what it is, and it draws the picture.
  With **Live** on, a quick version is redrawn each time you pause.
- **Mix your own model**: blend two picture models of the same kind into a new one, piece by piece, so it never
  needs much memory.
- **Print-ready designs**: posters (A4 to A2), photo prints, canvas, t-shirts, stickers and mug wraps at 300 dots
  per inch, with a trim edge where needed and a warning when a picture is too small to print sharp.

### Changes
- Picture tools such as **Paint to fix** and **More like this** now also work on your own photos (they use the
  picture model you used last).

## [0.66.0] – 2026-12-05 · Learning and reading

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Learn page** (sidebar → More → Learn).
- **Language tutor**: chat in the language you're learning, at your level. It answers naturally, then adds a short
  fix for your mistakes, explained in your own language.
- **Teach me**: any topic as a short course: a plan, then one bite-sized lesson at a time with a quick quiz.
- **Flashcards**: the chat title menu has **Make flashcards**, which turns what a chat taught into a deck. Review
  them on the Learn page; cards you know come back less often. You can type your own cards too.
- **Read with me**: open a PDF and it sits beside a chat. Answers use the pages that matter and say which page.
  Scanned PDFs can be read too, with a chat model that sees pictures.
- **Scan to text**: photos of letters, book pages and notes become text you can copy or edit.
- **Watch or listen for me**: a video or recording becomes a summary, key points, the parts with times, and the
  full transcript. It runs on the processor, so the graphics card stays free.
- **PC problem solver**: say what's wrong (and paste the error). Burrow reads your PC's basic facts, changes nothing,
  and walks you through the fix one step at a time.

## [0.65.0] – 2026-12-05 · Everyday helpers

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Helpers page** (sidebar → More → Helpers): everyday jobs in one place, done by your own chat model on your PC.
- **Calendar and to-dos**: a month calendar, lists (To-do, Shopping, or your own), and a pop-up reminder before each
  event while Burrow is open. Type times the easy way ("friday 3pm"). Save or add **.ics** calendar files, which
  Google Calendar and Outlook both read. Any chat can add to them too: "remind me to call mum on friday at 6".
- **Fridge to meals**: say what you've got (or add a photo, with a model that sees pictures) and get three meals with
  steps. **Add missing items to my shopping list** in one click.
- **Receipts and spending**: read a receipt photo, or type it in. Totals per month and per category, and a .csv for a
  spreadsheet. Chats can note spending too ("I spent 12 on lunch").
- **Forms and letters**: complaints, refunds, appeals and form answers, with [blanks] for what only you know and a
  "before you send it" checklist. Download as Word or PDF.
- **Trip planner**: a day-by-day plan with travel, rough costs, packing and what to book. Tick **Look it up online**
  for current info, and **Put it on my calendar** adds each day.
- **Shopping helper**: what matters, three good options in a table, which fits you, and what to avoid.
- **Job application kit**: paste the advert and your CV to get what they want, how you match, a tailored CV, a cover
  letter and interview practice. It never invents experience.
- **Email helper**: writes replies and new emails. It never sends anything: **Copy**, or **Open in my email program**
  to check and send it yourself.

## [0.64.0] – 2026-12-05 · Work with other tools

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Project from a folder**: Projects → **From a folder**. Point it at a folder of notes, documents or code; every
  chat in the project answers from those files, says which file, and keeps up when they change.
- **Continue in another AI**: chat title menu → **Continue in another AI** squeezes the whole chat into one message
  (short, medium or long) to paste into another AI or another Burrow.
- **Share your add-ons** (Settings → Skills): save the skills, prompts, tools and picture styles you made into one
  file, or add someone else's. You tick what comes in, and shared tools wait in your Inbox for your OK.
- **Try a project from GitHub** (Code page): paste a link, get a plain-words "what it is and how to try it", then
  **Try it in the sandbox** downloads and sets it up inside the locked sandbox.
- **ComfyUI workflows without nodes** (Images → **Workflows**): add a workflow file and it becomes a simple form
  (words, size, steps, strengths, starting picture). It runs with the usual graphics card checks, and tells you which
  model files to get first.
- **Send to Burrow from your phone**: open Burrow's address on your phone and add **#send** to the end. Text, links
  and photos land in the Inbox, with **Start a chat with it**.
- **Download safety check** (Settings → Privacy): every model download is checked for hidden programs before it's
  used, and a bad one is deleted with the reason. **Check the model files I have** checks what's already there.

### Changes
- Model downloads now pass the safety check after the file check.

## [0.63.0] – 2026-12-05 · Tidy

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Tidy now, with Undo all**: the **Tidy** button on the threads list shows what it would do, then does it in one
  go: unclear chat names get clear ones, finished threads fold into one line, old unstarted plans and stopped threads
  are put away, and notes that say the same thing twice are switched off. **Undo tidy** puts everything back.
  Nothing is ever deleted.
- **The coordinator tidies up**: once a few things pile up, it tidies by itself and tells you, with Undo (switch it
  off in the Tidy box).
- **Finished threads shrink to one line** and **plans waiting for Start fold away**, so the list shows what's going on.
- **Storage per project**: the project page says how much room its chats and pictures take.
- **Clear file names**: **Download everything as a ZIP** on the project page, with a folder per chat and names like
  "Chapter 1 - 03 - harbour at dawn.png".
- **Project decision list**: the **Decisions** tab lists every choice made in the project: your answers to threads,
  plans you started, ways you kept, and what threads decided. Add your own too.
- **Undo a whole thread**: on a thread's checklist, **Undo this whole thread** puts its chat and the notes it saved
  aside (not deleted). Bring it back from **Undone** in the threads list.
- **Duplicate finder** (Settings → Storage): finds pictures you have more than once and model files you have twice.
  You see every group, the best copy is kept, and nothing goes until you tick and press Delete. Locked looks are
  never offered.
- **Tidy any folder** (Settings → Storage): sorts the loose files in a folder like Downloads into folders by kind.
  Files are only moved, and Undo moves them all back. System folders and Burrow's own folders are refused.

## [0.62.0] – 2026-12-05 · Threads that work together

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **One at a time on the graphics card**: threads take turns, so they never fight over memory. A strip at the top of
  the threads list says which thread has the card now and which come next, and each card says its place in line.
- **Split a big ask into threads**: ask the coordinator for something big and it splits it into a few threads. They
  can run in order, each one starting with what the one before made.
- **Handoffs between threads**: New thread → **Start after** another thread. It waits, then starts with that
  thread's result.
- **Shared project memory**: every thread reads the project's notes, and saves names, places and decisions it makes
  there, so all threads (and your chats) stay on the same page.
- **Project library**: the **Library** tab on the threads list shows every picture, piece of writing and shared note
  the threads made.
- **Set a thread aside**: for a day, 3 days, a week, or until you bring it back. It pauses and folds away, then comes
  back by itself.
- **The coordinator never waits for the graphics card**: while pictures or training use the card, the coordinator
  answers on the processor with the small helper model (Settings → Models → Helper) and can still start threads.
- **Threads ask each other, and ask the project**: a thread can ask another thread about what it made, or ask the
  whole project. You can too, in the **Ask the project** tab.
- **Try two ways**: New thread → **Try two ways**. Two threads do the same ask differently; press **Keep this one** on
  the better one and the other is set aside.

## [0.61.0] – 2026-12-05 · Projects with a coordinator and threads

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Coordinator and threads**: on a project's page, press **Coordinator and threads**. You talk to the coordinator
  in the chat on the left. For work that takes a while it starts threads, which work on their own and show on the
  right as cards with their progress. Split a big ask and it starts a few.
- **Thread page with a live checklist**: open a thread to see its chat, with its checklist on the right ticking off
  as it goes. Its plan shows first so you can change, add or remove steps before pressing Start.
- **Waiting on you**: when a thread needs an answer, the question sits at the top of the threads list. Pick an
  option or type an answer right there and the thread carries on.
- **Result cards**: finished threads show their result on the right, and the coordinator's chat says what each one
  made.
- **New thread from anything**: press **New thread** in the threads list, or highlight words in any chat in a
  project and press **Thread**.
- **Pause, stop or change a thread**: Pause keeps its place, Carry on picks it up, Stop ends it, and **Change it**
  sends a new instruction (a finished thread picks up again for it).

## [0.60.0] – 2026-12-05 · A smarter message box

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **@ mentions**: type **@** in the message box to pick a character, a project or an earlier chat. When you send,
  the AI reads what you named (the character's description, the project's notes, or the chat's summary and last
  messages). A step under the reply says what it read.
- **Smart paste**: pasted code gets a code box, and cells copied from a spreadsheet become a table. **Undo** next
  to the note puts back exactly what you pasted.
- **Highlight to act**: highlight words in a reply for **Ask**, **Explain**, **Rewrite**, **Draw**, **Save** (to
  the project's notes, or to what Burrow remembers about you) and **Read** aloud.
- **Chat outline**: chat menu → **Outline** lists every question you asked and the headings in replies. Click one
  to jump there.
- **Explain any setting**: the small **?** on each Settings card explains it in plain words, with what it's set to
  now. The loaded chat model writes it; without one, the card's own help is shown (nothing is loaded for it).
- **Make your own theme**: Settings → Look and feel → **Make your own theme**. Pick a background, text and accent
  colour, see it right away, and a contrast check says if text is hard to read, with **Fix it**.
- **Every picture checked against what you asked**: on anime and tag-style models, each finished picture is read
  on the processor and ticked off against your prompt (how many people, clothes, things held, the place). If
  something clear is missing it draws again, up to twice, and keeps the best. Switch in Settings → Pictures.

## [0.59.0] – 2026-12-04 · The chat does everything

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Make and train a look from one chat**: ask the AI to train how a character looks, and a card under its reply
  takes you through it: pick one of 4 portraits (it becomes their locked look), untick bad practice pictures,
  choose Quick, Normal or Thorough, then check a test picture. The same choices as the Training page, without
  leaving the chat. Every step goes through the usual memory checks.
- **Edit the plan before it starts**: when the AI starts a big goal from a chat, it writes the plan first and shows
  it as a card. Change, add or remove steps, then press Start. Nothing runs before that, so steps you don't need
  cost nothing.
- **Rewind to here**: a button on each message carries the chat on from that point. Everything after it is put
  aside, and Undo brings it back.
- **Mini job window**: a small window in the corner shows every picture, clip, song, training and goal that is
  running, from any page, with progress, time left and Cancel. Click one to go to it; it hides when nothing runs.

## [0.58.0] – 2026-12-04 · See your speed, and read aloud that starts at once

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **"Why was that slow?"**: under a reply, the steps show how long each one took, with the slowest marked. When
  something can help, a Fix it button is there (for example, summarize a very long chat). Finished pictures on the
  Images page show the same: waiting in line, making room, loading, drawing and touch-ups.
- **Real speed on every model**: the model menu shows how many words a second each chat model writes and how long
  it takes to load, timed on your PC. The Images page shows about how many seconds a picture takes per model.
- **Slowdown alarm**: after an update, if replies or pictures got clearly slower than on the version before, the
  Inbox says so and offers to go back to the older version, copy a report, or keep it.
- **Read aloud starts at once**: with read aloud on, the first sentence is spoken while the rest of the reply is
  still being written.
- **Read aloud switch in every chat**: the **+** menu in the message box has a **Read replies aloud** switch.
- **Read aloud anywhere**: select any text in Burrow and press **Alt+R** to hear it (press again to stop).

### Bug fixes
- The model menu showed a model's tested speed in tokens but called it words.

## [0.57.0] – 2026-12-04 · Faster swaps, loading and app

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Instant return to long chats**: when the chat model is put away for pictures, what it had already read of a long
  chat is saved. The first reply after it comes back starts in about a second instead of reading the whole chat
  again. Uses at most 6 GB of drive space and clears old saves by itself.
- **Swap while you type**: typing in a chat while the chat model is resting brings it back straight away, and words
  about a picture get the picture model ready in spare RAM.
- **Windows speed check** (Settings → Graphics card and memory → Loading and swaps): power plan, GPU scheduling,
  graphics driver, page file and the NVIDIA memory fallback setting, each explained. The power plan can be switched
  to High performance with one click while Burrow is open; your own plan comes back when Burrow closes.
- **Fastest drive for models**: measures your drives and, in the desktop app, moves your models to the fastest one
  with one click. Every copy is checked, and the old copy stays until you delete it.
- **Fresh engines**: if the chat engine gets slower after hours of use, it is restarted quietly when nothing is running.

### Changes
- **You always go first**: background writing (summaries, the story keeper, titles, drafts) waits while a reply you
  asked for is being written.
- **Job line that saves swaps**: queued pictures for the model that is already loaded go first, so the graphics card
  swaps models less. Pictures you asked for come before ones Burrow makes by itself, and nothing waits for ever.

### Performance fixes
- Pages you opened lately (Images, Models, Characters, Chats, Artifacts, Setups, Sounds) stay ready, so going back
  is instant.
- Very long chats only draw the messages on screen.
- Search shows results sooner as you type.

## [0.56.0] – 2026-12-04 · Faster pictures and clips

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Speed test for pictures** (Settings → Pictures → Speed): Burrow tries each speed-up on your PC with the picture
  model you used last and only keeps the ones that are really faster and still draw the same-looking picture.
- **Step caching**: pictures and slower clips skip work that barely changes between steps.
- **Faster maths for the picture engine**: an optional add-on (about 300 MB, one click) that makes drawing faster on
  most graphics cards. After it installs, the speed test runs by itself. If the engine ever fails to start with it,
  Burrow turns it off and starts normally.
- **Built for your card**: each picture model can be built once for your graphics card, so the pictures after the
  first one draw faster.

### Changes
- Every speed-up can be switched off on its own, and **Back to normal speed** forgets every test result.
- **Make new pictures twice the size straight away** (off by default): done right after the face touch-up while the
  picture model is still loaded, so there is no model swap in between.

### Performance fixes
- Re-rolls keep the work of reading your prompt, so only the drawing is done again.

### Bug fixes
- When four pictures at once ran out of graphics memory, the retry drew just one smaller picture. It now draws all
  of them at the same size, a few at a time.

## [0.55.1] – 2026-12-04 · Safer updates with two Windows accounts

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **An update while Burrow was open in another Windows account broke Burrow** (every window showed only "Not
  Found"): Windows wouldn't let the update replace the program, and it stopped halfway after removing the old
  screens. The installer now checks first and stops before changing anything if Burrow is still open anywhere.
- A copy of Burrow that is missing its screens now opens the working copy by itself, or says how to fix it, instead
  of "Not Found".

## [0.55.0] – 2026-12-04 · Uncensored Qwen4

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Uncensored Qwen4 in Recommended setups**: the 24 GB uncensored All-rounder and Story setups now use an uncensored
  Qwen4 35B-A3B (about 19 GB on the graphics card, the rest stays on the drive). Picked from the many new versions
  for its published test results, from a trusted file maker.
- **Get button for other chat models**: "Other strong picks for this" now lists other chat models too (a second
  uncensored Qwen4, and the previous pick), each with a fit badge and a one-click Get button.

### Changes
- Story setups on 24 GB cards start with a longer memory (32K) since Qwen4 needs very little room for it.

### Bug fixes
- The size check before downloading some Qwen4 files guessed the part that stays on the drive too big, so they looked
  smaller on the card than they are.

## [0.54.1] – 2026-12-04 · Safer with two Windows accounts

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Bug fixes
- **Burrow open in two Windows accounts at once could overload the graphics card** (screens going black). Burrow now
  spots a copy open in another account: it doesn't load a chat model by itself, and loading a model or making a
  picture says to close the other one first.
- When two Windows accounts use the same chats folder, Burrow opens in only one of them at a time (two copies writing
  the same chats at once could damage them).
- Running Burrow-Setup.exe by hand on a PC that already had Burrow skipped the "Install for all users / for me only"
  question and kept "for me only". It now always asks. Updates from the app keep the way Burrow is installed.

## [0.54.0] – 2026-12-04 · One Burrow for every Windows account

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **One Burrow for everyone on the PC**: install Burrow once for every Windows account. The app, its updates, the
  engines and the models are downloaded once and shared. Chats, projects, characters, settings and pictures stay
  private to each account.
- **Share Burrow with every Windows account** button in Settings → Storage switches an existing install over by itself
  (Windows asks to allow changes once).
- On its first start in each account, the shared Burrow moves that account's engines and models into the shared folder,
  removes duplicates it already has, and uninstalls the old "for me only" copy. Chats and settings are never touched.
- Models downloaded in one account show up in the other with all their details (family, trained words, update check).
- Settings → Storage shows when Burrow is also open in another account (you share one graphics card).

### Changes
- The installer asks "for all users" or "for me only". Updates keep the way Burrow was installed.
- Updates wait while Burrow is open in another account, and night-time updates skip a shared install (Windows needs
  your Yes).

## [0.53.0] – 2026-12-04 · Deeper trained looks and Civitai Red

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Civitai Red**: searches and downloads also use Civitai Red, Civitai's second site where many models moved in
  April 2026 (following your Civitai content setting), and fall back to civitai.com when Red doesn't answer. Your API
  key is only ever sent to these two sites.
- **LoRA finder that knows your model**: the LoRA search starts with add-ons made for your picture model's family
  ("Fits JANKU v7"), and each LoRA starts at the strength its maker used.
- **Strength tester**: a Test button on each LoRA draws the same picture at four strengths side by side. Tap the best
  one; for a trained look it's saved for that character too.
- **More picks in Recommended setups**: other strong models for the same job, each saying whether your trained looks
  work on it. Adds a Pony model and a fast realistic Z-Image model.
- **Pony styles**: Pony models get their own styles (anime and realistic) with the score and source tags they
  expect, picked automatically.
- **Train from your own pictures**: add your own pictures of a character on the Training page. Burrow tags them for you.
- **Train on a family's base model**: pick the base model to train on, so one look works across every model of that
  family.
- **Pick the best save**: long training runs keep saves along the way, and Burrow draws the same picture with each
  one so you can keep the save that looks most like them.
- **One character, two styles**: train a second look on another family (for example anime and Pony) and Burrow uses
  whichever fits the model it draws with.
- **V-prediction models**: Burrow spots these newer anime models and draws and trains with them the right way.

### Changes
- Model pages open on Civitai Red when the model lives there.
- Add-ons suggested for known characters only come from your picture model's family.
- More Pony models are recognised by name.

### Performance fixes
- None in this version.

### Bug fixes
- Picture models that come without their own VAE file now get the right one for their family.
- V-prediction models no longer draw grey, washed-out pictures.

## [0.52.1] – 2026-12-04 · Faster chat model loading

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- The green **Ready** badge next to the chat model now shows how long the last load took (for example "Ready · 9.4s").

### Performance fixes
- **Qwen4 loads much faster and leaves your PC its RAM.** Windows kept counting Qwen4's whole model file as "in use"
  while it loaded and afterwards, which left under half a GB of 32 GB free and made the load crawl (about 47 seconds
  after making a picture). Burrow now hands those pages back to Windows while the model loads and whenever RAM runs
  low. They stay in Windows' file cache, so the next load is faster too.
- Every chat model loads a little faster: Burrow skips the chat engine's own trial fit, because Burrow's fit check
  already decided the size.
- Reading the chat model ahead after pictures skips Qwen4's large word table, which never needs to be in RAM.

### Bug fixes
- When RAM gets low, Burrow first takes back the chat engine's unused model pages before letting go of a picture
  model it was keeping warm.

## [0.52.0] – 2026-12-04 · Build, test and watch it happen in the chat

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Action cards under code**: a reply with code in it now ends with big cards you click, like the choice cards:
  **Build and check**, **Build, then test in Minecraft** (for mods, desktop app) and **Talk it through in Code**.
- **Builds stay in the chat**: pressing Build and check no longer takes you to the Code page. A card under the reply
  shows a ticked checklist of what the coding helper is doing (its plan, the files it writes, each build), asks for
  your OK when it needs one, and says where the finished file is. **Open in Code** is there if you want to look.
- **Build, then test in Minecraft**: after the build passes, Minecraft opens with the mod. If the game crashes,
  Burrow reads the crash and fixes it, then you press **Test again**.
- **Typing it works too**: "build and check", "compile it" or "build and test it" as a message now does the build
  instead of the AI writing the code again.
- **How long it took**: under each reply, "Took 42 s · 38 tokens a second".
- **Steps you can read later**: the steps Burrow took for a reply (web search, the official mod starter, the code
  check…) stay under it. Click "3 steps" to see them.
- **Textures from the chat**: asking for a Minecraft texture ("make a texture for a grass block") now goes to the
  Game art texture maker. It paints 4 real pictures and turns each into a 16×16 texture; they show under the reply
  with a Download button for each, and Open in Game art to edit the pixels or put one into a mod.

### Changes
- The coding rules now ask the AI to check its own code once more before it finishes, and not to leave textures for
  you to draw (Build and check makes simple ones).
- File changes in a project made by Build and check need no OK (it's a new project just for this).

### Performance fixes
- None in this version.

### Bug fixes
- The self-check now finds a class that doesn't exist (like using `ModBlocks` when the block is in another class)
  and stray or missing `}` in Java files, and fixes them before you see the code.
- The Build and check button was easy to miss: it only showed while pointing at the reply. It is now a card.
- A web page with a JavaScript mistake that brackets don't show (like a line missing its quotes) stayed blank with no
  message. The check before you see the page now finds it, and the preview's error bar with Fix it always shows it.
- A model that writes its thinking into the answer itself: the thinking now goes into "Thought process". A long
  Thought process scrolls inside its own box instead of filling the chat.

## [0.51.2] – 2026-12-04 · Menus that match your version, and a tidier message box

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- Files and pictures can be added on the home screen too, before the chat starts.

### Changes
- **+ adds files, the cog holds the settings**: like Claude, the **+** in the message box now only adds files and
  pictures for the AI to look at. The modes (Think, Web, Pictures), reply style, Research, Browser and the prompt
  library moved behind the new **cog** next to it.

### Performance fixes
- None in this version.

### Bug fixes
- **Missing pages under More** (Music & sounds, Game art, Browser) in the desktop app: the window kept showing the
  page from an older version after updates. Burrow now always loads the page of the version you have, removes old
  page files when it updates, empties the window's saved copies of pages after each update, and reloads by itself if
  it ever finds an older page.

## [0.51.1] – 2026-12-04 · More chat memory for Qwen4, and updates that reopen once

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Changes
- After a chat model loads, Burrow measures how much graphics card memory it really uses and uses that real number
  from then on, instead of its careful guess. Models that used to be shrunk "to be safe" now get their full chat memory.
- "Experts" models like Qwen4 can start with up to 64K of chat memory, and 128K is now in the memory menu.
- Burrow's measurement of how much chat memory fits now counts the 8-bit memory it uses when space is tight.

### Bug fixes
- **Update now** no longer ends with "Burrow is already open". The updater now waits for every Burrow program to close
  (and ends any that hang), the installer no longer starts Burrow by itself, and Burrow is opened exactly once. If an
  old copy is still closing when Burrow opens, it now waits quietly for a few seconds instead of asking.

## [0.51.0] – 2026-12-04 · Trained looks on the right models

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Model families**: Burrow now knows which family each picture model and LoRA comes from (Illustrious / NoobAI,
  Pony, regular SDXL, Flux and the rest). A LoRA works best on its own family and only weakly on another.
- **Fit notes on the Images page**: each LoRA says whether it was made on this model, fits well, only works weakly
  or can't be used. A picked character whose trained look doesn't fit the model gets a one-click "Use <model>" button.
- **Recommended setups show the pairing**: each picture model says whether your trained looks work on it.

### Changes
- Pictures of a character with a trained look always go to a model their look fits, even when the chat is set to
  another model. Without that character in the picture, the chat's own model is used as before.
- A trained look is no longer added to a model from another family, where it only muddied the picture.
- New trained looks remember the exact model they were made on.

### Performance fixes
- None in this version.

### Bug fixes
- A LoRA from another model type (for example a Flux LoRA on an SDXL model) is left out with a note, instead of
  going into the picture and doing nothing or failing.


## [0.50.0] – 2026-12-04 · Better at what it already does

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Test everything**: Settings → Updates → Test everything runs each big part of Burrow once on your graphics card
  (chat, pictures, read aloud, talk to type, meaning search, web search, the browser) and gives a short report to
  copy for Claude.
- **Pin favourites in the sidebar**: press the pin next to any page under More to keep it at the top.
- **Browser in any chat**: a Browser switch in the **+** menu. The AI clicks through web pages for the answer and
  skips anything risky by itself (paying, signing in, sending).
- **Browser that sees**: with a model that can read pictures, the browser looks at the page picture and can click by
  looking. Switch it on the Browser page.
- **Save what the browser found** into a project's notes, with its sources.
- **Matching texture sets**: Game art → Texture sets. Name a material (ruby, mythril) and get its ore, deepslate
  ore, raw piece or gem, ingot, nugget, block, tools and armour, all in one shared palette, with the right Minecraft
  file names. Put the whole set in a mod in one click.
- **Pixel editor**: Edit pixels on any texture (pencil, eraser, fill, colour picker, undo, back to the original).
- **Any picture to a texture**: From a picture… on the Textures tab turns your own picture into pixel art.
- **3D preview**: See it in 3D spins a block or shows a held item.
- **Animated textures**: Make it move (glow, shine, flow, sparkle) makes a real Minecraft animated texture with its
  .mcmeta file, and it goes into the mod with it.
- **Test in Minecraft**: on a mod project in Code, Test in Minecraft builds the mod and opens the game with it on
  your PC. If it crashes, Burrow reads the crash and the coding helper fixes it by itself. The right Java comes by
  itself (desktop app only).
- **Linked folder that stays up to date**: on a project, Link a folder that stays up to date. New and changed files
  are read again by themselves before each answer.
- **Sources that open at the spot**: under an answer that used your folder, click a file to open it with the part
  the answer used highlighted.
- **Better listening**: audiobooks have chapters you can jump to, pick up where you stopped (also on the phone),
  stay after Burrow restarts, and can give each character their own voice.
- **Share a whole story in one file**: Export → Share the whole story (.burrowstory) packs the chats, characters,
  lore and pictures. Projects → Open a story file adds it on another PC.
- **Cool-down mode**: when the graphics card runs hot, Burrow waits for it to cool a little before the next
  picture, clip or edit (Settings → Automatic help).
- **Pick up a stopped coding job**: when a coding job stops partway, Pick up where it left off carries on from the
  next step of its checklist.

### Changes
- The Recordings list on the Sounds page keeps finished recordings, with a Delete button.

### Performance fixes
- Testing in Minecraft gives the graphics card memory back first, so the game and Burrow never fight over it.

### Bug fixes
- None in this version.


## [0.49.0] – 2026-12-04 · Feels like Claude

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Next-step buttons**: two or three suggested next messages under a reply, written by the small helper model.
- **Artifacts change in place**: for a small change to a big page, the AI writes only the change and Burrow updates
  the page, so it's much faster.
- **Chats file themselves**: a new chat that clearly belongs to one of your projects is moved into it (with Undo).
- **Written ahead**: in a story, the next part is written while you read, so Keep writing shows it at once.
- **Windows pop-ups**: when a long job finishes and you're in another window (only while Burrow is open).
- **Any language**: replies in your language, and the app's own words translated by the helper model.

### Changes
- Settings has a "Feels like Claude" card with a switch for each of these and the language.

### Performance fixes
- A story draft written ahead stops at once when you do anything else, so it never makes you wait.

### Bug fixes
- None in this version.

## [0.48.0] – 2026-12-04 · Qwen4 support

Burrow updates its chat engine by itself the first time it opens after this update (about a minute, needs the
internet). This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Qwen4 35B-A3B** is now the recommended model for **All-rounder** and **Coding & tech help** on 24 GB cards. It
  is about as smart as much bigger models, writes several times faster than a 27B model (only a few of its parts work
  on each word), reads pictures, and is strong at coding. Uncensored story setups keep their current model until an
  uncensored Qwen4 exists.
- Recommended chat models that can read pictures now download their picture reader with them.
- **Borrowing RAM for "experts" models**: when a mixture-of-experts model (like Qwen4) doesn't quite fit, Burrow keeps
  some of its experts in normal RAM by itself instead of cutting the chat memory, and says so.

### Changes
- New chat engine (llama.cpp build b12973). Desktop installs swap it in by themselves while nothing is running; if the
  download fails, the old engine keeps working and Burrow tries again next time.
- Qwen4's large word table stays on your drive and is read a little at a time, so it never takes room on the
  graphics card. The fit checks, model list and download sizes count only what really goes on the card.
- Qwen4 uses its makers' recommended settings (including a light "don't repeat yourself" setting when thinking is off).
- The recommended small helper model is now **Qwen3.5 2B** (was Qwen3 1.7B): a bit smarter, same speed on the
  processor. A helper you already picked stays as it is.

### Bug fixes
- **Load partly on CPU** is only offered when your PC has enough free RAM for the borrowed part, and loading that
  way stops with a clear message instead of risking a frozen PC when RAM is short.
- A model that's newer than the chat engine now says how to get the newer engine, instead of a cryptic error.

## [0.47.0] – 2026-12-04 · Stories and pictures on autopilot

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Character cards by themselves**: someone new the AI made up in a story gets a "make a card?" offer in the Inbox,
  with their look already filled in, so they look the same in every picture.
- **Lore book fills itself**: in a project, new places, groups, things and rules are added to the project's notes as
  they come up (each with Undo).
- **Look training offer**: a character with enough kept pictures and no trained look gets an offer to train it.
- **Keep writing while I'm away**: a story can carry on by itself while Burrow is open and you're away (chat menu).
- **Chapter titles and covers**: "Next chapter" names the new chapter from the recap and draws a cover.
- **Best drawing first**: of several drawings, ones with broken hands or faces go last; a single drawing with broken
  hands is drawn once more and the better one kept.
- **Learns your picture taste**: from the pictures you favourite and delete, it offers to add what you like to new
  pictures and keep out what you don't.
- **Learns your writing taste**: from the Write page, it offers a "My writing" style.
- **Add-on finder and tester**: finds a look add-on on Civitai for known characters (only when going online is
  allowed), and "Test strengths" on a character's card keeps the strength that matches their look best.

### Changes
- Settings has a "Stories and pictures on autopilot" card with a switch for each of these.

### Performance fixes
- None in this version.

### Bug fixes
- None in this version.

## [0.46.0] – 2026-12-04 · The AI does the work

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **The AI uses Burrow's own buttons**: ask in plain words ("make a character for my story", "remember I'm
  vegetarian", "start a project for my novel", "put this on the Write page", "make a song about rain") and the AI does
  it. Every change it makes shows in "What Burrow did by itself" with Undo. Not in story chats.
- **How much should it ask you?**: always, only for big steps (the default), or never. Steps that need an OK wait in
  the new Inbox.
- **Inbox**: one place for questions and OKs from work the AI does on its own, with a count in the sidebar.
- **Big goals**: give the AI one goal ("a 10-chapter story with pictures", "five characters for my world"). It plans
  the steps, works through them in its own chat, ticks them off, and draws all the pictures at the end in one go.
  Stuck on a question, it asks in the Inbox and carries on with the rest.
- **While-I'm-away goals**: a goal can wait until Burrow is open and untouched for 10 minutes, and pauses when you're
  back. Nothing runs while Burrow is closed.
- **Memory fills itself**: every few messages in ordinary chats, lasting facts about you are saved to your memory
  (never from stories or incognito chats). Switch it off in Settings.
- **Skills it writes itself**: correct the AI the same way twice and it offers to save that as a skill.
- **Tools it writes itself**: "make me a dice roller" gives you a small reusable tool (Settings, The AI does the work).
- **Projects that remember their goal**: a project can have a goal; Burrow keeps its progress and next step up to date,
  and a "Do it" button hands the next step to a big goal.
- **Quick answers while pictures are drawn**: a short question while pictures are being made is answered by the small
  helper model on the processor, so the pictures aren't stopped.

### Changes
- The Settings memory section has a new "The AI does the work" card.

### Performance fixes
- None in this version.

### Bug fixes
- None in this version.
## [0.45.1] – 2026-12-04 · Web pages that finish, and chats that know what you want

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **3D pages work in the preview**: Burrow now has Three.js (the most used 3D library) built in. Pages the AI makes
  with it show in the preview even though previews have no internet.
- **Error bar with Fix it**: when a page in the preview has a JavaScript error, a bar under it says what went wrong.
  Press **Fix it** and the AI writes the page again with the error fixed.
- **Kind of chats for projects**: a new project asks what its chats are: **Burrow decides** (the default),
  **Story** or **Assistant**. You can change it later on the project's page under **Kind of chats**.

### Changes
- New projects no longer start every chat as a story. With **Burrow decides**, a chat starts as the normal assistant
  and only becomes a story when your first message asks for a story or role-play. Projects made before this update
  stay as they were.
- Asking for a web page, a website, a 3D scene or anything in Three.js now counts as a coding request: calm settings,
  the coding model and a check of the code before you see it, even in a story chat.
- Story buttons (Keep going, Plot twist…) no longer show under a reply that is a page or code.
- Coding answers may be longer before Burrow has to continue them.

### Bug fixes
- **Continue finishes the same page**: when a long page hit the reply limit, Continue (and Burrow's own automatic
  continue) started fresh text instead of finishing the page, so the page stayed cut off. It now carries on from the
  exact spot inside the same page, and lines the AI repeats are taken out.
- Automatic continue now also works in story chats when the reply stopped in the middle of a page or code.
- The self-check now also reads web pages and JavaScript: it finds stray or missing brackets (one stray bracket can
  turn a whole page black) and pages that are cut off, and fixes them before you see the page.

## [0.45.0] – 2026-12-04 · Browser use, game art, ask your folder, listen to anything, share packs and more

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- **Browser use** (More → Browser): give the AI a job on the web and it clicks through the pages for you, step by
  step, while you watch with a picture of each page. It uses a fresh, locked browser every time: none of your logins
  or passwords, only public websites, no downloads, and it never types passwords or card numbers. Before it buys,
  pays, signs in, sends, posts or deletes anything, it asks you first. It answers with the pages it used.
- **Game art** (More → Game art), a new page with three tools:
  - **Minecraft textures**: say what an item or block is and Burrow draws 4 tries with your picture model, then
    turns each into real 16×16 (or 32×32) pixel art with a see-through background for items. Pick one and press
    **Put it in**: it goes into your Code project's own textures folder, named the way the mod expects.
  - **Sprite sheets**: one character in many poses (idle, walking, jumping, attacking...), all drawn in one go with
    the same settings. A saved character keeps their look in every frame. Burrow cuts the frames out, lines them up
    on the feet and packs them into one PNG, with a frame list (.json) for game engines and a moving preview.
  - **Fix a crash**: paste a Minecraft crash report or latest.log (or pick the file) to see what crashed, which mod
    is most likely to blame and well-known fixes, then let the AI explain it step by step.
- **Crash logs in any chat**: paste or attach a crash log and Burrow reads it first (missing mods, the wrong Java,
  out of memory, mods for another Minecraft version...), so the AI names the right cause and gives numbered steps.
- **Ask your folder**: a project can now hold a whole folder of your files (documents, PDFs, notes, code,
  spreadsheets). Pick it on the project page under **Your folder**, and the AI answers from those files in the
  project's chats, saying which file each answer came from. Only the matching parts are used, so big folders are fine.
- **Listen to anything**: More → Music & sounds → **Listen to anything** turns a PDF, Word file, e-book, web page or
  pasted text into an MP3 to listen to anywhere (with the expressive voice if you like).
- **Character share packs**: a character's **Share pack** button saves everything that makes them themselves in one
  .burrowchar file: personality, look, locked look, portrait, outfits, trained look and look LoRAs, and voice.
  Characters → **Import** adds them on another PC, looking and sounding the same.
- **Graphics card watcher**: **Watch the card** (in the memory panel at the bottom left) shows the card's heat,
  power, memory and how busy it is, live, with graphs of the last minutes. Burrow also warns you when it runs hot.

### Changes
- Characters → **Import** now takes share packs as well as character cards.
- **Long coding jobs**: the coding helper keeps its plan as a checklist you can see (with the step it's on and a
  progress bar), is reminded of the plan as it works, checks that every step is done before it says it's finished,
  and keeps going on big jobs for as long as the plan keeps moving forward. Turn it off under Code → Settings →
  Long jobs.

### Bug fixes
- The text boxes on the Music & sounds page now look like the rest of Burrow.

## [0.44.0] – 2026-12-04 · Models on autopilot

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Better model swaps**: when a better model comes out for a setup you installed from Recommended setups, Burrow
  downloads it while you're away (Burrow open and untouched for 10 minutes, nothing else running), tests it, and
  asks before switching. Your current model stays until you say the new one is fine.
- **Blind taste test**: a new chat model answers a few of your own past messages next to your current model. You
  pick the better reply each time without knowing which model wrote it, and Burrow tells you which one you preferred.
  You can also start one yourself.
- **Fit tuner**: every chat model is measured for your graphics card once (the longest chat memory that fits on its
  own, and with room left for pictures). A model's first load uses that size. How fast it really writes is learned
  from your own replies. See it in Settings → Graphics card and memory.
- **Unused model reminder**: models you haven't used in 30 days are listed with their size, with a Remove button.
  Favorites, the loaded model, the helper and models a character's look uses are never listed.
- **Learns your habits**: if a kind of chat is usually followed by pictures, the picture model is read into spare RAM
  right after a reply in that kind of chat, so the swap is quicker. Only RAM that is really spare is used.
- Offers and taste tests show up at the top of the Models page.

## [0.43.0] – 2026-12-04 · Burrow fixes itself

This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Additions
- **Crash recovery**: if the chat engine stops in the middle of a reply, Burrow starts it again with safer settings
  (half the chat memory) and carries on writing where it stopped. You see "Chat engine restarted" above the reply.
- **Out-of-memory retry**: a picture that runs out of graphics memory is made again by itself at a smaller size,
  after the picture engine is restarted. A picture engine that stopped is restarted and the picture tried again.
- **Repeat catcher**: a reply that starts going round in circles (the same sentence again and again) is stopped, the
  repeat is cut, and the rest is written again with anti-repeat on.
- **Health check on open**: when Burrow opens, and every half hour while it's open, it checks disk space, your model
  files, the engines and your chats file. A real problem gets one quiet note; the list with Fix buttons is in
  Settings → Updates and help.
- **Auto tidy**: when the disk runs low, Burrow clears its temporary files by itself (unfinished downloads, the
  picture engine's scratch files, caches, very long logs). It never touches your models, pictures, chats or
  characters.
- **Plain-words errors with a Fix it button**: red error boxes Burrow recognises now say what happened in one plain
  sentence and offer the fix (free the graphics card, restart an engine safely, clear temporary files, load your
  chat model, carry on downloads, open the right setting).
- **Settings doctor**: Settings → Updates and help lists settings that slow Burrow down or waste memory, each with a
  one-click fix.
- **What Burrow did by itself**: one list of everything Burrow did without asking, newest first, with Undo where it
  can be undone.
- **Safety copy before updates**: right before an update installs, your chats, characters and settings are copied
  to a safety file. The newest three are kept. This only happens at update time.
- **Self-test after updates**: the first time a new version opens, it tests itself. If it's broken, the Windows app
  goes back to the version you had by itself and doesn't offer the broken version again.

### Changes
- Downloads that lose their connection or arrive damaged now try again by themselves (up to 3 times, keeping what
  already arrived) before asking you to press Try again.
- Copy for Claude reports now include the health check, what Burrow did by itself and the settings doctor's notes.
  They still never include your chats, pictures, tokens or PIN.

### Bug fixes
- Night-time updates in the desktop app now install the desktop version (they asked the old Docker updater before).
## [0.42.0] – 2026-12-04 · Charts in chat, deeper research and past chats on its own

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- **Charts in chat**: ask for a chart (or attach a spreadsheet and ask about it) and the reply shows a real bar, line,
  pie or scatter chart, drawn from the actual numbers. Above each chart: **Copy data** and **Save picture**.
- **Save a research report**: under a Research report, **Word** and **PDF** save it as a real document with its sources.
- **The AI looks in your past chats by itself**: with meaning search on, Burrow quietly checks your past chats for
  every message and passes on only close matches, so the AI can say "like we planned in Garden plans…" without being
  asked. Never in incognito chats or stories, and inside a project only that project's chats. You can turn it off in
  Settings → Chat → Search by meaning.

### Changes
- Research looks for gaps twice when there's room, uses up to 20 search results and reads up to 10 pages.
- Research reports now start with a title.

### Performance fixes
- Research reads three pages at a time instead of one after another, so reports arrive sooner.

## [0.41.0] – 2026-12-04 · Code that works: coding mode, self-check and build and check

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- **Coding mode**: when you ask for code in any chat (a script, a Minecraft mod, an error to fix), Burrow notices.
  The story character steps aside for that answer, the settings get calm and exact, and the recommended Coding model
  is used if you have it.
- **Official starters for Minecraft mods**: for a Fabric or NeoForge mod, Burrow reads the official starter and the
  Fabric docs' example code fresh from GitHub (at most once a day). The AI gets today's versions, the right class
  names and real registration code to copy, instead of guessing from memory.
- **Self-check**: before a code answer is final, Burrow checks it for mistakes like misspelled names, files in the
  wrong folder, old commands and things that were never registered. The AI fixes what it finds, and the answer on
  screen updates. You see "Checked the code and fixed 3 things" (or "no mistakes found") above the answer.
- **Build and check**: a new button under any reply with code. Burrow puts the files into a real project (from the
  official starter for mods), runs the real build, reads the errors and fixes them until it compiles.

### Changes
- The coding helper now runs plain builds and tests without asking (they run offline in the locked sandbox). Anything
  else still waits for your OK. You can turn this off in Code → Helper settings.
- The coding helper can't say "done" any more while its last changes haven't passed a build.
- The coding helper gets a short list of the build's main errors, so it fixes the real cause first. A build that
  fails with new errors counts as progress, so it doesn't stop too early while it works through them.
- Code → Helper settings has three new switches: coding mode in chats, the self-check, and builds without asking.

## [0.40.0] – 2026-12-04 · Moving pictures in stories, and comics that draw their own missing panels

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- **Make it move**: under any finished picture in a chat, press **Make it move**. About 5 seconds of movement is made
  from it (with the video model you already have), and then it plays right there in the story, looping and silent,
  like a living illustration. "Show the still picture" switches back, and the clip is on the Video page too.
- **The AI draws the missing comic panels**: in Export → Comic pages, if parts of the story have no picture, press
  **Let the AI draw the missing panels**. The AI reads each of those parts and writes a panel for it first, then they
  are all drawn in one go (up to 12 at a time) and appear in the comic as they finish, with captions from the story.

### Changes
- Comic pages now also use pictures made with **Draw this** under a reply.

## [0.39.1] – 2026-12-04 · Smarter settings per model, lighter long chats, web search in every chat

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- Ask for a sound effect in any chat (for example "and a short glowing hum for when it's placed") and Burrow makes
  the real sound with its Sound effects engine, with a player and .mp3 / .ogg (Minecraft) downloads right in the
  reply. Before, the AI wrote a script for you to run.
- Long chats are summarized early, in the background, by your small helper model on the processor (when you have
  one picked in Settings → Chat → Model teamwork). The newest messages stay word for word, and the character, the
  project's notes and the story keeper's sheet are always kept. The chat engine then reads much less each message.

### Changes
- A real-world request in a story, character or project chat (code, a mod, "check online …") now gets a full, direct
  answer instead of a story scene.
- Code and mod requests in story chats use steadier settings, and the story buttons (Keep going, Plot twist…) stay
  hidden after them.
- The graphics card temperature now says **Core**: it's the chip's own temperature (the driver doesn't share the
  memory chips' temperature).
- Picture models downloaded from Civitai now start with the settings their maker used for the example pictures
  (steps, guidance and sampler), when most of the examples agree. You can still change them on the Images page.
- Fast few-step models (Lightning, Hyper, DMD2, Turbo, LCM and "4 step" / "8 step" models) now start with few-step
  settings. Before, they used the normal 28 steps and came out burnt or over-sharp.

### Performance fixes
- The early summaries above cost no graphics card time, and the bigger summary just before a reply is rarely needed.

### Bug fixes
- "Check online" in a project or character chat could get the answer "I can't check online". The AI is now told
  where its web results are, and that it can search.
- Code written in a story or character chat could come out with misspelled names. "Stop repeating phrases" was
  pushing the AI away from names it had to repeat; it's now off for code and technical answers.
- In stories, words like "they search the ruins" no longer start a web search. Only clear asks do ("check online",
  "search the web", a link).

## [0.39.0] – 2026-12-04 · Music, talking characters, 3D figures and Minecraft skins
- **Music & sounds** (sidebar → More): make songs with singing, instrumental music and sound effects on your own PC.
  - Type an idea and the AI writes the style and the lyrics, or write your own. Songs can be up to 4 minutes.
  - Sound effects come with a **.ogg for Minecraft** download, the sound format Minecraft mods use.
  - Each engine is a one-time download (about 10 GB each) with a progress bar. They run one thing at a time and the
    chat model steps aside while they work, so the PC never freezes.
- **Music for this story**: click a chat's name → Music for this story. The AI reads the story and writes a theme that
  fits it. The newest theme plays in the background of the visual novel export.
- **Talking characters**: press **Talk** under any picture in a chat (or in Images). The character says a line in their
  own voice and their lips move in time. Burrow fills in what they said in the story. It can also:
  - make two people in one picture talk to each other (the left one speaks, the right one answers),
  - make a character sing one of your songs from Music & sounds.
  Clips are up to 20 seconds and land on the Video page. It is a one-time download of about 27 GB (less if you already
  have the Video page's files).
- **Minecraft skins**: open a character (their look must be locked) and press **Minecraft skin / 3D figure**, or press
  **Skin / 3D** on any picture in Images. Burrow draws them full-body and turns that into a 64×64 skin in a second, with
  a walking 3D preview and steps for adding it in the Minecraft Launcher or a mod. No download needed.
- **3D figures**: the same window makes a 3D shape of the character (about a 7 GB one-time download). Spin it around
  in Burrow, download it as .glb (Windows 3D Viewer, Blender) or as .stl for a 3D printer, at the height you pick.

### Changes
- Pictures, video clips, the picture editor and the new music and talking engines take turns on the graphics card, so
  they never run at the same time.

## [0.38.0] – 2026-12-03 · Play your story as a visual novel

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- **Visual novel**: click a chat's name (or the download button on a project) → Export → **Visual novel (.html)**.
  Burrow makes one file that plays your story like a visual novel game in any browser, with no internet:
  - the story's pictures are the backgrounds, and they change where each picture was in the story,
  - characters stand on the stage, cut out of their portrait or their story pictures, with a coloured name plate,
  - every time you pressed Retry becomes a choice for the reader, at the place where the story went another way,
  - optional voices read every line, each character in their own voice (needs Read aloud),
  - Auto, Skip, a log of the story so far, going back a line, chapters for projects, and it remembers where you were.
- Cutting characters out uses a small tool (about 200 MB, downloaded the first time) that runs on the processor.
  Without it, characters stand in a picture frame.

## [0.37.1] – 2026-12-04 · Faster long stories, prompts without swapping

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- Video page: **Turn into a motion prompt** under "What should move?" writes a motion prompt the video model follows
  well, from a few plain words.

### Performance fixes
- Long chats and stories start replying much sooner. Notes that change from message to message (lore entries that
  come up, the story keeper, memories, web results, files) now go next to your newest message instead of into the
  AI's instructions, so the chat engine reuses what it already read instead of reading the whole chat again first.
- **Turn into a prompt** (Images) and the new motion prompt use your small helper model on the processor when the chat
  model is put away for pictures, so nothing has to swap. Without a helper, it works as before.
- Long chats stay smooth while a reply is being written: only the message being written redraws, not every message.
- The Images and Models pages, and the app's status bar, only redraw when something really changed.
- The database saves faster, and finding a project's chats or a reply's pictures uses an index.
- The desktop app's first-start setup no longer freezes while it checks or moves a big download.
- Continuing a clip and saving a finished clip no longer pause the app while the file is copied.

### Bug fixes
- Pictures, clips and replies saved within the same split second now always keep their order on Windows.
- The page's own small files (like the helper that lets Burrow open as its own app window) are found even when
  Burrow's folder is given as a relative path.

## [0.37.0] – 2026-12-03 · Story map and world map

### Additions
- **Story map**: click a chat's name → **Story map**. It has four tabs:
  - **Paths** shows every way the story went. Each Retry or changed message keeps the old way, and you can open any
    of them again, even one that split off inside another.
  - **Timeline** lists what happened, in order. Click a line to jump to that part of the story.
  - **People** draws who likes, loves, dislikes or hates whom.
  - **World map**: Burrow finds the story's places, plans where each one sits and draws a map of the world with your
    picture model. The places are pinned on top with readable names. Click a pin to see what happened there, or drag
    it to move it.
- Reading the story uses the small helper model when you have one, and only reads what's new since last time.

## [0.36.1] – 2026-12-03 · Check-up: safer swaps, steadier story pictures

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Performance fixes
- Audiobooks are saved to the MP3 part by part, so a long story or a whole project no longer holds hours of audio in
  RAM before saving.
- Without a helper model, the story keeper now catches up every 6 replies instead of every 2. Each catch-up made the
  chat model read the whole story again before its next reply.
- The voice with feeling gives its graphics card memory back before a chat model loads, so the chat model isn't
  squeezed into less room than it should have.

### Bug fixes
- Sending a chat message while a video clip, a picture change or an audiobook with feeling was being made could
  close the picture engine and lose that job. The chat model now waits for it to finish.
- Unload image model, Free memory, the storage speed test and the coding helper also wait for clips and picture
  changes, not only pictures.
- An audiobook with feeling could start the voice next to a picture model still on the graphics card. Burrow now
  moves the picture model to RAM first, or says there isn't room.
- A story now keeps using the picture model its earlier pictures used, so people keep looking the same. Before,
  common scene words could switch a story picture to the other model.
- A picture change and normal pictures no longer run in the picture engine at the same time.
- Keep going on a clip now refuses a different video model, whose frames wouldn't join smoothly.

## [0.36.0] – 2026-12-03 · Voices with feeling, audiobooks, longer clips and comic pages

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- Voices with feeling (Settings → Voice): an optional voice engine, Qwen3-TTS, that whispers, laughs, shouts or
  cries with the story. Nine built-in voices, and each character can have a style ("soft and sleepy", "angry") or a
  voice copied from a short clip (Characters → Edit → Voice → "Copy a voice from a clip…"). One-time download of about
  8 GB, free to use.
- It runs on the graphics card (about 6 GB) only when there's room beside the chat model, so reading aloud never
  swaps the chat model out. When there's no room, the normal voice reads as before. It turns itself off after two
  quiet minutes, and any picture job turns it off first.
- Audiobooks: Export → **Audiobook (.mp3)** on a chat or a project reads the whole story out loud into one MP3 file,
  with a progress bar. Tick "Read it with feeling" to use the new voices (the chat model steps aside while it reads).
- Longer video clips: Length now has **10 s** and **15 s**. Burrow makes 5-second parts, each starting from the last
  frame of the one before, and joins them into one clip. You can say what happens in each part.
- Comic pages: Export → **Comic pages (.pdf)** on a story chat or a project lays the story's pictures out as comic
  pages, with a title and narration boxes taken from the story (change or clear any of them). A4, Letter or a tall
  phone page, with a live preview. Works on the processor only.
- **Keep going** under a finished clip adds 5 more seconds that carry on from its last frame (up to about a minute).

### Changes
- New clips are saved as MP4, which plays on phones, Windows and in chat apps. Older WebM clips still play.

## [0.35.2] – 2026-12-03 · Web search by itself

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Changes
- The AI now decides for itself whether to search the web for almost every question or request, not only ones
  with words like "latest" or "price". Chit-chat and jobs on your own text (rewrite, translate, summarize) skip it.
- It searches more readily for code tied to a particular game, mod loader or library version, because those
  change often.

### Bug fixes
- Asking outright ("check online", "look it up", "google", a link) now always searches, even if the AI thought
  it didn't need to.
- The AI is always told whether it can search, so it no longer claims it has no browsing tool. When Web is off
  for a chat, it tells you how to turn it on.

## [0.35.1] – 2026-12-03 · Update now reopens Burrow

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Bug fixes
- After Update now, the desktop app could close but leave an invisible copy running, so the update didn't
  install, Burrow didn't reopen, and opening it said it was already open. Burrow now always finishes closing, and
  the updater ends a stuck copy before installing.
- If Burrow says it is already open, you can now click Yes to close the old copy and open Burrow fresh.
- Each desktop update now writes its steps to logs\desktop-update.log and logs\installer.log, so a failed update
  can be traced.

## [0.35.0] – 2026-12-03 · Change pictures with words

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- Change with words: click a picture in the gallery → **Change with words** and type what should change ("make her
  jacket red", "add rain", "she's smiling now"). You can also pick characters whose face should be kept from their
  portrait.
- Characters in a new scene (top of the Images page): pick characters, describe where they are, and the picture editor
  draws them there, copying their faces from their portraits. It works for characters with no trained look.
- Both use the picture editor, Qwen-Image-2.1 (one-time download of about 18 GB, free for personal use). It goes
  through the same graphics card checks and model swapping as every other picture.
- Automatic look check: after a picture of one person with a saved look is drawn, Burrow checks their hair and eye
  colours on the processor. The best match comes first, and if none match it draws once more by itself. Switch it
  off in Settings → Pictures in chat.
- Picture suite: a new choice in Recommended setups installs an anime model and a real-looking model together.
  Chat pictures then use the right one by themselves: anime, manga and comic pictures go to the anime model, photos
  and real-looking scenes to the other. A chat's own picture model pick and characters with a locked look always
  win. Switch it off in Settings → Pictures in chat.
- Settings → Pictures in chat also has a switch for the story keeper.

## [0.34.2] – 2026-12-03 · Your model pick stays

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Bug fixes
- A model you pick yourself from the menu next to Send is no longer swapped for your Smart or Writer model when
  "Switch by itself" is on. Switching by itself now only replaces models Burrow picked, and when it does switch,
  the step note says how to keep a different one.

## [0.34.1] – 2026-12-03 · Desktop app updates itself

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- Update now works in the desktop app: Burrow downloads the new version, closes, installs it and opens again by
  itself (about a minute). Your chats, pictures and models are kept.

### Changes
- The desktop app's update window uses its own wording, and only offers a version once its installer is ready.

### Bug fixes
- The desktop app's chat model loads again (broken since 0.33.7: the RAM-saving switch has a new name in the
  bundled engine). Burrow now asks the engine which name it uses, and leaves the switch out if it knows neither.

## [0.34.0] – 2026-12-03 · Story keeper and e-books

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- Story keeper: story chats keep a sheet of what each person is wearing, how they are and how they feel about the
  others, plus a list of what has happened. It updates by itself every couple of replies (on the small helper model
  when you have one, otherwise on the chat model only while nothing else is waiting), and the AI reads it before
  every reply. Click the chat's name → **Story keeper** to see it, fix it by hand, update it now or switch it off.
- E-book export: click the chat's name → Export → **E-book (.epub)** (or the download button on a project for the
  whole project, one chapter per chat). The book keeps its pictures, uses the first one as the cover and opens on
  phones, Kindle and other e-readers.

## [0.33.8] – 2026-12-03 · Check-up: fixes and tidying

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Bug fixes
- The small helper model that should come with a recommended chat setup (added in 0.33.6) was never downloaded,
  because of a mistake in the code that failed silently. It now downloads and switches on as intended.
- When LoRA training stopped because the trainer was missing a part, Burrow showed a confusing error instead of the
  plain "update Burrow and try again" message. Fixed.
- Jobs Burrow starts in the background (better chat titles, voice and search-by-meaning downloads, the coding
  sandbox setup, shutting down) could in rare cases be dropped halfway. They now always run to the end.

### Changes
- README and roadmap brought up to date: all eight stages are done, and web search, the secure phone address and
  download checks are no longer listed as missing.

## [0.33.7] – 2026-12-03 · More free RAM in the desktop app

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Changes
- While a picture, page or diagram is being made, its panel shows a calm "Drawing it…" card instead of the code
  scrolling past. The Code tab still shows it being written.

### Bug fixes
- The Artifacts page no longer shows "No artifacts yet" when listing them fails: one unusual reply can't hide
  the rest any more, and a real problem shows as a message with Copy for Claude.

### Performance fixes
- The desktop app frees your RAM once the chat model has loaded onto the graphics card (Windows kept a copy of the
  whole model counted as used, leaving only about 2 GB free), so the small helper model has room to run.

## [0.33.6] – 2026-12-03 · Ready to chat out of the box

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Additions
- The recommended chat setup now comes with its small helper model, downloaded alongside and switched on in Model
  teamwork by itself.
- Web search works in the desktop app without Docker.

### Changes
- Burrow loads your chat model by itself: at start-up even before you've ever picked one, right after your first
  chat model finishes downloading, and when you press Send with nothing loaded.
- Plain chats know today's date.

### Performance fixes
- Pages open straight away while a model downloads. Saving the download no longer holds up the rest of Burrow,
  which made the Models page slow to open in the desktop app.

## [0.33.5] – 2026-12-03 · Desktop app: safety check-up

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Changes
- The desktop app keeps the same address between starts, so your theme and other look choices stay put.
- After bringing your things from Docker, the Docker version stays switched off (its things are still there), so
  the two never load models onto the graphics card at the same time.

### Bug fixes
- The chat model and picture engine now always close together with the desktop app, even if it crashes or is ended
  in Task Manager, so the graphics card is freed every time.
- Closing the window no longer waits forever on a page that is still connected before stopping the engines.
- The desktop app could wrongly say "Burrow is already open" on PCs where Windows or Docker reserves certain
  connection numbers (ports). It now uses Windows' own one-copy check.
- If another program (for example a separate picture tool) already uses the engines' usual ports, Burrow picks free
  ones instead of talking to that other program.
- If the desktop app can't start, it now says so in a message and writes what went wrong to a log file, instead of
  silently not opening.
- Bringing your things from Docker no longer risks a half-copied chats folder if the disk fills up: your current
  things are kept and Burrow tells you.
- Engine downloads wait for antivirus programs to finish checking a file instead of failing.
- Reinstalling an engine from setup stops it first, so Windows doesn't block replacing its files.
- The download bar no longer jumps past 100% after the internet drops and the download resumes.
- Folder names with an apostrophe, # or letters like é no longer break the picture engine's model list.

## [0.33.4] – 2026-12-03 · Desktop app: picture engine setup fixed

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Bug fixes
- The desktop app's picture engine now unpacks: Burrow fetches 7-Zip's small unpacker from 7-Zip's own GitHub for
  the packing method the engine uses. The 1.8 GB download isn't repeated when you click Try again.
- The setup button no longer says "Downloading…" after a download stopped.

### Changes
- Every desktop build now downloads and unpacks both engines for real on a Windows test machine before it's
  published.

## [0.33.3] – 2026-12-03 · Desktop app: faster engine setup

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Changes
- First-start setup shows how far "Unpacking" has got (for example "2.1 of 6.0 GB"), so it never looks stuck.

### Performance fixes
- The picture engine unpacks several times faster in the desktop app, using Windows' own unpacker.

## [0.33.2] – 2026-12-03 · Desktop app: no more flashing windows

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Bug fixes
- The desktop app no longer flashes an empty window over and over (it appeared each time Burrow checked the
  graphics card).

## [0.33.1] – 2026-12-03 · Desktop app first-start fix

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept.

### Bug fixes
- The desktop app no longer freezes ("Not Responding") the first time it opens.
- The desktop app now shows its first-start setup (folders and engines) instead of the welcome tour while Burrow is
  still starting.

## [0.33.0] – 2026-12-03 · Desktop app preview

This update takes about 3 to 6 minutes for the Docker version. Everything you made is kept. New: a preview of the
Burrow desktop app, which you can install next to the Docker version and try (see the README).

### Additions
- Burrow desktop app preview: a normal Windows installer and its own window, no Docker needed for chat and pictures.
- First-start setup in the desktop app: pick your folders, then Burrow downloads its chat and picture engines for
  you (downloads resume if they stop and are checked before use).
- "Bring my stuff from Docker": copies your chats, characters, pictures and models from the Docker version into the
  desktop app in one click.
- Settings → Storage shows the desktop app's folders and engines, with a button to run the setup again.

### Changes
- The desktop app only runs while its window is open. Closing it stops the chat model and picture engine and frees
  the graphics card straight away. It never starts with Windows.

### Performance fixes
- None in this version.

### Bug fixes
- None in this version.

## [0.32.0] – 2026-12-03 · Getting ready for the desktop app

This update takes about 3 to 6 minutes. Everything you made is kept. Nothing looks different yet: this is step 1 of
the Burrow desktop app (no Docker needed).

### Additions
- Burrow can now run directly on Windows, outside Docker. Every automatic check now also runs on a Windows PC, so
  the desktop app starts from something that's already tested.
- The desktop app will let you pick where your models, chats, pictures and made files live.

### Changes
- Burrow reads your PC's RAM and drives the Windows way when it runs on Windows (all of your RAM, not Docker's half).

### Performance fixes
- None in this version.

### Bug fixes
- Model folders are saved the same way on every computer, so chats and models move between the Docker version and
  the desktop app without breaking.

## [0.31.0] – 2026-12-03 · Ready when you open it

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Your chat model loads by itself when Burrow starts**, so it's ready by the time you've typed. It's the model you
  used last (or your Smart model when "switch by itself" is on), and it goes through the same graphics card checks as
  loading by hand. Turn it off in Settings → Chat ("Ready when you open Burrow").
- **Send while it loads**: the message box works straight away. A message sent while the model is still loading
  waits for it and then goes, with a "Getting it ready" note under the box.

### Changes
- Opening Burrow shows the Burrow logo on your color scheme instead of a blank white page for the first moment.

### Performance fixes
- After the chat model loads at start, Burrow gives it one tiny warm-up message, so your first real reply starts
  sooner.
- Burrow remembers the image model you used last and reads it into spare RAM after start-up (only if there's room),
  so the first picture of the day starts quicker.

### Bug fixes
- None in this version.

## [0.30.0] – 2026-12-02 · Bring your chats, prompt library

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Bring your chats from ChatGPT or Claude** (Settings → Storage and backups): drop the export .zip those apps email
  you, and every chat comes in as a normal Burrow chat with its title and dates. You can search them, and the AI can
  look back at them. Importing the same file again skips chats you already have.
- **Prompt library** (the **+** menu → Prompt library): save messages you use often and drop them into the message
  box. Words in {curly brackets} are blanks that get selected so you can type over them. Five starter prompts are
  included.

### Changes
- The attach hint mentions Excel files.

### Performance fixes
- None in this version.

### Bug fixes
- The **+** menu on the home screen could open under the top bar on smaller windows, hiding its first items. Menus
  that open upward now fit the space and scroll.

## [0.29.0] – 2026-12-02 · Smart apps and Burrow in its own window

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Smart apps**: apps the AI builds in the side panel can now ask the AI questions and remember things between
  visits (for example a flashcard app that keeps your score and makes new cards). They still run locked away with no
  internet.
- **Burrow in its own window** (Settings → Look and feel): install Burrow as an app from Edge or Chrome. It gets its
  own window, taskbar icon and Start menu entry.
- **Reply ready notes**: leave a chat while the AI is still writing and a note tells you when the reply is ready, with
  an Open button. You can also allow Windows notifications for when you're in another program.

### Changes
- **Long answers never cut off**: when an answer reaches the reply length, it keeps going by itself (up to three more
  times, while there's room). Stories and role-play keep the length you set. Turn it off in Settings → Chat → Long
  chats.

### Performance fixes
- None in this version.

### Bug fixes
- None in this version.

## [0.28.0] – 2026-12-02 · Past chats, code for answers and real files

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **The AI remembers past chats when you ask**: say "remember what we talked about…" or "what did we decide last
  time?" and it looks through your earlier chats and says which one it found it in. It never looks at incognito chats,
  and inside a project it only looks at that project's chats. You can turn it off in Settings → Chat → Search by
  meaning.
- **Search by meaning** (same card): a tiny model (about 35 MB) that runs on the processor, never the graphics card.
  It finds things by what they mean, not only by matching words. Without it, Burrow matches words instead.
- **Real files**: ask for a Word document, Excel spreadsheet, PowerPoint slides or a PDF and the reply shows a file
  card with **Preview** and **Download**. Excel sheets keep their formulas.
- **Runs code to work out answers**: for sums, percentages, dates and attached spreadsheets, the AI can run a short
  program in the locked sandbox and answer from the real result. This needs the sandbox set up on the Code page.
- **Attach Excel and PowerPoint files** to a chat.

### Changes
- Projects with more knowledge than fits in the AI's memory now send the parts that match each message, instead of
  leaving things out.
- When you have more memories than fit, the ones that matter for your message go in first.

### Performance fixes
- None in this version.

### Bug fixes
- None in this version.

## [0.27.0] – 2026-12-02 · Model teamwork

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **A helper model** (Settings → Chat → Model teamwork): pick a small model (under 4 GB) and it runs on the processor
  and normal memory, never on the graphics card. It writes chat titles, picks web search words and plans research, so
  the big model doesn't have to stop for those small jobs. It only starts when enough memory is free, and it shuts
  down after 20 quiet minutes. With no helper picked, the big model does these jobs as before.
- **Smart, Fast and Writer roles**: name a model for each. They show as quick buttons at the top of the model menu.
  With **Switch by itself** on, story chats load the Writer and other chats load Smart, through the usual fit checks.
- **Better chat titles**: a few seconds after the first reply, the chat gets a short, proper title.

### Changes
- The "meaning search" model planned for this version moves to v0.28.0, where past-chat search will use it.

### Performance fixes
- Web search wording and research plans no longer pause the big model when a helper is picked.

### Bug fixes
- None in this version.

## [0.26.0] – 2026-12-02 · Quick open from anywhere

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Ctrl + Alt + Space opens Burrow from anywhere in Windows** (Settings → Look and feel → Quick open from
  anywhere). Download the small helper and double-click it once. After that, the shortcut brings Burrow to the front,
  or opens it in its own window (no tabs or address bar) on a new chat. It starts with Windows and uses no graphics
  card memory. Run the same file again to remove it.

### Changes
- The keyboard shortcut list (Ctrl + /) includes the new shortcut.

### Performance fixes
- None in this version.

### Bug fixes
- None in this version.

## [0.25.0] – 2026-12-02 · Connectors

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Connectors** (Settings → Skills and connectors): add an **MCP server** by its address (the same kind of tool
  server Claude uses). Burrow lists its tools, and in normal chats the AI calls a tool when your message needs it.
  Each call shows as a step, and the reply says which connector the facts came from.
- Each connector can be switched off, checked again, or removed. A key or token can be added for servers that need one.

### Changes
- The Settings section "Skills" is now **Skills and connectors**.
- Tools whose names sound like they change or delete things (create, delete, send, update…) are left out unless you
  allow them for that connector.
- Connectors on the internet must use https:// and are blocked when "Going online" is Off. Keys are never put in backups.

### Performance fixes
- Connectors are only asked when some are switched on, and never in stories, role-play or incognito chats.

### Bug fixes
- None in this version.

## [0.24.0] – 2026-12-02 · Skills

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Skills** (Settings → Skills): short instruction packs the AI uses by itself when a message needs them. The reply
  shows a step like "Using skill: Minecraft mod helper". Four come with Burrow: Minecraft mod helper, Story outline,
  Character sheet and Explain simply. Make your own, switch any off, or call one on purpose by typing **/** and its
  name (for example /story-outline).
- **SKILL.md files**: download a skill to share it, or add a SKILL.md file (the same layout Claude uses).

### Changes
- In stories and role-play, skills are only used when you call them by name, so a scene never turns into a worksheet.

### Performance fixes
- Picking skills is a quick word check, so it adds no waiting before replies.

### Bug fixes
- None in this version.

## [0.23.0] – 2026-12-02 · Research mode

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Research mode**: click **+** in the message box and pick **Research**. For each message, the AI plans several
  searches from different angles, looks for gaps and searches again, reads up to 8 pages, then writes a report with a
  short summary, sections and numbered sources. It takes a few minutes. Every search and page shows as a step while it
  works. Click the **Research** chip to switch it off.

### Changes
- Research replies get more room to write (up to a quarter of the AI's memory).

### Performance fixes
- How many pages are read, and how much of each, depends on the AI's memory size, so research never overfills it.

### Bug fixes
- None in this version.

## [0.22.0] – 2026-12-02 · Incognito, styles and your profile

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Incognito chats**: click the little ghost at the top right of the home screen. The chat isn't in your chat list,
  search or the Artifacts page, uses no memories, and is deleted when you leave it (or when Burrow restarts).
- **Reply styles**: in the **+** menu, pick **Normal**, **Concise**, **Explanatory** or **Formal**, or make your own by
  describing it or pasting a piece of writing whose voice you like. Pick a default for new chats.
- **Your profile** (Settings → Chat): what you do and how you like answers, shared with every chat.
- **Search jumps to the message**: opening a search result scrolls to the message that matched and lights it up.

### Changes
- None in this version.

### Performance fixes
- None in this version.

### Bug fixes
- None in this version.

## [0.21.0] – 2026-12-02 · Small comforts

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Undo for deleting chats**: deleting a chat shows a small "Chat deleted · Undo" note at the bottom for a few seconds,
  instead of asking "Are you sure?" first.
- **Small "Copied" and "Saved" notes** when you copy a reply or an artifact, or change a setting.
- **Keyboard shortcuts list**: press **Ctrl + /** (or open your name menu → Keyboard shortcuts).
- **Ctrl + Shift + S** opens or closes the sidebar.
- **"This chat is getting long" note** above the message box when older parts are being summed up, with a one-click
  New chat (or Next chapter in a project). You can hide it.

### Changes
- **Settings** look calmer: a big quiet title and simple sections with thin lines instead of boxes.
- **Phones**: page titles no longer sit under the sidebar button; Projects, Artifacts and Settings fit narrow screens.

### Performance fixes
- None in this version.

### Bug fixes
- If you close the tab while the Undo note is showing, the chat is still deleted as promised.

## [0.20.0] – 2026-12-02 · Artifacts and Projects, the calm way

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Artifacts page** (in the sidebar): every web page, picture, diagram, document and code file the AI has made, across
  all your chats, as a grid with small previews. Search it, filter by kind, and click one to open it next to its chat.
- **Full screen** for an open artifact (press Esc to come back).
- **Search and sort on Projects**, and **starred projects** that stay at the top.
- **Knowledge fill bar** on a project page: shows how much of the AI's memory the project's shared notes use.

### Changes
- The artifact panel has one tidy header: name, Preview/Code switch, version arrows, and small icon buttons for Copy,
  Download, Open in a new tab, Full screen and Close.
- Projects are calm cards with a star. A project page has its chats on the left and its knowledge first on the right.
- "Notes" on a project page is now called **Knowledge**, and the separate "Memory use" box became the fill bar.

### Performance fixes
- Artifact previews on the Artifacts page load only when you scroll to them.

### Bug fixes
- None in this version.

## [0.19.0] – 2026-12-02 · Replies that read like Claude's

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Code blocks** show the language and a **Copy** button, with gentle colors for the code.
- **Web sources as chips**: when the AI cites a search result like [3], it becomes a small numbered chip. Hover it to
  see the page's title, or click it to open the page.
- **Ask about this**: select any words in a reply and a button appears that quotes them into the message box.
- **Retry with another model**: the small arrow next to "Write a new reply" lists your other models. Burrow swaps to
  the one you pick and writes the reply again.
- **Jump to the newest message**: a round arrow button appears when you scroll up.
- While a reply is being written, the Burrow logo gently "breathes" instead of a blinking block.

### Changes
- **AI replies use the book-style font by default**, like Claude (Settings → Look and feel to switch back to
  Lexend). Buttons and menus stay in Lexend.
- Calmer text layout: more space between lines and paragraphs, clearer headings, softer lists and quotes.
- Tables have rounded edges and lines only between rows, and wide tables scroll on their own.
- The buttons under the newest reply (Copy, Edit, Retry and so on) are always visible. On older replies they show
  when you hover. Copy shows a tick when it's done.
- "Thought process" is a small pill you can click to open.
- Your own messages sit in a soft rounded bubble.

## [0.18.0] – 2026-12-02 · Automatic modes and a simpler message box

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Automatic modes, like Claude**: you don't have to switch things on anymore. For each message the AI decides by
  itself whether to **think first** (harder questions, plans, code, maths) or answer fast, and whether to **search the
  web** (news, prices, newest versions). Every search still shows up in the reply. Stories and role-play only search
  when you ask.
- **One "+" button** in the message box holds everything: add files or pictures, the modes (each can be Auto, Always
  or Off for that chat), Group scene, Director's note and Write my line. Only modes you changed show as small chips;
  click a chip to go back to Auto.
- **The model button sits next to Send**, like Claude. It lists your models with a plain description ("Best for
  stories", "Smartest, for hard questions", "answers anything"), and has the memory size and Unload.
- **Idea buttons** on the home screen (Write, Story, Picture, Learn, Code) with ready-made starters.
- The home screen greets you by name (from About you), in a book-style font.
- **Long pastes become a file chip** ("Pasted text, 1,000 words") instead of filling the box. The AI still reads all
  of it.
- **Drop files anywhere** on a chat, not only on the box.
- Settings → Privacy: "Let the AI search the web by itself when a question needs it" (on; it is also off whenever
  "Going online" is set to Nothing).

### Changes
- On the home screen, pick a character from the **Blank chat** button in the box (it also starts group scenes),
  instead of the row of chips.
- The model picker at the top right is gone (it's the button next to Send now), also on project pages.
- Chats you never changed now use automatic Think (before: always on, except for the Storyteller).

## [0.17.0] – 2026-12-02 · A calmer sidebar

This update takes about 3 to 6 minutes. Everything you made is kept. First of several updates that make Burrow look
and feel more like the Claude app.

### Additions
- **Chats page** (sidebar → Chats): every chat with a search box, when you last wrote, and a way to tick several
  and delete them together.
- Each chat in the sidebar has a **"..." menu**: Star, Rename and Delete. Starred chats sit at the top.
- **Your name and menu** at the bottom of the sidebar: Settings, Help and guides, Lock, Updates and Shut down.
- **Ctrl+Shift+O** starts a new chat.

### Changes
- The sidebar is much quieter: Chats, Projects, Characters, Write and Images are always shown, and the rest (Video,
  Code, Models, Recommended setups, LoRA training) fold under **More**.
- The big memory box is now one small line above your name (what is loaded and how full memory is). Click it for the
  full graphics card and RAM view and **Free memory now**.
- **The chat's name at the top is now a menu**: Star, Rename, Chat settings, Remember, Next chapter and Story notes
  (in projects), Export or open in Write, and Delete. The row of little buttons is gone.
- Deleting a chat now asks first.
- Menus and boxes open with a soft animation (off when "Less motion" is on in your system).

## [0.16.0] – 2026-12-01 · Secure phone connection

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Secure phone connection**: with phone access on, Burrow also has a secure (https) address for your phone. Set it
  up once per phone from Settings → Privacy → Use from your phone: download Burrow's certificate on the phone,
  install it, and open the https address. Voice typing and "Add to Home Screen" then work fully, and nobody else on
  the Wi-Fi can read what goes between your phone and your PC.
- The certificate is made on your PC, only works for home-network addresses (so it can't be misused for real
  websites), and is never put in backups.

### Changes
- A new Help guide, "Secure phone connection".

## [0.15.0] – 2026-12-01 · Compare models, connect other apps

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Compare two models** (Models → Compare two models): send one message to two chat models and see both replies
  side by side. Burrow loads them one at a time, so each still gets the whole graphics card, and puts your chat model
  back afterwards. **Blind test** hides which is which until you vote, and a scoreboard keeps count.
- **Let other apps use Burrow** (Settings → Privacy, off by default): programs on this PC that speak the common
  "OpenAI-compatible" language, such as SillyTavern, can use the chat model Burrow has loaded, with a private key.
  Burrow stays in charge of the graphics card, websites can't use it, and the key is never put in backups.

### Changes
- A new Help guide, "Compare two models".

## [0.14.0] – 2026-12-01 · The Write page

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Write page** (new in the sidebar): write your own story in a big, calm editor, with the AI as your editor.
  Select a passage, or just click in a paragraph, and press **Rewrite**, **Expand**, **Shorten**, **Fix mistakes** or
  **More dialogue**, or type what to change in your own words. The AI's version shows up beside your text, and
  nothing changes until you press **Use it**. **Keep writing** adds the next few paragraphs.
- Pick a project for a story and the AI knows that world's characters and notes.
- **Open in Write**: in any chat, the download button at the top turns the chat's story into a manuscript you can edit.
- Open a .txt or .md file as a new story, and download your story as Markdown or text.

### Changes
- A new Help guide, "The Write page".

## [0.13.0] – 2026-12-01 · About you

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **About you**: tell the AI your name, or your character's name and looks (Settings → Chat → About you). In
  stories it then knows which character is yours and won't write your lines for you. Make several personas and pick
  one per chat.
- **Memory across chats**: press **Remember** at the top of a chat and Burrow suggests things about you from that
  chat. You tick what to keep, and the AI knows them in every chat. Nothing is saved by itself, everything stays on
  your PC, and you can change or forget anything in Settings. Each chat can turn it off.
- **Write my line**: a button under the message box in story chats. The AI writes your next message in your voice,
  and you can change it before sending. Type a hint first to steer it.
- **One-click replies**: buttons like "Keep going", "Describe it" and "Skip ahead" above the message box in story
  chats. Change them, or where they show, in Settings → Chat.
- A new guide, "About you", in Help.

### Bug fixes
- A file attached next to a picture no longer stretches to the picture's height.

## [0.12.0] – 2026-12-01 · Show the AI pictures and files

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Attach pictures and files to a message**: press **Attach** under the message box, or paste or drop them onto it.
  PDF, Word, EPUB, text, Markdown, CSV and code files work, up to 25 MB each.
- **Show the AI a picture**: models that can see (their Hugging Face page has a "picture reader", an mmproj file)
  look at the pictures you attach. Burrow switches picture reading on by itself the first time a picture is sent.
- **Picture reading for your models**: when you download a model that has a picture reader, Burrow offers to get it
  too. For models you already have, press **Add picture reading** in Models → My chat models.
- **Ask about long files**: the AI reads a whole file when it fits in its memory. For long files, Burrow picks the
  parts that best match your question, right on your PC.
- A new guide, "Pictures and files in chat", in Help.

### Changes
- Backups now include the pictures and files you sent in chats.

## [0.11.1] – 2026-12-01 · Easier to read coding steps

This update takes about 3 to 6 minutes. Everything you made is kept.

### Changes
- The coding helper's steps are much calmer to read. Finished steps (looking at files, web searches, pages read,
  saved changes, finished commands) fold into one quiet line like "Searched the web 1 time · Read 2 pages". Click it
  to see each step.
- Anything that needs your OK now shows in one clear box: a plain sentence saying what it wants to do, then big
  **Allow** and **Skip** buttons. The raw command or the file changes sit behind a "Show" link, and the extra
  choices are under **More options**.
- Fewer badges and more space between steps.

### Bug fixes
- With Web on, the Sources list at the end of an answer now keeps the same numbers as the [n] marks in the text.
## [0.11.0] – 2026-12-01 · Every model at its best

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Each model's recommended settings**: every model is made to work best with its own "creativity" settings. Burrow
  now uses them by itself, read from the model file or from what the model's makers recommend, instead of one set
  for every model. Settings → Chat → Creativity shows which settings the loaded model uses, or lets you pick your own.
- **Stop repeating phrases**: in story and character chats, the AI is gently stopped from reusing runs of words it
  already wrote. Choose where it's used in Settings → Chat, or per chat in the chat's Settings panel.
- **Faster replies**: the AI guesses a few words ahead and checks them in one go. The reply is exactly the same,
  only quicker. Models with built-in look-ahead layers get the biggest boost. On unless you turn it off.
- A new guide, "Each model at its best", in Help.

### Changes
- Story fine-tunes keep Burrow's standard story settings, and story chats are never set colder than 0.7.
- A chat's own Creativity is now a choice: "same as Settings" (the default) or a slider for just that chat.

## [0.10.2] – 2026-12-01 · Better web answers

This update takes about 3 to 6 minutes. Everything you made is kept.

### Bug fixes
- Web answers about "the newest" anything could be badly out of date. The AI now knows today's date, no longer adds
  an old year to its searches, reads up to three pages instead of two (skipping video pages it can't read), and is
  told to answer from what it found rather than from its older memory, or to say when the results don't settle it.
- The coding helper also knows today's date, so it checks current versions instead of trusting memory.

## [0.10.1] – 2026-12-01 · Web search, and talk before building

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Web in chats**: a **Web** button in the message box (off unless you turn it on for that chat). When it's on, the
  AI decides whether a search would help, searches, reads the best pages, and lists its sources. Every search
  shows as a step above the reply.
- **Burrow's own private search box**: searches go through a private SearXNG that runs next to Burrow (downloaded
  the first time you use the web, about 200 MB). No account, no cookies, nothing logged. Pages on your PC or home
  network are never opened.
- **Coding helper can use the web**: it can search and read pages (docs, newest versions, examples), so it can set
  up a project by itself without a template. It asks before each lookup unless you tick **Let it use the web**.
- **Talk first, then build**: the Code page starts with "What do you want to make?". Ask questions and agree on a
  plan; nothing is changed until you press **Start building**, and it carries on from that same conversation.
- **Build this in Code**: a new button under any reply in a chat. It opens the coding helper with that reply, ready
  to talk it through. Code projects made from a Project's chats are listed on that Project's page.

## [0.10.0] – 2026-12-01 · Stage 8: a coding helper on your own PC

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Code** page (new in the sidebar): a coding helper that runs on your own PC with a local model. Tell it what to
  build; it makes a short plan, reads and changes files, runs builds and fixes its own errors.
- **You approve everything**: each file change shows a before/after with Allow or Skip (you can add a note), and
  each command waits for Allow. A Stop button ends it at once.
- **A locked sandbox for commands**: they run in a separate box that only sees that project's files, with no access
  to your PC, your graphics card or the rest of Burrow, memory and time limits, and no internet unless you allow it
  for that one command. Set it up once on the Code page (about 1 GB).
- **Starters**: empty folder, web page, or a Minecraft mod (Fabric or NeoForge, newest version, copied from their
  official starters). Or upload a ZIP of a project you have.
- **Getting it out**: download the project as a ZIP, download the built mod file, and preview HTML design pages and
  textures in a side panel.
- **It can't loop forever**: it stops and asks after a few failed tries in a row, the same step three times, or a
  long run of steps.
- **Helper settings**: which model, how much memory for long tasks, sandbox memory, time per command, and standing
  instructions it reads every step.

### Changes
- Updates and Shut down now wait while the coding helper is working on a task.

## [0.9.0] – 2026-12-01 · Stage 7: easier Settings, reading options and smoother updates

This update takes about 3 to 6 minutes. Everything you made is kept.

### Additions
- **Settings in sections**: Look and feel, Chat, Pictures, Graphics card and memory, Storage and backups, Privacy and
  online, Updates and help. A **search box** finds any setting across all of them.
- **Automatic color scheme**: Ember Night when Windows is in dark mode, Paper Day when it's light.
- **Reading options**: text size for chats (Smaller, Normal, Large, Larger), a Wide chat option for big screens,
  and Less motion.
- **What's new**: after Burrow updates, it shows what changed the first time you open it.
- **See every change**: the full list of changes, right inside Burrow (Settings → Updates and help).
- **Install updates by themselves at night** (off unless you turn it on): between 3 and 6 in the morning, only when
  Burrow has been left alone and nothing is running, with the same safe roll-back as the Update button.

### Changes
- If an update starts from another tab or your phone, every open Burrow tab now shows its progress screen.

## [0.8.5] – 2026-12-01 · Another Animate model

This update takes about 2 to 4 minutes. Everything you made is kept.

### Additions
- **Wan 2.2 Remix** on the Video page: a community-tuned version of Animate for more kinds of motion, with the
  speed-up built in. It shares the text reader and VAE with Animate, so it adds about 27 GB.

## [0.8.4] – 2026-12-01 · Fewer talking faces in clips

This update takes about 2 to 4 minutes. Everything you made is kept.

### Changes
- Characters in clips no longer keep moving their mouths as if talking, unless your words ask for talking.

## [0.8.3] – 2026-12-01 · Livelier video motion

This update takes about 2 to 4 minutes. Your chats, pictures, characters, trained looks and clips are kept.

### Changes
- **Livelier motion** (on by default): clips no longer look like slow motion, and every action you write is more
  likely to happen. Each clip takes about a minute longer. You can turn it off in the Video page's advanced settings.
- Each clip now shows how long it took to make.
- The loading pop-up says "Video model" instead of "Image model" when a clip is being made.

## [0.8.2] – 2026-12-01 · Video memory fix

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Performance fixes
- On PCs with 32 GB of RAM or less, the picture and video engine now reads models from disk in a way that hands
  memory back, instead of keeping full extra copies in RAM. Video uses much less RAM while loading.

### Bug fixes
- Video clips no longer stop with "Free RAM got too low" while the video model loads. The safety check now waits
  for RAM to stay low for a few seconds before stopping a clip, so a short dip doesn't end it.

## [0.8.1] – 2026-11-30 · Privacy and security check-up

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **Settings → Going online**: choose what Burrow may check by itself (Burrow updates only, nothing at all, or also
  your models), plus a plain list of everything that can ever go online.
- **Download check**: every model download is compared with the fingerprint the website lists, so a damaged or
  changed file is caught and removed.
- **Backup folder warning** when the folder you pick is synced to a cloud service (OneDrive, Dropbox, Google Drive…).

### Changes
- Burrow only answers on this PC (or your home network with phone access on). Other websites open in your browser
  can no longer reach it, even with tricks.
- Pages inside Burrow (including artifacts) can't load anything from the internet or send data out.
- Model update checks now only happen when you press **Check for updates**, unless you turn them on.
- Hugging Face searches and update checks no longer send your token, so they aren't linked to your account.
- Backups no longer contain your Hugging Face token, Civitai key or PIN. After restoring on a new PC, type the keys in
  Settings again.
- New pictures no longer carry the prompt hidden inside the file, and it is removed from older pictures when you
  download them.
- **Copy for Claude** reports hide your Windows user name, keys and e-mail addresses more thoroughly.
- The picture engine runs fully offline, and no library Burrow uses may send usage statistics.

### Bug fixes
- Safer checks on model file names and download paths.
- Updated the picture library Burrow uses to fix known security problems.

## [0.8.0] – 2026-11-30 · Video

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept. The video model
itself is a separate one-time download (about 37 GB) that you start from the new **Video** page.

### Additions
- **Video** (Stage 5): a new page that turns a picture into a short moving clip (2, 3 or 5 seconds). The clip starts
  from your picture, so characters, trained looks and the picture's style carry over. Anime pictures stay anime.
- **Animate** button under every chat picture and in the Images viewer.
- **From a description**: Burrow draws the first picture with your picture model and characters, then animates it.
  With the optional text-to-video model it can also go straight from words.
- **Fast** clips (480p, about 1 to 3 minutes) and **Make HD** (720p, same picture, words and seed) for the ones you like.
- **Video models**: Wan 2.2 Animate (recommended), Wan 2.2 Text to video and the smaller Wan 2.2 Light, each with its
  download size and whether it fits your graphics card.
- **Video LoRAs** from Civitai, with strength sliders. Paired files are each put on the right half of the model.
- An **Advanced** drawer: anime look on or off, speed-up on or off, steps, seed and things to avoid.

### Changes
- Video files and video LoRAs stay off the Images page, since they can't draw pictures.
- While a clip is being made, chat and pictures wait for it (with a message saying so), like during LoRA training.

### Performance fixes
- Before a clip starts, Burrow puts the chat model away and lets go of a picture model kept in memory, then checks
  there is enough free RAM. If free RAM runs low while it works, it stops the clip to protect your PC.

## [0.7.31] – 2026-11-30 · Trained looks in any outfit

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Changes
- **LoRA training**: the optional outfit mix for practice pictures is now spread evenly, so a trained look stays
  the same person across more kinds of scenes. It's still off unless you tick it.
- Characters whose tags read as underage can't use the uncensored practice set.

### Bug fixes
- Some outfit choices in the practice set never came up in a normal 24-picture set. Now each one does.

## [0.7.30] – 2026-11-30 · Pick your favourite of 4

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- Every picture in a chat or story is now drawn 4 times. The 4 sit side by side (2 by 2 on a small screen) with a live
  preview while they're drawn, and you click the one you want in the story. You can switch it off in **Settings →
  Pictures in chat**.

### Changes
- **Redo** on a set of 4 is now called **Make 4 more**.
- When you ask for several pictures at once, the ones that best match the description's clothing come first.
- With **Quick test** on, chats draw one picture instead of 4.

## [0.7.29] – 2026-11-30 · Words land in the right bubble

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Bug fixes
- **Add words** now finds bubbles with a soft grey outline, bubbles that touch a panel's white edge, and bubbles cut off
  by the picture's edge. Before, it drew a new bubble next to them instead.
- Clicking something white that isn't a bubble, like a shirt, no longer wipes it. Burrow draws a new bubble there
  instead.
## [0.7.28] – 2026-11-30 · Story pictures follow the scene

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Changes
- When you ask for several pictures at once ("Make 4"), the ones with everybody in them come first.
- Names in the story's picture descriptions are swapped for words the image model understands.

### Bug fixes
- In pictures of two or three people, what the scene says about clothing now wins over each character's usual
  outfit. Before, the usual outfit could be drawn back on.

## [0.7.27] – 2026-11-30 · One thinking timer

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Changes
- In group chats, the message box now says who you're writing to: the whole group, or the person you picked under
  "Who answers".

### Bug fixes
- Only one "Thinking…" timer shows while the AI thinks (it was showing twice).
- When the thinking runs long and Burrow moves on to writing, the timer now stops instead of counting up.

## [0.7.26] – 2026-11-30 · Words in speech bubbles

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **Add words** to speech bubbles. Open a manga, comic or speech-bubble picture (on the Images page, or under the
  picture in a chat) and press **Add words**. Click a bubble, type what they say, and Burrow writes it in a clean
  comic font, sized and wrapped to fit. Pick Talking or Shouting, ALL CAPS, and smaller or bigger words. Click where
  there's no bubble and Burrow draws one. Your picture without words is always kept.
- New setting: **Empty speech bubbles on comic pages** (Settings → Pictures in chat, on by default). Pictures that ask
  for manga, comic panels or speech bubbles now get empty bubbles, ready for your words.

## [0.7.25] – 2026-11-30 · Right hair on the right person

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Changes
- With two or three people, Burrow checks each person's hair after the scene is drawn. If someone got the other
  person's hairstyle, that person is redrawn more strongly with their own look.
- Scribbled lettering and speech bubbles are avoided automatically, unless you ask for manga, comic or panels.

### Bug fixes
- Fewer blocked-out patches in some pictures.

## [0.7.24] – 2026-11-30 · Quick test pictures

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **Quick test switch** on the Images page. On means one drawing only: no redrawing of each person and no face
  touch-up. It's much faster for checking poses and the people count, but faces and trained looks are rougher.
  Chat pictures follow the same switch. Off by default.

## [0.7.23] – 2026-11-30 · Two people, drawn the way comic makers do it

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **Pictures of two or three people are drawn in two steps.** First Burrow draws 4 versions of the scene with
  nobody's trained look in it, and keeps the one with everybody in it. Then it redraws each person on their own with
  only their own look and trained look, and touches up each face. The other 3 versions are kept, hidden.
- **Burrow tells people apart by their colours.** It reads each person in the picture (hair, eyes, clothes) and
  matches them to the right character, so a face is never redrawn as the wrong person when they swap sides.
- A switch for it in Settings → Pictures in chat ("Draw two or three people in two steps", on by default).

### Changes
- The automatic "things to avoid" for group pictures is shorter (solo, fused bodies, merged bodies, extra limbs).
- The chat AI is told to describe what people do together with real picture words (hug, holding hands…).
- The left/right parts of the picture are no longer used for two or three people while the two-step switch is on.

## [0.7.22] – 2026-11-30 · A simpler Images page

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **"Let Burrow add its own words" switch** (Images page and Settings). Off means a picture uses only your words and
  your characters' looks: no quality words in front, no people count, no automatic things to avoid. The adults-only
  safety words always stay. Handy for seeing what the added words really do.

### Changes
- The Images page is simpler. "Where they stand", "Swap sides", "Fix each person" and the Extras section are gone.
  Your characters' trained looks are added by the character buttons, as before.
- Add-ons (LoRAs for extra styles or effects) and Start picture moved into Advanced.
- Chat pictures keep "Make 4 to choose from" and drop the swap and "in front" options.
- "Draw again when someone is missing", "Fix each person" and the chat pose guide are turned off and taken out of
  Settings.

### Bug fixes
- A picture with everyone in it was sometimes thrown away and drawn again, because the people counter missed
  people who overlap. The automatic redraw is off now.

## [0.7.21] – 2026-11-30 · Nobody left out

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **Draws again when someone is missing.** After a picture of two or three people, Burrow counts the people it
  really drew. If someone is missing or cut off, it draws again by itself (up to two more tries) and keeps the
  first picture with everybody in it. On by default (Settings → Pictures in chat).

### Changes
- A ready-made pose now also adds its own words to the description (Hugging adds "hug, arms around each other"), so
  the picture shows the action and not just two bodies standing close.
- The Hugging pose was redrawn with the arms wrapped around each other.

## [0.7.20] – 2026-11-30 · Everyone stays in the picture

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Changes
- With two or three people, Burrow now also avoids people being cut off by the edge of the picture (never a word
  you asked for).
- A trained look keeps its full strength in group pictures, and "fix each person" repaints a little more, so a
  trained character looks like themselves.
- A tip under Pose guide: copy the pose from any picture to keep everyone in frame.

## [0.7.19] – 2026-11-30 · Two-person pictures that work

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **Pose guide (optional).** On the Images page, pick a ready-made pose (side by side, hugging, one behind the other,
  sitting, walking hand in hand and more) or copy the pose of the people in any picture. Each body is drawn where its
  stick figure is, so two people can't melt into one. The first time, Burrow offers the download (about 2.4 GB).
- **One in front, one behind.** For two people, choose who stands in front. Chat pictures that say "from behind"
  use it by themselves.
- **Fix each person.** After a picture of two or three people is drawn, each person is repainted on their own with
  only their own look and trained look. On by default (Settings → Pictures in chat).
- **Make 4 to choose from.** Under a chat picture, More options → Make 4 to choose from; click the one you like to
  show it big. Swap sides and "who's in front" are there too.
- **Swap sides** on the Images page.

### Changes
- **Things to avoid are filled in automatically** based on who's in the picture, on top of anything you type
  (switch off in Settings → Pictures in chat). The words are saved with each picture.
- Improved pictures for certain character types.
- A character's trained look ticked under LoRAs is only used on that character, and left out when they aren't in
  the picture.

## [0.7.18] – 2026-11-30 · Pictures work again after deleting a character

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Bug fixes
- Making a picture no longer fails with "list index out of range" when a character that was deleted was still
  picked on the Images page. The deleted character is left out (and unpicked).
- When a picture fails for an unexpected reason, the problem report now says where in Burrow it happened.

## [0.7.17] – 2026-11-30 · Training no longer crawls on a full graphics card

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Bug fixes
- Training no longer slows to a crawl (hours instead of about an hour) when the graphics card fills up. Burrow
  notices and starts again with the memory saver by itself.

## [0.7.16] – 2026-11-30 · Your own characters stay yours

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Bug fixes
- Your own characters are no longer swapped for a famous character with the same name.

## [0.7.15] – 2026-11-30 · Steadier group pictures

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Changes
- **Two people switch the picture to Wide.** On the Images page, picking a two-person button under "Who's in it"
  (or a second character) changes a tall or square picture to the Wide size.
- **Portrait words stay out of group scenes.** Words in a look that describe the portrait and not the person
  (standing, a room, the lighting) are left out when that character is drawn with others, so they don't fight the
  scene.
- **Age words match the style.** In adults-only styles, age words that clash with the style are replaced with
  "young adult", so a character's age and face stop drifting between pictures.
- Pictures of four or more people (or with the split switched off) also get a people count the image model knows.
- The update notes for the last few versions were shortened to plain headlines.

## [0.7.14] – 2026-11-30 · Better pictures of certain character types

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Changes
- Updated how the image generator describes certain character types, so they match their saved look.
- Character names are left out of the picture prompt. Each person is drawn from their look.

### Bug fixes
- A look written with a weight in brackets is now read correctly.
- People counts written without a comma, or typed in the people box, are now understood.

## [0.7.13] – 2026-11-30 · No extra people in the picture

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Changes
- The people count now comes from who's really in the picture, so the image model stops adding extra people.
- In a picture of two or three people, each side holds exactly one person.
- People who are close together get more shared space in the picture.
- A picture of one character alone is marked as one person.

### Bug fixes
- A look that had the quality tags in it no longer repeats them in the prompt.

## [0.7.12] – 2026-11-29 · Characters from a picture

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **Make a character from a picture.** Characters → **New character** → drop a picture into **Start from a picture**.
  Burrow reads it and fills in **Appearance for pictures** with tags for their hair, eyes, body and outfit, and
  every picture of them in chats uses those tags. If it's a character anime models know (like Albedo), their exact
  tag and name are filled in too. Things that only belong to that one picture (pose, mood, background, nudity) are
  left out, shown as buttons so you can add one back with a click. The picture becomes their portrait (untick to
  skip), and **Write their personality too** lets the chat model write the rest from their look.
- **Read an existing character's look from a picture.** Characters → **Edit** → **Read the look from a picture**,
  or **Read their current portrait**. **Undo** puts the old tags back.
- **Imported character cards get a look.** Once the picture reader is downloaded, importing a card reads the card
  art and fills in their appearance tags.

### Changes
- The picture reader (a WD tagger, about 470 MB) downloads by itself the first time you use it, with a progress
  line. It runs on the processor, never the graphics card, so nothing has to be unloaded, and it only takes RAM
  for a few minutes after you use it. If RAM is low it says so instead of loading.

## [0.7.11] – 2026-11-29 · Two people, two separate looks

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **Each person gets their own side of the picture.** With two or three people in one picture, Burrow now draws
  each person in their own part, left to right in the order they're named. Each part gets only that person's look,
  and a trained look (LoRA) is only used on its own person. Before, everyone's tags went into one list and a trained
  look changed the whole picture, so one person's features showed up on the other. Works with SDXL models
  (Illustrious, Pony, NoobAI, JANKU) and SD 1.5, in chats and on the Images page when you pick two or three
  characters. You can turn it off in Settings → Pictures in chat.
- **Faces are touched up one person at a time.** In a picture of two or three people, every face that isn't a
  close-up is redrawn, each with only its own person's look and trained look.

### Changes
- **The AI writes one line per person.** When it draws two or three people it now writes the shared scene first,
  then a line for each person (for example `Maren: holding teacup, wary smile`) with only what that person does.
  Draw this works the same way.
- **Two or three people are drawn wide** (1216 × 832) unless the AI asks for another shape. Before, this only
  happened when both people were saved characters.

### Bug fixes
- Clothes asked for one person ("Albedo in a black dress") no longer take the usual outfit off the other person.
- If the image engine ever refuses the split picture, Burrow draws it the old way instead of failing.

## [0.7.10] – 2026-11-29 · Group scenes from the start screen

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **Start a group scene from the start screen.** Click **Group** in the message box, click two or more characters
  under it (a tick shows who's in), and type how the scene starts. Before, you could only add characters to a chat
  that was already open.

### Changes
- **Known characters don't need a locked look.** For a character anime models already know (like Albedo), the
  Locked look box now says pictures already show them from their tag and that locking is optional. Trained look
  explains that it usually isn't needed for them.

### Bug fixes
- The "Make 4 pictures" button no longer runs off the edge of the character window while it works. It says
  "Working…" and the full status shows on a line below. Long image model names also stay inside the box.

## [0.7.9] – 2026-11-29 · A tidier Images page

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Changes
- **The Images side panel is easier to scan.** It's split into **Describe it**, **Extras** and **Size**, with less
  small print. The style explanations moved into the style buttons (hover to read them), the "Turn into a prompt"
  note only shows when it has something to say, "Keep it tamer" sits next to Suggest, "How many" shares a line with
  the picture size, and the quality tags a style adds are listed under **Advanced**. The panel is a little wider.
- No red spelling squiggles under tags like `albedo (overlord)` in the picture box for anime models.

### Bug fixes
- With the sidebar folded away, the names above the boxes on the Images page (Style, Who's in it, Describe the
  picture, LoRAs, How many and others) disappeared. They stay now.

## [0.7.8] – 2026-11-29 · A backup folder that works in every browser

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **Backup folder in any browser (Firefox too).** In Settings → Backup and restore, paste the folder you want your
  backups in (for example `D:\Burrow backups`) and press **Use this folder**. Burrow checks it can save there. After
  that, **Back up now** puts every backup in that folder, the card shows when the last one was made, and you can
  restore any of the newest five with one click. Make the folder in File Explorer first: Burrow never creates folders
  on your PC. **Download backup** is still there too.

### Changes
- The folder picker from 0.7.6 (Chrome and Edge only) now only shows where Burrow can't save to the PC by itself.

### Bug fixes
- In Settings → Backup and restore, the two tick boxes were squeezed onto one line. Each has its own line now.

## [0.7.7] – 2026-11-29 · Known characters drawn by their real tag

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept.

### Additions
- **Characters from anime, manga and games come out right.** Anime models know thousands of characters, but only by
  their exact tag, like `albedo (overlord)`. Burrow now has a list of about 40,000 of them. When you name one in a
  chat ("show Albedo from Overlord"), the chat model is told the exact tag, and if it still describes her in its own
  words, Burrow adds the tag for it. The tag is also saved in the look Burrow remembers, so every later picture of
  her uses it too. **Turn into a prompt** and **Write it for me** do the same.
- **Find a known character** when making a character: type a name under **From an anime, manga or game?** and click
  them. Their tag goes at the start of **Appearance for pictures**, and a coloured dot shows how well anime models
  know them (green: well, yellow: maybe, red: get a LoRA from Civitai for this one).
- **Tag suggestions while you type** on the Images page (anime models) and in a character's appearance: real tags,
  most used first. Arrow keys and Enter (or a click) to pick one.

### Changes
- **Asking for other clothes now works with known characters.** A character tag pulls in their usual outfit so
  strongly that other clothes were mostly ignored. Now the clothes you ask for go first and a little stronger,
  the usual outfit is left out of the look, and its pieces go into "Things to avoid" for that picture (only when
  you asked for other clothes; otherwise "Things to avoid" stays exactly as you left it). The adults-only words stay.

### Bug fixes
- Character tags with brackets, like `albedo (overlord)`, are now sent to the image model the way it learned them.
  Before, the brackets were read as "make this word stronger" and dropped.
- Training captions no longer cut the closing bracket off a tag like `albedo (overlord)`.

## [0.7.6] – 2026-11-29 · Backups keep your trained looks, in a folder you choose

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept. Don't update
while a training is running: it would stop it (Burrow warns you about that).

### Additions
- **Backups now include the looks you trained.** A trained look takes hours to make and can't be downloaded again, so
  the backup keeps each look's file, its place in Models and its training notes. Restoring puts them back and the
  character uses its look again straight away. There's a tick box to leave them out if you want a smaller file.
- **A backup folder you choose.** In Settings → Backup and restore, press **Choose a backup folder…** once and pick
  any folder (another drive or a USB stick is best). After that, **Back up now** saves every backup there with one
  click, the card shows when your last backup was made, and Restore lists the backups in that folder. This works in
  Chrome and Edge on the PC Burrow runs on; other browsers and phones keep the normal **Download backup** button.

## [0.7.5] – 2026-11-29 · Safety checks and a faster gallery

A check-up of the whole app. This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained
looks are kept. Don't update while a training is running: it would stop it (from this version on, Burrow warns you
about that by itself).

### Additions
- **Burrow warns you before it stops a running job.** Update, Shut down and the phone-access switch all restart or
  turn off Burrow. If a character's look is being trained, pictures are being made, a reply is being written or a
  model is downloading, the window now says so. Update and Shut down offer "anyway" buttons; the phone switch simply
  waits until Burrow is free.

### Changes
- **Other websites can't press Burrow's buttons.** A web page open in another tab could have sent commands to Burrow
  (for example "shut down"). Burrow now ignores anything that changes things unless it comes from its own page.
- **Free memory now** waits for a reply that is being written, a model switch or a training, instead of cutting it
  off.
- Restoring a backup is refused while a training, a picture or a reply is running.

### Performance fixes
- **The gallery opens much faster.** Grids (Images, Characters, clean up, extra pictures in chat) now load small
  copies of the pictures instead of the full-size files, which are several MB each. The small copies are made once
  and kept. Clicking a picture still opens the full one.
- A Burrow tab you aren't looking at no longer asks for live numbers every few seconds.
- Burrow forgets finished picture jobs after the newest 40, so long sessions don't slowly use more memory (the
  pictures themselves stay in the gallery).
- The "how full is the memory" meter does half the work it did.

### Bug fixes
- Restoring a backup made by an older version of Burrow could leave out parts that were added later (for example
  pictures in chat), which then showed errors. The missing parts are now created during the restore.
- Cancelling or clearing a download or a picture could, rarely, be ignored when two things happened at the same
  moment.

## [0.7.4] – 2026-11-29 · Faster training on big cards

This update takes about 2 to 4 minutes. Your chats, pictures, characters and trained looks are kept. Don't update
while a training is running: it would stop it.

### Performance fixes
- **Training is about a third faster when the graphics card has room.** On a 24 GB card the trainer was only using
  about 10 GB, because a memory saver (gradient checkpointing) was always on. It trades speed for memory. Burrow now
  switches it off when there's clearly room, and if the card still runs out, it starts again with the saver on by
  itself, so you don't have to do anything.

## [0.7.3] – 2026-11-29 · Faster training, and train the person, not the outfit

A training option for characters you'll want in other clothes. This update takes about 2 to 4 minutes. Your chats,
pictures, characters and trained looks are kept.

### Additions
- **Learn the person, not the outfit.** A new tick on the LoRA training page, above **Make 24 practice pictures**.
  With it on, about two in three practice pictures show the character in other clothes (a dress, a hoodie, a coat,
  a kimono…), so the trained look holds the face and body, and later pictures can change the outfit without the
  usual one creeping back in.
- **Uncensored** (a second tick, off by default) widens the practice pictures for uncensored use. The adults-only
  safety words stay on.

### Changes
- **Asking for other clothes now wins.** When a picture asks for clothes the character doesn't usually wear (or none),
  Burrow leaves their usual outfit out of that one picture and keeps the rest of their look (face, hair, scars).
  Mentioning their own clothes ("her scarf blowing in the wind") still keeps the whole outfit. This works in every
  picture, trained look or not.

### Performance fixes
- **Training takes about half as long.** Quick, Normal and Thorough now depend on how many pictures you picked
  (50, 90 and 160 passes over each picture) instead of a fixed 1,500 steps. Normal with 19 pictures is about 850
  steps instead of 1,500, at a slightly higher learning rate, so the face is learned just as well.
- The time estimate starts from a more realistic speed and learns your PC's real speed after any run, even a
  cancelled one.

## [0.7.2] – 2026-11-29 · Space used and clean up

See how much room Burrow takes and free it up safely. This update takes about 2 to 5 minutes. Your chats, pictures,
characters and models are kept.

### Additions
- **Space used and clean up** (Settings). One number for everything Burrow takes on your PC, with a bar and a list:
  chat models, picture models, LoRAs, helper files, pictures, chats and characters, LoRA training files, backups,
  Burrow itself, and what is safe to clear.
- **Safe to clear, in one click.** Old copies of Burrow kept after updates, Docker's build leftovers (these can grow
  to many GB), unfinished downloads, the image engine's scratch files and caches. All of them can be rebuilt or come
  back by themselves. One confirm, and your models, pictures, chats and characters are never touched.
- **Your things, one by one.** Models and LoRAs, pictures (with thumbnails, oldest first) and other files like voice
  files and backup safety copies. Nothing is picked for you. Before anything goes, Burrow lists exactly what will be
  deleted and how much room it frees, warns you when a model is used by a character's locked look or a picture is in
  a chat or a favorite, and only deletes after you tick "I understand" and press the red button.
- **Give the space back to Windows** (optional). Steps and a one-paste command to shrink Docker's disk file after a
  big clean up, because Windows doesn't see the freed room until then.

### Changes
- The old Disk cleanup card is now part of Space used and clean up.
- Hidden "before" drawings from face touch-up can be found and deleted on their own (the touched-up pictures stay).
- Locked-look pictures can't be deleted from the clean up page either, the same as in the gallery.
## [0.7.1] – 2026-11-29 · The first picture starts sooner

A small speed-up. This update takes about 2 to 4 minutes. Your chats, pictures, characters and models are kept.

### Performance fixes
- **No more waiting for the image engine on the first picture.** The first picture after starting Burrow used to
  begin with "Starting the image engine" (about 15 seconds). When you open a chat that has Pictures on, Burrow now
  starts the engine quietly in the background, so it is already running when the first picture is asked for. It
  only does this when there is room next to the chat model, and it never unloads anything to do it.

## [0.7.0] – 2026-11-29 · Train a character's look (Stage 6)

Teach Burrow one character's face for good. This update takes longer than usual, about 10 to 15 minutes, because it
installs the LoRA trainer (about 1.5 GB). Your chats, pictures, characters and models are kept.

### Additions
- **LoRA training.** The sidebar's **LoRA training** page is open. Pick a character with a locked look and press
  **Make 24 practice pictures**. Burrow draws them from the locked look in different poses, angles, faces and places.
  Click any picture that looks wrong to leave it out (15 to 30 good ones is best), then press **Start training**.
- **It attaches itself.** When training finishes, the new LoRA appears in Models → Image models and is attached to the
  character. Every picture of them, in Characters, Images and stories, adds it automatically with its trigger word
  (like `maren_burrow`). A strength slider and an on/off switch are on the training page.
- **Three lengths.** Quick (about 25 minutes), Normal (about 45 minutes, recommended) and Thorough. The time left is
  shown while it runs, and it gets more accurate after your first training.
- **Advanced drawer** for the trigger word, steps, pictures at a time, picture size, rank, alpha, learning rate,
  optimizer and strength. The defaults are tuned for Illustrious / JANKU on a 24 GB card (rank 16, alpha 8).
- **Train a look** button on every character's Edit window, under the locked look.
- A new guide in Help: **LoRA training**.

### Changes
- While training runs, the chat model and the image engine are put away so the trainer has the whole graphics card.
  Chat and pictures say they're waiting and come back by themselves afterwards. A bar at the top of every page shows
  the progress and time left; click it to open the training.
- Training checks the graphics card and RAM before it starts, and picks a smaller batch by itself if VRAM is tight.
- The **Copy for Claude** report now includes the end of the trainer's log.

### Performance fixes
- If free RAM drops below the safety floor while training, Burrow stops the trainer at once, so the PC never locks up.
- The trainer loads the model straight into VRAM and reuses the picture engine's PyTorch, so it needs far less RAM
  and disk.

### Bug fixes
- A locked look being unlocked or replaced no longer loses the character's LoRA: a trained look is kept separately.

## [0.6.10] – 2026-11-29 · Faster model switching

Switching between chat and pictures no longer restarts the image engine every time. This update takes about 2 to 4
minutes. Your chats, pictures, characters and models are kept.

### Changes
- Settings → Fast model swapping now says when the image engine is being kept running for the next picture.

### Performance fixes
- **The image engine stays running between pictures.** Burrow was closing the whole image engine every time you
  went back to chat, so every new round of pictures began with "Starting the image engine" (about 13 seconds on a
  3090) before the model even started loading. It now stays running and only hands the graphics card back. With
  enough spare RAM the image model waits in RAM. With less, the engine lets the model go but stays up, so only the
  engine start is saved. It is closed completely only when RAM is really short.
- **The chat model comes back faster.** After your pictures are done, Burrow reads as much of the chat model into
  spare RAM as fits (before, a model bigger than the spare RAM wasn't read ahead at all). The part that fits loads
  from RAM, the rest from your drive.

### Bug fixes
- Burrow was measuring the image engine's use of the graphics card wrongly: a loaded 8 GB image model showed as
  almost nothing. That is why the engine was never kept warm, and why Settings never explained it. It now goes by
  what the graphics card itself reports.

## [0.6.9] – 2026-11-29 · Face touch-up

Small faces come out clear. This update takes longer than usual, about 5 to 8 minutes, because it installs a new
part. Your chats, pictures, characters and models are kept.

### Additions
- **Face touch-up.** When someone is small in a picture (standing on a beach, across a room), their face used to
  come out blurry or bent, because the image model only had a few dots to draw it with. Burrow now finds small
  faces right after a picture is drawn, redraws just the face in full detail with the same image model, and blends
  it back in. You'll see "Touching up the face…" for a few seconds. Big, clear faces are left alone.
- **See it before.** A chat picture that was touched up shows a "Face touched up. See it before" link under it, so
  you can compare with the first drawing.
- **Off switch.** Settings → Pictures in chat → **Touch up small faces**. It's on by default and works for pictures
  in chats, on the Images page and for character pictures.

### Changes
- The first time, Burrow downloads a small face finder (about 40 MB) in the background. Until it's there, or if
  your PC is offline, a simpler built-in finder is used. It is careful rather than thorough: it misses some faces
  but doesn't mistake other things for one.
- If anything goes wrong during a touch-up, you keep the picture as it was first drawn.

## [0.6.8] – 2026-11-29 · The character window stays open

A quick fix. This update takes about 2 to 4 minutes. Your chats, pictures, characters and models are kept.

### Bug fixes
- **Making pictures no longer closes the character window.** If you changed a character's appearance and then pressed
  **Make 4 pictures**, Burrow saved the change and closed the window, so you couldn't see the pictures arrive or pick
  one. It now saves quietly and keeps the window open while the image model loads and draws.

## [0.6.7] – 2026-11-29 · Clearer faces, safer locked looks, wider chat

From testing a saved character (Maren) in new chats. This update takes about 2 to 4 minutes. Your chats, pictures,
characters and models are kept.

### Additions
- **Locked looks are protected in Images.** The picture a character's look is locked to shows a small lock with the
  character's name. It can't be picked in Select mode or deleted. To free it, open Characters, open that character
  and press **Unlock**.

### Changes
- **Characters are drawn closer.** A picture of a saved or remembered character now shows them from about the knees
  up unless a closer view is asked for. Far-away figures, silhouettes and back views are dropped, because image
  models smear a face that's only a few dots tall.
- **Looks count a little more.** A character's look is given slightly more weight than the scene, so details like a
  scar or a scarf are less likely to vanish in a busy picture.
- **New characters get better looks.** When the AI invents someone, it's asked to write the look as short tags an
  image model knows, and to name every piece of clothing (top and bottom) with its colour.
- **Wider chat.** The chat column, message box and notes are 800 wide (was 740), closer to Claude.
- **The character window is a bit wider**, and long model names no longer push buttons off its edge.

## [0.6.6] – 2026-11-29 · Easier-to-read text

All text is now in **Lexend**, a font made for easy reading, and the grey text (menu items, labels, hints, small
print) is now near-white so it stands out clearly. This update takes about 2 to 4 minutes. Your chats, pictures,
characters and models are kept.

### Changes
- **New font: Lexend** everywhere: menus, buttons, headings, the Burrow name and the AI's replies. It's bundled with
  the app, so it works offline.
- **Brighter text in all six color schemes.** Grey text is now near-white in the dark schemes (Ember Night, Moss,
  Dusk, Harbor) and near-black in the light ones (Paper Day, Sand Day). Main text stays the brightest, so you can
  still tell headings from small print. Every scheme passes the strict (AAA) readability contrast check.
- The grey hint inside the message box ("Load a chat model…") is easier to see too.
- "Coming soon" menu items (Video, LoRA training) are less faded.
- **Book-style text is now off by default.** If you liked the old book font for stories, turn it back on in
  **Settings → Appearance → Book-style text**.

## [0.6.5] – 2026-11-29 · A character's look can't be lost by one click

In 0.6.4 one click on a name under Pictures threw that person's look away for good. That's fixed, and the panel now
explains itself. This update takes about 2 to 4 minutes. Your chats, pictures, characters and models are kept.

### Additions
- **People in this story.** Click **Pictures** under the message box to see everyone the AI made up in this chat,
  with what they look like written out, and three clear buttons for each person: **Change look**, **Save to
  Characters** and **Forget**.
- **Save to Characters.** Keeps that person for good: they appear on the Characters page with their look filled in,
  and every chat pictures them the same way.
- **Bring back.** A look you forgot can be brought back, even one forgotten in 0.6.4, because the AI wrote it into
  the story the first time it pictured that person. Right after pressing Forget the button says **Undo**.
- **Change look.** Fix a detail (say, the wrong eye colour) and every later picture uses your version.

### Changes
- **The Pictures button opens its panel.** When Pictures is already on, clicking the button now shows the panel
  instead of switching pictures off. To switch them off, press **Turn pictures off in this chat** inside the panel.
- The Pictures guide (Help page) explains how a look is kept, and how to keep someone for good.

### Bug fixes
- Clicking a person's name no longer deletes their look.

## [0.6.4] – 2026-11-29 · Characters that stay the same, and replies that always arrive

Fixes from the first real test of stories with pictures. This update takes about 2 to 4 minutes. Your chats, pictures,
characters and models are kept.

### Additions
- **Pictures button on the new-chat screen.** The big message box you see when Burrow opens now has the **Pictures**
  button too, already lit when you have an image model, so you can see the feature before your first message. Click
  it to start a chat with pictures off.
- **New guide: Pictures in chat** (Help page, and a tip on the new-chat screen the first time).
- **Characters the AI invents keep their look.** When the AI pictures a new person, it now writes down what they
  look like (hair, eyes, build, clothes) and Burrow remembers it for that chat. Every later picture of that person
  starts from the same look. Click **Pictures** under the message box to see the remembered looks; click a name to
  forget one. Characters you saved yourself with a look still use that saved look.
- **Get a reply.** If your message is the last thing in a chat and nothing answered it, a **Get a reply** button
  shows under it, so you don't have to send the message a second time.
- **Stop really stops.** The Stop button now tells the chat model to stop writing, so the graphics card goes quiet
  right away.

### Changes
- **A picture keeps its place.** The box in the reply has the finished picture's shape from the first moment: the
  live preview fills it while it's drawn, then the finished picture fades in. Before, it showed tiny for a few
  seconds and then jumped to full size.
- **"Turn into a prompt" says why it waits.** Your chat model writes the prompt, and it takes turns with the image
  model on the graphics card. The Images page now says so while the chat model wakes up, and that the image model
  comes back by itself when you make the picture.
- **Thinking has a limit.** With Think on, the model gets a share of the reply for planning (about half, at most
  1,500 tokens). If it's still planning after that, Burrow says "moving on to the reply" and has it write the answer
  using its notes. Before, a long think could use the whole reply and leave you with only "hit the length limit".
- **Stories stay in the chat.** Chapters and roleplay are written straight into the reply with pictures between
  the paragraphs, not tucked into a document on the side.
- **The AI knows who has a saved look.** It's told exactly which names have one, and that the list is always up to
  date, so it stops second-guessing whether it may picture someone.
- Unchanged, on purpose: the AI still finishes writing first and then draws all the pictures in one go, so the
  models only take turns once.

### Bug fixes
- **A reply keeps going if the page loses touch.** Replies are now written in the background, so reloading the page,
  a slow model load or a dropped connection no longer loses the answer. The chat shows "still writing" and the reply
  appears when it's done. You also can't send a second message on top of one that's still being answered, which is
  what made doubled messages.
- **An empty answer says so.** If the chat model comes back with nothing, Burrow now tells you and offers
  **Get a reply** instead of showing nothing at all.
- **The update screen closes by itself.** It could sit on "Step 4 of 4" after the update had finished, because the
  page reloaded a moment before the updater wrote its last line. (If you see it stuck one last time while installing
  this update, press F5.)

## [0.6.3] – 2026-11-29 · Pick many pictures at once

Tidy up **Your pictures** on the Images page in one go instead of one picture at a time. This update takes about 2 to
4 minutes. Your chats, pictures, characters and models are kept.

### Additions
- **Select button in Your pictures.** Press **Select**, click the pictures you want (a tick shows on each), then use
  the bar at the top: **Favorite**, **Unfavorite**, **Save to PC** (several pictures come as one .zip file),
  **Tag to character** / **Untag**, or **Delete**. Press **Done** or Esc to stop selecting.
- **Shift-click picks a range**: click one picture, then Shift-click another to pick everything in between.
  **Select all** picks every picture shown (Ctrl+A works too). Ctrl-click a picture to start selecting straight away.
- **Delete asks first**, and says how many pictures will go. Chat pictures you delete show "This picture was
  deleted" with **Redo**, and a character whose face was deleted goes back to their plain avatar.
- **Tag to character** links pictures to a character by hand, so the character filter finds them (handy for pictures
  made before the character existed). Untag only removes these hand-made tags.

## [0.6.2] – 2026-11-29 · Pictures in chat, hardened

A check-up of the new pictures in chat, fixing the problems most likely to bite before they do. This update takes
about 2 to 4 minutes. Your chats, pictures, characters and models are kept.

### Additions
- **Only when I ask.** Click **Pictures** under the message box and untick "Let the AI add pictures by itself" to get
  pictures only when you ask for one. Each picture pauses the chat model for a moment, so this keeps a long story
  quick.
- **Draw it.** If a reply was stopped, or Pictures was off, a picture the AI asked for shows a **Draw it** button
  instead of staying empty.

### Changes
- Writing a new version of a reply, deleting it or deleting the chat now cancels that reply's unfinished pictures,
  so Burrow doesn't swap models for a picture you'll never see.
- Chat pictures count as "using" the image model, so Disk cleanup won't call it unused.
- A picture's `who` name now has to match a character's full name or first name (before, two characters sharing a
  first word could be mixed up).

### Bug fixes
- **A picture could unload the chat model while it was still writing** (for example if you sent the next message
  right after a reply that had a picture). Pictures now wait for the reply to finish, and a message sent just as a
  picture starts brings the chat model back by itself instead of failing.
- **Blur pictures** (Settings → Privacy) now also blurs pictures in chats.
- A chat picture deleted from Images showed as a broken image. It now says it was deleted, with **Redo**.

## [0.6.1] – 2026-11-29 · Big chat models load again, better picture prompts

Fixes "needs about 20.7 GB of VRAM … Burrow stopped to protect your PC" for the recommended Qwen3.8 27B chat model on
a 24 GB card, and makes "Turn into a prompt" much better with several people. This update takes about 2 to 4
minutes. Your chats, pictures, characters and models are kept.

### Additions
- **Suggest button under "Things to avoid".** Fills in a good starting list for the picked style (or a general one).
  Edit it or press Clear.
- Chat models now **fit themselves** when they are a little too big: Burrow first stores the chat memory at 8-bit
  (about half the space, no noticeable change), then shrinks the memory size step by step (never below 4K). A note
  under the model menu says what it did. It only refuses when even that can't fit.

### Changes
- **"Things to avoid" is really empty unless you fill it.** Burrow no longer adds the style's list behind your back
  (pictures the AI draws in chat included). The only words always added are the adults-only ones in the Anime style
  ("child, loli, shota, underage"); they can't be turned off.
- **"Turn into a prompt" writes proper anime tags for groups:** people count first (2girls, 1girl, 1boy…), then each
  person's hair, eyes and outfit kept together so colours don't swap between people, then what they do together,
  the setting, lighting and camera. It knows the people-count button and the saved characters you picked, so it
  doesn't repeat their looks.
- Writing helpers ("Turn into a prompt", "Write it for me") bring back the chat model you used last instead of
  saying "load a chat model first".
- The model list says "Fits: Burrow will shrink its memory a little" instead of "Too big" when it can make a model fit.

### Bug fixes
- **Newer "hybrid" chat models (Qwen3.5 and later, and others) were counted as needing 3 to 4 times too much memory**
  for the conversation, so Qwen3.8 27B showed 20.7 GB instead of about 18 GB and wouldn't load. Burrow now counts
  only the layers that really keep a memory.
- "Turn into a prompt" kept only the first line when the chat model put each person on their own line.
- Quality tags the chat model added (masterpiece, best quality…) are removed, since the style adds them already.

## [0.6.0] – 2026-11-29 · Pictures in chat

The start of Stage 4: the AI can now draw pictures right in the chat, in any chat (no project needed). Ask it to
"show me" or "draw" something, or let it add a picture at a big moment in a story. This update takes about 2 to 4
minutes. Your chats, pictures, characters and models are kept.

### Additions
- **Pictures switch.** A new **Pictures** button under the message box. When it glows, the AI knows an image
  generator is connected and can draw. It's on by default once you have an image model. Clicking it shows which
  image model it uses and lets you pick another one for that chat.
- **Pictures appear in the reply**, right where the AI put them, with a live preview while they're drawn. Each one
  has **Prompt** (see what was asked for) and **Redo** (draw it again). Click a picture to open it full size. They're
  also saved in Images like any other picture.
- **Draw this.** Every AI reply has a new picture button. It turns that part of the story into a picture, even in
  chats where Pictures is off, and in older chats.
- **Characters keep their look.** When the AI pictures a character with saved **Appearance for pictures** (or a
  locked look), Burrow adds their look and LoRAs for you. Illustrious models like JANKU get the Anime preset, and
  two-person scenes come out wide.
- New **Pictures in chat** option in Settings, to choose whether new chats start with Pictures on.
- The **book page** export now includes the pictures.

### Changes
- Pictures are made after the reply has finished writing, so the chat model is never interrupted. Burrow swaps the
  chat model back in when you send your next message, as before.
- Read aloud skips the picture prompts.

### Bug fixes
- The chat model said it was "text only" and told you to paste prompts into another app, because nothing told it
  Burrow can draw. It now knows, in every chat.

## [0.5.9] – 2026-11-29 · Burrow's own icons

A cleaner look: every emoji in the app is now one of Burrow's own line-drawn icons, in the same style as the Tunnel
logo, and they change colour with your color scheme. This update takes about 2 to 4 minutes. Your chats, pictures,
characters and models are kept.

### Additions
- **90 drawn icons.** Characters, projects, recommended setups, guides, buttons and badges all use them. Each sits
  on a soft tile in your scheme's accent colour.
- **New icon picker.** Characters → Edit and the project dialogs show a grid of icons to click instead of a list of
  emoji. Characters get 24 to choose from (8 new ones: wolf, cat, ghost, skull, shield, heart, leaf and music) and
  projects 20.
- Each guide in Help has its own icon.

### Changes
- Your existing characters and projects keep their icon: Burrow swaps the old emoji for the matching drawing.
  Anything it has no drawing for (for example from an imported character card) shows the character's first letter.
- "Write it for me" now picks the character's icon from Burrow's list, so it always has a drawing.
- Menus (dropdowns) show plain names without emoji.
- Ticks, stars, arrows and dots in buttons and badges are drawn icons too, so they look the same on every PC.

### Bug fixes
- The soft accent colour behind picked chips, the swap banner and the AI's avatar was missing, so those showed no
  tint. It's back in all six schemes.

## [0.5.8] – 2026-11-29 · Voice

Hear your stories and talk instead of typing. This update takes about 3 to 6 minutes (it adds the voice engines).
Your chats, pictures, characters and models are kept.

### Additions
- **Read aloud.** Settings → Voice → Install (about 350 MB, once). Then press the speaker under any reply to hear it.
  Code, pages and documents in a reply are skipped. Turn on **Read every new reply out loud** to hear replies as
  they arrive.
- **A voice per character.** Characters → Edit → **Voice for reading aloud**: 28 English voices (American and
  British) and a speed slider, with **Try it**. In group scenes each character speaks in their own voice.
- **Talk to type.** Settings → Voice → Install (about 490 MB, once). Press the microphone in the message box, talk,
  press it again, and your words appear in the box to check before sending. Works in many languages.
- Both run on the processor, not the graphics card, so they never push out the chat or picture model. Nothing you
  say leaves your PC. **Free memory now** also unloads them.
- New "Voice" guide in Help.

## [0.5.7] – 2026-11-29 · Backup, PIN lock and phone access

Keep your stories safe and private, and use Burrow from your phone. This update takes about 2 to 5 minutes. Your
chats, pictures, characters and models are kept.

### Additions
- **One-click backup.** Settings → Backup and restore → **Download backup** saves your chats, projects, characters,
  settings and pictures in one .zip file. Models aren't included (they're huge), but the backup remembers which ones
  you had.
- **Restore.** Choose a backup file and Burrow puts everything back. Your installed models, PIN and phone setting stay
  as they are, and a copy of how things were just before is kept.
- **PIN lock.** Settings → Privacy → **Set a PIN**. Every browser and phone needs the PIN to open Burrow (this one is
  remembered for 30 days). A lock button at the bottom of the sidebar locks it straight away. Wrong guesses slow down
  after 5 tries. Forgot it? Help → "Backup, PIN and phone" has a one-line reset.
- **Blur pictures.** Pictures stay blurry until you point at them or open them.
- **Use from your phone.** With a PIN set, Settings → **Use from your phone** opens Burrow to your home Wi-Fi.
  Burrow restarts once by itself, then shows the address to type into your phone's browser.
- **Copy for Claude.** Every red error box (and Settings → Something not working?) has a button that copies a short
  problem report: version, graphics card, what was loaded, recent errors and the end of the engine logs. It never
  includes chats, pictures, tokens or your PIN. Paste it into your chat with Claude.
- New "Backup, PIN and phone" guide in Help.

### Changes
- The port Burrow uses can now be opened to your home network from Settings. It stays this-PC-only unless you turn
  phone access on, and updates keep whichever you chose.

## [0.5.6] – 2026-11-29 · Memory, downloads and speed

Keep your PC comfortable. This update takes about 2 to 5 minutes. Your chats, pictures, characters and models are
kept.

### Additions
- **RAM on the memory bar.** The box at the bottom of the sidebar now shows normal memory (RAM) under graphics
  memory (VRAM). It turns orange when RAM is running low.
- **Free memory now.** One button under the memory bar unloads the chat model and the image engine, so a game or
  another app gets your whole PC back. It waits if pictures are still being made.
- **Pause and resume downloads.** Pause a download (nothing is lost) and resume it later, or use **Pause all** and
  **Resume all**. Waiting downloads show their place in line and running ones show the time left.
- **Disk cleanup.** Settings → Disk cleanup lists leftover pieces of cancelled downloads (tick and delete) and every
  model biggest first, with when you last used it. Models not used for 30 days are marked **Unused**.
- **Speed test.** Load a chat model and press **Speed test** in Models → My chat models to see how fast it writes
  on your PC (tokens per second). The result also shows in the model menu.
- **Favourite models.** Press the star next to a model to put it at the top of every model menu.
- New "Memory and speed" and "Downloads and disk space" guides in Help.

## [0.5.5] – 2026-11-29 · Picture tools

Fix, improve and find your pictures without starting over. This update takes about 2 to 5 minutes. Your chats,
pictures, characters and models are kept.

### Additions
- **Picture tools.** Click any picture in your gallery:
  - **More like this** makes 4 more with the same settings.
  - **Small changes** makes 4 slightly different versions of that exact picture.
  - **Upscale 2×** makes it twice as big (up to 2048 pixels) and redraws it lightly for sharper detail.
  - **Fix an area** lets you paint over a face, hands or anything else and redraws only that part. The rest of the
    picture stays exactly the same.
- **Turn into a prompt.** Write what you want in plain words and press **✨ Turn into a prompt**. The chat model
  rewrites it the way your image model likes it: tags for anime models, sentences for Flux, Chroma and Z-Image.
  **Undo** puts your words back.
- **Outfits and expressions.** Save outfits ("Armor") and expressions ("Angry") on a character. Pick them when making
  their pictures on the character page, or click them under the character on the Images page to add them to the
  description.
- **Find pictures.** Filter the gallery by character, or search the words in their descriptions.
- **Time left.** Pictures in the queue show about how long is left, and with two or more waiting, when they'll all be
  done. Burrow learns how fast each image model is on your PC from the pictures you make.
- New steps in the "Making pictures" guide.

## [0.5.4] – 2026-11-29 · Lore book, chapters and group scenes

Bigger worlds, longer stories and more than one character at a time. This update takes about 2 to 5 minutes. Your
chats, projects, characters and models are kept.

### Additions
- **Lore book.** Give a project note some keywords (like "Vell, harbor") and it becomes a lore entry: the AI only sees
  it when one of those words comes up in the last few messages, so a big world doesn't fill the AI's memory. Lore
  entries show a key icon in the notes list.
- **Character card lore.** When an imported character card comes with lore, Burrow offers to make a story project
  for them with every entry already in its lore book.
- **Chapters.** Chats in a project are now numbered chapters (oldest first). Press **Next chapter** at the top of a
  project chat: Burrow writes a recap of the chapter into the project's notes and opens the next chapter, so the
  story carries on without dragging the whole old chat along.
- **Group scenes.** Press **Group** under the message box and tick two or more characters. They take turns
  answering, each in their own voice and with their own name and icon. Name someone in your message to have them
  answer, pick **Who answers** above the box, or press **Let them talk** to let the next character speak without
  writing anything yourself.
- New guides for group scenes, chapters and the lore book (Help page, and a tip the first time you use them).

### Bug fixes
- Chat models whose templates refuse two replies in a row from the same side no longer fail when that happens
  (common in group scenes): Burrow joins them into one turn before sending.

## [0.5.3] – 2026-11-29 · Artifacts and pick lists

Ask for a web page, small app, mockup, diagram, idea board or long document and it appears live in a panel beside the
chat, like Claude's artifacts. The AI can also offer choices as buttons. This update takes about 2 to 5 minutes. Your
chats, projects and models are kept.

### Additions
- **Artifacts side panel.** Web pages and apps (HTML with CSS and JavaScript), SVG pictures, Mermaid diagrams, Markdown
  documents and code open on the right while the AI writes them: first the code fills in, then the real thing appears
  and you can click around in it. **Preview / Code** switch the view, and **Copy**, **Download** and **Open in tab**
  are at the top.
- **Versions.** When you ask for a change, the AI writes a new version and the old ones are kept. The **‹ v2 of 3 ›**
  arrows flip between them, and each card in the chat says which version it is.
- **Pick lists.** The AI can end a reply with options as buttons. Click one and it's sent for you, or press
  **Something else…** to type your own.
- **Idea boards that talk back.** HTML pages the AI makes (decision pages, comparisons, idea cards) can have their own
  **Pick this** buttons that send your choice back into the chat.
- **The right model for the job (optional).** When you ask for a page, app, diagram or code and the recommended Coding
  model is installed, Burrow switches to it for the reply ("Switching to … for this job"), then puts your usual model
  back when the chat moves on. **Switch back now** under the message box does it right away. Choose the model, or turn
  this off, in **Settings → Artifacts and building**.
- **A new guide**, "Artifacts and pick lists", pops up the first time you get one and lives on the Help page.
- Each chat can turn artifacts off in its own settings (the sliders button).

### Changes
- The AI is now told about artifacts and pick lists in every chat (about 300 words, roughly 450 tokens, counted in the
  memory ring's "instructions" part). Turning the feature off removes them.

## [0.5.2] – 2026-11-29 · Faster model swaps and a Storage page

Switching between chatting and making pictures is much quicker now, the bar at the top shows exactly how long each
swap took, and a new Storage page shows where everything is kept and how fast it is. This update takes about 2 to 5
minutes. Your chats, projects and models are kept.

### Additions
- **A "Fast swaps and storage" guide** on the Help page (the **?** at the bottom of the sidebar).
- **Settings → Storage.** See where your models, pictures, and chats and settings are kept, how much room they use,
  how much is free, and whether they're on fast storage. **Test speed** measures a drive in a few seconds and tells you
  how long a 17 GB chat model would take to load from it. **How to move everything to a faster drive** gives you the
  click-by-click steps to move Docker's disk (where all of Burrow's files live) to your fastest drive.
- **Live swap timer.** The bar at the top counts the seconds while models swap, then shows "✓ Chat model ready in
  3.2 s" for a few seconds. Hover over it to see how long each step took.
- **Settings → Fast model swapping**: switch "Keep models warm in RAM" on or off, see how much RAM Burrow can use, and
  the time of the last swap.
- **More RAM for Burrow, in one paste.** If Windows only lets Docker use half your RAM (the default), Settings shows a
  tip with a **Copy the command** button and five simple steps to raise it.

### Performance fixes
- **The image model is kept warm.** When you go back to chatting, Burrow moves the image model into RAM instead of
  closing the image engine, so your next picture skips the engine start (often 10 to 60 seconds) and the read from
  your drive. Your chat model still gets the whole graphics card.
- **Smart preloading.** While you look at your pictures, Burrow quietly reads your chat model into spare RAM, so
  switching back to chat loads from memory instead of the drive. Opening the Images page starts the image engine
  ahead of time when there's room next to the chat model, and preloads the picked image model.
- **Never at the cost of your PC.** Burrow always leaves 3 GB of RAM free. If RAM runs low it lets go of the warm
  model by itself (checked every 5 seconds), and it only keeps things warm when they fit.

## [0.5.1] – 2026-11-29 · Character cards

Characters get a face and a locked look, can be written from one sentence or imported from character card sites, and
every feature now comes with a short built-in guide. This update takes about 2 to 5 minutes. Your chats, projects,
characters and models are kept.

### Additions
- **Locked looks.** Open a character, pick an image model under **Locked look** and press **Make 4 pictures**. Click
  the one that looks right and press **Lock this look**. Burrow saves that picture's model, style, LoRAs, seed and
  size, and every later picture of the character (on the Images page too) reuses its LoRAs, so they keep looking like
  themselves. The chosen picture becomes their portrait.
- **Write a character from one sentence.** In **New character**, type an idea like "a grumpy elf blacksmith" and press
  **Write it for me**. The loaded chat model fills in the name, personality, first message and appearance tags for you
  to check before saving.
- **Import character cards** (.png or .json) from SillyTavern, Chub and similar sites with **Import card**. The card art
  becomes their portrait.
- **Director's note.** Press **Director** under the message box and write where the story should go next ("A storm
  traps them in the tavern, keep it tense"). Every reply follows it, without mentioning it, until you change or clear
  it. The button glows while a note is on.
- **Built-in guides.** A short welcome tour the first time you open Burrow, a "New to…? Show me" tip the first time you
  open chatting or Characters, and a **Help** page (the **?** at the bottom of the sidebar) to replay any guide.

### Changes
- Character cards show their portrait (when they have one) and a lock when their look is locked.
- Deleting a character now needs a second click, so it can't happen by accident.

## [0.5.0] – 2026-11-29 · Story tools

Tools for writing longer stories: keep different versions of a reply, search everything, pin favorites, let the AI
keep your world's notes up to date, add files as notes, and export your story. This update takes about 2 to 5
minutes. Your chats, projects and models are kept.

### Additions
- **Versions (branching).** Writing a new reply, or editing one of your messages and sending it again, no longer
  throws the old one away. Small **‹ 2 / 3 ›** arrows under the message let you flip between versions, and everything
  that came after each version comes back with it.
- **Search** all your chats by title or by words in any message: the **Search** button in the sidebar, or press
  **Ctrl+K**. Matching words are highlighted.
- **Pin** chats and projects (the pin icon at the top of a chat or project). Pinned chats get their own section at
  the top of the sidebar, and pinned projects are listed first.
- **Story notes.** In a project chat, press **Story notes** at the top, or **Review** when Burrow offers it after
  10 new messages. The AI picks out new facts (names, looks, places, events, secrets). You tick the ones to keep
  and fix their wording, and they're added to the project's **Story facts** note, so every chat in the project
  remembers them.
- **Upload notes.** Add text files (.txt, .md, .html) to a project's notes with **Upload**, or drag them onto
  the Notes box. A very big file is added switched off, so it doesn't crowd the AI's memory.
- **Export** a chat (the download icon at the top) or a whole project (each chat becomes a chapter) as a printable
  **book page** (use Print → Save as PDF to get a PDF), **Markdown** or **plain text**. Choose **Story only** (just the
  AI's writing) or **Whole chat**.
- **Word count** of the AI's writing at the top of each chat.

### Changes
- Chat settings is now a small sliders icon, which leaves more room for the chat's name.

## [0.4.1] – 2026-11-29 · Recommended setups

Not sure which models to get? Burrow now picks the best models for what you want to do, sized for your graphics card,
and installs the whole set in one click. This update takes about 2 to 5 minutes.

### Additions
- **Recommended setups** (new page in the sidebar). Pick a kind of project: **All-rounder** (start here), **Story
  writing & roleplay**, **Anime pictures**, **Realistic pictures** or **Coding**. Burrow shows the best chat and
  picture models for your card (8, 12, 16 or 24 GB), why each was picked, whether they take turns on the card or fit
  together, and the best settings. **Install this setup** downloads them all and sets the chat settings for you.
- **Standard or Uncensored** switch. Standard models keep the usual safety rules; uncensored ones have them removed.
- **Always up to date.** The list lives on GitHub and Burrow checks it once a day, so picks improve as new models come
  out, without an app update. When a better model is recommended for a setup you installed, the sidebar shows a dot.
- **"Use a recommended setup"** when you make a new project, and a "Best models for this" card on each project page.
- A preview of the **video** picks for Stage 5 (fast and best-quality models for each card size).

## [0.4.0] – 2026-11-29 · Claude-style layout, projects and long-chat memory

A new layout that works like Claude's, plus **projects** for story worlds and automatic summaries so long chats never
"forget" the start. This update takes about 2 to 5 minutes. Your chats, characters and models are kept.

### Additions
- **Projects.** Group chats into a project, like one story world. A project has shared **instructions** (genre, tone,
  rules), a **cast** of characters (their description and looks are shared so the AI keeps them consistent), **notes**
  (places, history, a story so far, each one can be switched on or off), and **who you talk to** in new chats (the
  Storyteller by default). Every chat in a project already knows all of that, so you can start a fresh chat for each
  chapter or side story without carrying the whole history along.
- **Automatic summaries for long chats.** When a chat gets close to the model's memory limit, Burrow asks the loaded
  model to summarize the oldest messages and the AI reads that summary instead. All your messages stay on screen, and a
  dashed line shows where the summary ends. You can turn this off in **Settings → Long chats**.
- **Memory ring** in the message box: shows how full the AI's memory is. Click it to see what's using the room
  (instructions, project, summary, recent messages), press **Summarize now**, read or fix the summary, or **Save to
  project notes** so new chats in the project know what happened.
- **Live progress steps** while a reply is made, like "✓ Chat model is back, ✓ Summarized 12 older messages,
  ✱ Writing the reply".
- **Think switch** in the message box. On: the AI plans before it writes (slower, more careful). Off: faster replies.
  It's on for normal chats and off for Storyteller chats; turning it on explains the trade-off. (Some models can't skip
  thinking, and for those the switch does nothing.)

### Changes
- **Claude-style layout.** Burrow opens on a blank chat: a greeting, a big message box in the middle, and your
  characters as optional buttons underneath. The sidebar has New chat, Projects, your recent chats (with the project's
  icon) and can be **folded away** into a slim icon bar with the button at the top (it remembers). On a small window
  the sidebar slides over the page.
- Settings and Shut down moved to small icons at the bottom of the sidebar.
- The AI's thinking now shows as a small folded "Thought for 12s" line you can click to open.
- Replies without a character no longer show an avatar, just the text, like Claude.
- Chat settings can move a chat into or out of a project.

## [0.3.5] – 2026-11-29 · Sturdier downloads, safer updates

A bug hunt for things that break on real PCs: flaky internet, full disks, updates that go wrong, and engines that crash.
This update takes about 2 to 5 minutes.

### Additions
- **Try again button for downloads.** A download that failed or was cancelled now has a Try again button. It carries on
  from where it stopped instead of starting over.
- **Updates now undo themselves if the new version won't start.** Burrow keeps a copy of the version you had. If the
  new one doesn't come up healthy within a few minutes, it puts the old one back and tells you, with the new version's
  last messages to send to Claude.

### Changes
- **Rebuild Burrow.bat** now builds the newest version from GitHub, so an older copy of the Burrow folder can't take
  you back to an old version by accident. (If GitHub can't be reached, it uses the folder's files like before.)
- **Burrow Logs.bat** works even if Docker Desktop isn't running yet (it tells you to start Burrow first) and no
  longer depends on the files in the folder.
- Start Burrow explains two more common problems: another program using Burrow's address (port 7700) and a full C: drive.

### Performance fixes
- Reading the graphics card's memory (nvidia-smi, which can be slow on Windows) no longer pauses the rest of Burrow,
  so chat replies keep streaming smoothly while the page refreshes.
- After each successful update, old copies of Burrow left behind by earlier updates are removed. They could quietly
  use many GB of disk space.

### Bug fixes
- **Downloads survive a flaky connection.** Every download (big or small) now retries with growing pauses when the
  connection drops or the server is busy, and picks up where it stopped. Before, small files had no retry at all.
- **A download that gets cut off is never kept as "installed".** Before, a file whose connection closed early could be
  saved as finished and then fail to load.
- **A full disk now says so** ("Your disk is full…") instead of a cryptic error, and the free-space check before a
  download counts the downloads already waiting in line.
- **Long Civitai downloads no longer fail half way** when Civitai's download link expires: Burrow asks for a fresh one
  and carries on.
- A model file that's gone from Hugging Face or Civitai (HTTP 404) gets a clear message instead of several retries.
- A chat model split into several files no longer shows up as installed while some of its parts are still downloading.
- **The update can't be started twice.** Pressing Update while one is already running used to cancel it half way.
- **The update screen no longer waits forever** if the updater disappears (for example the PC restarted or Docker
  Desktop closed mid-update). It now says what happened and that you can press Update again.
- The updater retries downloading the new version from GitHub, and explains when GitHub asks Burrow to slow down
  instead of saying "Are you online?".
- **Switching or unloading a chat model while one is still loading** no longer shows a false "failed to load" error or
  stops the wrong model.
- **If the chat engine crashes mid-reply** (usually out of memory), Burrow now says so and suggests a smaller context
  or model, instead of silently ending the reply. What was written so far is kept.
- A picture that gets stuck is stopped after 45 minutes instead of waiting forever, and a brief hiccup talking to the
  image engine no longer fails the picture. A crash from running out of memory is explained.
- If a chat message waits more than 10 minutes for pictures to finish, it now tells you, instead of stopping the
  picture that was still being made.
- A one-off hiccup reading the graphics card is checked again before Burrow decides it can't see the GPU (which would
  turn off the "will it fit" checks).

## [0.3.4] – 2026-11-29

### Bug fixes
- **The update screen no longer freezes on "Starting the update…".** The rest of the page refreshes every few seconds,
  and each refresh restarted the update screen's timer before it ever checked on the update. So it never showed
  progress and never reloaded by itself, even after the update had finished. It now checks every 2 seconds no matter
  what, and notices the new version reliably. (If you're ever stuck on that screen in an older version, just reload the page.)
- **Updates no longer fail when Ubuntu's main package server can't be reached** (some networks can't reach
  archive.ubuntu.com). Burrow now uses https, retries with timeouts, and falls back to backup mirrors. Python packages
  and the picture engine download also retry, so a flaky connection doesn't stop the update.
- The update's log now also shows in Docker Desktop (Containers → burrow-updater → Logs), not only inside Burrow.
- If an update failed, **Settings** now shows what went wrong even after you reload the page (for a day), so you can
  send it to Claude.

## [0.3.3] – 2026-11-29 · New logo

### Changes
- **New Burrow logo**: the "Tunnel", three arches getting deeper like looking into a burrow. It now also shows in the
  browser tab, as the app icon and at the top of the README. The logo files (one-color versions that follow each color scheme,
  plus an app icon) are in `docs/brand/` and `frontend/public/`.

## [0.3.2] – 2026-11-29 · A new look ("Hearth")

### Additions
- **Six color schemes**: Ember Night (the default), Paper Day, Moss, Dusk, Harbor and Sand Day. Two of them are
  light. Pick one in **Settings → Appearance**. It changes right away and is remembered.
- **Book-style text** for the AI's replies: stories show in an easy-to-read book font. You can switch it off in
  Settings → Appearance.
- A **New chat** button at the top of the sidebar.
- The new **Burrow logo** ("Tunnel": three arches going deeper) in the sidebar. It takes on your color scheme.

### Changes
- A calmer, more modern look throughout: a cleaner sidebar with your recent chats, a centered conversation
  column, your messages in soft bubbles, and a rounded message box at the bottom.
- Softer, rounder cards, buttons and boxes on every page. Warnings and "fits / tight / too big" badges now match
  whichever color scheme you pick.
- The fonts (Inter and Newsreader) are now built into Burrow, so the look stays the same without internet.

## [0.3.1] – 2026-11-29

### Additions
- **The update screen now shows what's happening**: which step it's on (1 of 4 to 4 of 4), a progress bar with a
  percentage, how long it's been running, and a live log of what Docker is doing. You can hide or show the log.
- If you reload the page in the middle of an update, it goes straight back to the progress screen.

### Changes
- The update screen's time estimate now matches the update: small updates say 2 to 5 minutes, big ones (like
  0.3.0's picture engine) say 10 to 30. The Update window shows the estimate before you start.

## [0.3.0] – 2026-11-29 · Stage 2: pictures and LoRAs

> This update is bigger than usual: it adds the picture engine, so it downloads a few GB and can
> take 10 to 30 minutes. Keep the tab open; it reloads by itself when it's done.

### Additions
- **Images page.** Describe a picture and click **Make picture**: sizes, how many (1 to 4), live progress with a
  preview while it draws, Cancel, and an **Advanced** drawer (steps, guidance, sampler, scheduler, seed, CLIP skip,
  Flux guidance, exact size).
- **Start from a picture** (image-to-image): drop in a picture, or click **Use as starting picture** on one you
  made, and choose how much to change it.
- **LoRAs**: add as many as you like, each with its own strength slider and on/off switch. Their trigger words
  show as buttons you can click to add them to your description.
- **Gallery** of everything you make, with favorites, "Use these settings", save to PC and delete.
- **Anime style**, built from your JANKU setup: one-click **JANKU v7** download, Euler a / 28 steps / CFG 5 /
  CLIP skip 2, portrait and two-person sizes, the quality tags added for you, your "things to avoid" list,
  "Who's in it" buttons (1girl, 1boy, 2people…), and a "Keep it tamer" switch. Adult-only tags
  (child, loli, shota, underage) are always avoided in this style.
- **Character looks**: give a character an "Appearance for pictures" line (in Characters) and pick them on the
  Images page. Their look is added word for word every time, so they stay consistent.
- **Image models in the model manager**: search **Civitai** (models and LoRAs, with previews, adult previews
  blurred unless you choose otherwise) and **Hugging Face**, one-click downloads, and pick-up of files you copy in
  yourself. Burrow reads each file to tell what it is (SD 1.5, SDXL / Pony / Illustrious / NoobAI, Flux.1,
  Chroma, Z-Image, LoRA, helper file) and puts it in the right place.
- One-click **helper files** for Flux, Chroma and Z-Image models (text encoders and VAE).
- **Model updates**: Burrow checks Civitai and Hugging Face for newer versions of your chat and image models,
  shows a count on **Models**, says whether the new version still fits your graphics card, and updates in one click.
- **Automatic model swapping**: when a picture needs more room than is free, Burrow puts the chat model away while
  it draws and brings it back when you chat again. A bar at the top shows every step ("Unloading chat model…",
  "Loading image model…"). This lets each model use the whole card, so bigger models are fine. Turn it off in
  Settings if you prefer.
- Settings: Civitai API key, adult models in Civitai search, and automatic swapping.

### Changes
- The picture engine (ComfyUI 0.46, hidden: no node graphs) only starts when you make a picture, and
  **Unload image model** frees the graphics card again.
- The GPU bar counts the picture engine as Burrow's memory too.
- Image recipes live in a data file (`recipes.json`), so new kinds of models and new styles can be added without
  rewriting the app.
- The changelog is now sorted into Additions, Changes, Performance fixes and Bug fixes.

### Bug fixes
- Loading a chat model while the picture engine holds the graphics card now frees the picture engine first
  instead of refusing.

## [0.2.1] – 2026-11-29

### Bug fixes
- The model download list no longer shows small helper files (vision projectors, imatrix and draft files)
  as if they were the model, and never marks them ⭐ best pick.

## [0.2.0] – 2026-11-29

### Additions
- **Update button.** Burrow checks GitHub for new versions (on start and every hour) and shows
  "Update to x.y.z" at the bottom of the sidebar. One click shows what's new, downloads it and rebuilds Burrow,
  then the page reloads by itself. If an update fails, Burrow keeps running the version you had.
- **Shut down button** at the bottom of the sidebar: unloads the AI, frees your GPU and turns Burrow off.
- Settings → Updates: check now, update now, and the details if an update failed.
- `Rebuild Burrow.bat` for emergencies.

### Changes
- `Start Burrow.bat` now just starts your installed Burrow (fast), and only builds it the first time.
- `Stop Burrow.bat` stops Burrow without removing it.

## [0.1.2] – 2026-11-29

### Additions
- **Continue ▸** button when a reply hits the length limit, plus a "keep writing" button on the latest reply.
  The continuation is added to the same message.
- Storyteller is now first on the new-chat screen, marked "Best for stories".

### Bug fixes
- Long replies no longer get cut off so easily: the default reply length is now 4096 tokens (was 1024, and
  "thinking" models used part of that for their thoughts).

## [0.1.1] – 2026-11-29

### Performance fixes
- Much faster model downloads: big files now download in 8 pieces at once (like a download manager), with
  automatic retries. Cancelled downloads still resume where they left off.

## [0.1.0] – 2026-11-29 · Stage 1: chat + model manager

### Additions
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
