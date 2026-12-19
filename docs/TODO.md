# Burrow running to-do list

Every change Ben asks for goes here first, so nothing is skipped. Each thread checks this file before saying a batch
is done, and marks items as they ship. Status is one of **To do**, **In progress**, or **Done in vX.Y.Z**.

## Round 1 chat-first test findings (2026-12-08)

| Item | Status |
|---|---|
| Swaps took 40–150 s (RAM overcommit with Qwen4 plus parked image model) | Done in v0.81.2 |
| Swap log (logs/swaps.log) to check swap speed on Ben's PC | Done in v0.81.2 (not yet read from Ben's PC) |
| Minecraft mod request hit the texture shortcut | Done in v0.81.2 |
| "Make it move" reply said it can't make clips | Done in v0.81.2 |
| Replies built duplicate pages next to tool cards | Done in v0.81.2 |
| Right-click / Copy button to copy a picture | Done in v0.81.2 |
| Test doc used the literal word NAME | Done in v0.81.2 (doc says Mira) |
| Scenario 5 onward not yet tested | To do (in the new test doc) |

## Smarter replies, batch 1 (all 8, 2026-12-08)

| Item | Status |
|---|---|
| Knows what Burrow can do | Done in v0.82.0 |
| Answer first, no filler | Done in v0.82.0 |
| Asks about blanks like NAME | Done in v0.82.0 |
| Covers every part of a big job | Done in v0.82.0 |
| Checks finished pictures | Done in v0.82.0 |
| Tool results are the truth | Done in v0.82.0 |
| Thinks harder for code, quick for pictures | Done in v0.82.0 |
| Next-step buttons lean to actions | Done in v0.82.0 |
| Screenshot fix: weak web search retries by itself | Done in v0.82.0 |
| Screenshot fix: "search again" re-searches the earlier question | Done in v0.82.0 |
| Screenshot fix: Sources list and dates checked against today (Minecraft roadmap) | Done in v0.82.0 |
| Screenshot fix: rumors marked unconfirmed, official sources first (election search) | Done in v0.82.0 |
| Screenshot fix: RAV4 (face-value words, key question early, no invented prices, model-specific searches) | Done in v0.82.0 |

## Claude-style base prompt (2026-12-08)

| Item | Status |
|---|---|
| Rewrite Burrow's base instructions in the style of Claude's published app prompts | Done in v0.83.0 |
| Scale it to every chat model (small core for small models, more sections when the model and context allow) | Done in v0.83.0 |
| Journeys coupons sample: tell the model the user's country/region (it offered UK-only NHS discounts) | Done in v0.83.0 |
| Journeys coupons sample: no hedged either/or claims; state it or say unsure | Done in v0.83.0 |

## Smarter replies, batch 2 (all 8, 2026-12-08)

| Item | Status |
|---|---|
| 1. Several jobs from one message, run in order as one checklist | Done in v0.83.0 |
| 2. Fix and retry by itself when a job fails, then say what happened | Done in v0.83.0 |
| 3. Long writing goes in a document, short summary in chat | Done in v0.83.0 |
| 4. Heads-up with time estimate before big graphics-card jobs | Done in v0.83.0 |
| 5. Learns from corrections ("it's AWD") | Done in v0.83.0 |
| 6. Understands photos, then searches for what it sees | Done in v0.83.0 |
| 7. Double-checks prices, specs and dates with a quick search | Done in v0.83.0 |
| 8. One question card for vague big asks | Done in v0.83.0 |

## Ben's samples (2026-12-08)

| Item | Status |
|---|---|
| Journeys coupons: first answer gave up after one search (retries cover it) | Done in v0.82.0 |
| Eiffel Tower: "show me" a real thing shows real photos with sources; draws only when asked | Done in v0.83.0 |
| Eiffel Tower: story wording ("In the story") showed in a plain chat | Done in v0.83.0 |
| Eiffel Tower: "Animate" and "Make it move" links merged into one | Done in v0.83.0 |

## Everyday answers test bank (Check chat answers)

| Item | Status |
|---|---|
| 119 everyday questions with rule checks, one-click "Check chat answers" run, results in the logs folder, routing checked in CI | Done in v0.83.1 |
| Routing: "show me what X looks like" didn't look for real photos | Done in v0.83.1 |
| Ben runs the first full check on his PC (473/511 checks passed, 47 min) | Done (2026-12-08) |
| Full check: "show me" drew AI pictures when real photos couldn't be fetched (6 of 8) | Done in v0.83.2 |
| Full check: searches named "NEW queries:" (model copied its instructions) | Done in v0.83.2 |
| Full check: sums, conversions and known explanations searched the web first (10) | Done in v0.83.2 |
| Claude judges every full answer, not just the rule checks | Done (2026-12-08) |
| Full check: unrelated search results (Excel help) read and cited under 24 answers | Done in v0.83.3 |
| Full check: Wikipedia/Wikimedia refused Burrow (403), so real photos always failed | Done in v0.83.3 |
| Full check: "search said 202" failures from back-to-back searches | Done in v0.83.3 |
| Full check: raw "<tool_call>" text as the whole reply (4) | Done in v0.83.3 |
| Full check: "Make it move" suggested under a list of TV deals | Done in v0.83.3 |
| Full check: "write a batch file" saved as a tool instead of answered | Done in v0.83.3 |
| Full check: searches ignored the user's country (UK/Australia passport fees) | Done in v0.83.3 |
| Full check: sources numbered [6] [7] [8] instead of 1, 2, 3 | Done in v0.83.3 |
| Full check: simple how-tos 200-300 words (10) | Done in v0.83.3 (prompt), re-check next run |
| Full check: "pizza near me" asked with option buttons (rule false alarm, fixed in the checker) | Done in v0.83.3 |
| Full check: "steps" rule missed bold numbered steps (checker false alarm) | Done in v0.83.3 |
| Full check: "premium recommended" answer opened with "premium required" (changed the user's word) | Done (fine in the third check) |
| Full check: "What graphics card do I have?" tried to run a command; Burrow already knows the card | Done in v0.83.6 |
| Full check: replies still tell the user to "switch Web to Always", a switch chat-first hides | Done in v0.83.4 |
| Ben runs the full check again on v0.83.3 (447/508, 12 min) | Done (2026-12-08) |
| Second check: news, shopping and local questions got no web search and replied "the search didn't finish" (about 20) | Done in v0.83.4 |
| Second check: "are you sure? check online" searched "are you sure?" | Done in v0.83.4 |
| Second check: answers from the chat's search tool had no Sources, and the check didn't count that search | Done in v0.83.4 |
| Ben runs the full check again on v0.83.4 (490/508, 24 min; search regression fixed) | Done (2026-12-09) |
| Third check: "What graphics card do I have?" got no answer (model tried to run a command) | Done in v0.83.6 |
| Third check: no next-step buttons when the helper numbered its suggestions (2) | Done in v0.83.6 |
| Third check: "complaint email about my internet" searched the web ("internet" = search ask) | Done in v0.83.6 |
| Third check: "Who is the current CEO of OpenAI?" not searched | Done in v0.83.6 |
| Third check: everyday answers over 180 words (9) | Done in v0.83.6 (prompt), re-check next run |
| Third check: "difference between SSD and NVMe / git pull and fetch" searched first (harmless, sources added) | Done in v0.89.1 (well-known questions skip the search) |
| Friend's test: NeoForge mod for Minecraft 26.1.2 got "you mean 1.21.x, right?" and three questions | Done in v0.84.1 |
| Ben: "Show me the texture for a Minecraft grass block" showed grey Commons photos and started a texture job | Done in v0.84.1 |
| Check cases for named versions (NeoForge 26.1.2, Minecraft 26.1) and game "show me" | Done in v0.84.1 |
| Ben: 26.1.2 NeoForge chat got the 26.4 beta starter, asked "which pair are you building against?" and promised a "cleanup thread" | Done in v0.84.1 |
| Ben runs the full check again (v0.88.2: 496/529, 20 min) | Done (2026-12-15) |
| Fifth check: the chat model had only 4K of memory all run (5 errors, 2 follow-ups lost the question) | Done in v0.88.3 (reloads at usual size first; summary shows memory) |
| Fifth check: a turn still 28 tokens too big after one trim | Done in v0.88.3 (second, tighter trim) |
| Fifth check: SVG map drawn under real photos of Utah's parks | Done in v0.88.3 |
| Fifth check: "days until Christmas" fixed to Dec 8; graphics card answer marked too short | Done in v0.88.3 (checker) |
| Ben: design sheet names and pictures too small to see in the chat card | Done in v0.88.3 |
| Find why the chat model was fitted to 4K before the fifth check (RAM was short: 4-5 GB free) | Done (RAM too short to put experts in RAM, so the memory shrank instead) |
| "Pizza near me" answered for a city taken from search results instead of asking | Done in v0.89.1 |
| Ben runs the full check again on v0.88.3 (511/528, 39 min, chat memory 16K) | Done (2026-12-16) |
| Sixth check: replies 38% slower after v0.88.3 (the check's bigger memory moved part of Qwen4 into normal RAM) | Done in v0.89.1 (grows memory only while the model stays on the card; test chats don't count toward speed; the alarm says when the setup changed) |
| Sixth check: everyday answers over 180 words (11) | Done in v0.89.1 (no needless search; sources list not counted; results note keeps it short) |
| Sixth check: oil changes, boiling eggs, SSD vs NVMe, git pull vs fetch and "make it for 8 people" searched the web | Done in v0.89.1 |
| Sixth check: no next-step buttons under two sourced answers | Done in v0.89.1 (helper reads the answer without links, tries twice) |
| Ben: design sheet said "No chat model could be loaded" while the model was loading | Done in v0.89.1 |
| Ben: design sheet title cut off ("design shee") | Done in v0.89.1 |
| Ben: show block designs as a 3D cube from a corner, with how each side looks | Done in v0.89.1 |
| Ben runs the full check again (v0.90.2: 529/536, 26 min, chat memory 16K) | Done (2026-12-17) |
| Seventh check: "Draw this scene from the story" suggested under TV deals and flight prices | Done in v0.90.4 |
| Seventh check: bold-step paragraphs, daily-limit dose answer and the wifi password answer marked wrong | Done in v0.90.4 (checker) |
| Seventh check: "is it bad to sleep with a fan on" ran 235 words | Watch next run (prompt already asks for ~150) |
| Ben runs the full check again (v0.90.4: 525/532, 23 min) | Done (2026-12-17) |
| Eighth check: no next-step button under TV deals and flight prices | Done in v0.90.5 (the reply's own offer, or "Search again", becomes the button) |
| Eighth check: recipe steps inside a page not counted as steps | Done in v0.90.5 (checker) |
| Eighth check: 4 answers 2 to 73 words over the 180-word guide | Watch (3 were within 5 words) |
| Ben runs the full check again (v0.90.5: 529/535, 26 min) | Done (2026-12-17) |
| Ben: stop re-asking cases that keep passing; add new, different scenarios | Done in v0.90.6 (101 retired with 10 spot-checks a run; 38 new: false premises, pushback, picks, plans, explain simply, writing, time, health, money, Burrow, follow-ups, Minecraft) |
| Ninth check: "what about the deluxe one" ran no search and claimed the search found nothing new | Done in v0.90.6 |
| Ben runs the check on v0.90.6 (new scenarios: 299/327, 18 min) | Done (2026-12-17) |
| Tenth check: 14 needless web searches (riddles, plans, recipes, captions, rewrites, rules of thumb, date sums) | Done in v0.90.8 |
| Tenth check: caved to "No, it's Sydney" | Done in v0.90.8 (check-first note on pushback) |
| Tenth check: "make me a weekly meal plan" started a big goal | Done in v0.90.8 |
| Tenth check: "let me search again" with no search; kid explanation 416 words; picks 225-234 words | Done in v0.90.8 (prompt) |
| Ben runs the check on v0.90.8 | Done (v0.91.0, 328/339) |
| Test project chats (coordinator and threads) the way Check chat answers tests chats (Ben, 2026-12-18) | Done in v0.91.0 (Check project chats) |
| Ben runs Check project chats; Claude judges it and tunes how the coordinator and threads write | Done (first run 2026-12-18, 16/24) |
| First project check: coordinator wrote the story, guide and scene itself and said "Starting a thread" without one (3 of 4 work asks) | Done in v0.91.1 (thread rules, light tools, nudge, Burrow starts it) |
| First project check: a change to the work didn't reach a thread (message_thread) | Done in v0.91.1 |
| First project check: a thread stopped with "Failed to parse tool call arguments" (2,000-word write_document) | Done in v0.91.1 |
| First project check: thread plans ended at 1/6 and 1/7 though all parts were written | Done in v0.91.1 |
| First project check: "can't use Burrow's tools" shown after tools worked | Done in v0.91.1 |
| Eleventh chat check (v0.91.0, 328/339): 6 answers 182-260 words | Done in v0.91.1 (word budget note) |
| Eleventh chat check: searched for a rewrite and a time zone sum; "what about the deluxe one" lost the brand | Done in v0.91.1 |
| Eleventh chat check: 3 day trip plan not day by day; "I'm not finding" counted as a miss (checker) | Done in v0.91.1 |
| Ben runs Check project chats and Check chat answers again on v0.91.1 | Done (2026-12-18: project 41/48, chat 332/339) |
| Second project check: story timed out after a "Loading model" 503 and "Lost the connection" (engine restarted mid-turn) | Done in v0.91.2 (wait and carry on; no engine refresh while work waits) |
| Second project check: chapters waiting behind a stopped chapter held the run for 20 minutes | Done in v0.91.2 |
| Second project check: message_thread not counted when the step showed the AI's own words | Done in v0.91.2 |
| Twelfth chat check: how-tos lost numbered steps under the word budget; 3 answers 181-193 words | Done in v0.91.2 |
| Twelfth chat check: "narrow it down" search lost "4K"; "both weigh exactly one pound" counted as a miss | Done in v0.91.2 |
| Make new test questions as well (Ben, 2026-12-18) | Done in v0.91.2 (42 retired, 34 new chat cases, 3 new project scenarios) |
| Look for further things to improve after the checks (Ben, 2026-12-18) | Done in v0.91.3 (split scopes, handoff, coordinator search skip, plan ticks, quick-sum memory, page typo false alarm) |
| Run project threads side by side on the engine's two lanes (party games waited 61 s for the food list) (Ben: "Yes do that idea", 2026-12-18) | Done in v0.91.4 |
| Ben runs both checks again on v0.91.3 (project 77/81, chat 282/294; two-at-once not in this run) | Done (2026-12-18) |
| Third project check: "facts, then a story" started only the facts thread | Done in v0.96.1 |
| Third project check: one packing list "grouped by person" split into 5 threads | Done in v0.96.1 |
| Thirteenth chat check: 6 needless searches, 5 long answers (bored chat built a 1,625-word page), vague follow-up only asked | Done in v0.96.1 |
| Ben runs both checks again on v0.96.1 (watch "waited" times: two threads at once is new since v0.91.4) | Done (run on v0.96.0) |
| Fourth project check: threads still took turns (second lane switched off for good after one failed start) | Done in v1.0.1 |
| Fourth project check: doubled headings (hamster), a 4th "Booklet Assembly" thread, wrong "quickest" answer | Done in v1.0.1 |
| Fourteenth chat check: "Can you make pictures?" drew a picture; "What can you help with?" searched; laptop got PC numbers | Done in v1.0.1 |
| Fifth runs on v0.96.2: project 81/81, chat 288/293 (left: burrow-02 search, 4 slightly long answers; covered in v1.0.1) | Done |
| Sixth runs on v1.0.0: project 80/81, chat 282/291 (recipe false repeat and burrow-02 already fixed in v1.0.1) | Done |
| Fifteenth chat check: whole Gettysburg Address pasted, "Y −59" not matched, mc-06 asked the same as mc-01 | Done in 2026-12-19 |
| Ben's test: "Make a calm piano loop" wrote a blank web page (no music tool, no music model offer) | Done in 2026-12-19 |
| Ben: suggestions (All tools Ask examples, next-step buttons) only when the model is installed | Done in 2026-12-19 |
| Ben: offer a missing model in chat (fits the PC, no download without OK); else try its own way, or say it can't | Done in 2026-12-19 |
| Ben runs both checks again on 2026-12-19 (the summary's "Threads:" line says if two ran at once) | To do |
| Ben: a quick way to press yes on update cards (the autopilot's better picture model card had only "Not now") | Done in v1.2.3 |
| Ben: "How does Burrow differ from Atomic Chat?" described another project called Burrow, and left a "[4]" with no source | Done in v1.2.3 |
| Ben's six-part chat test (v1.3.0): made Word doc and game picker page not found anywhere (now in Library, Files in this chat) | Done in v1.3.1 |
| Ben: "a better way to display everything generated with documents or artifacts in a chat output" ("Made in this reply" strip) | Done in v1.3.1 |
| Six-part test: Word card overlapped, Thought process showed page code, stale plan card + "Search again" chip, picture lost "pixel style" | Done in v1.3.1 |
| One good picture per ask instead of 4 (Ben) | Research thread |
| Routing: sums, unit questions, name ideas, rewrites and "what can you do?" go through the "should I search?" step (extra model call) | Done in v0.83.1 |
| Routing: "make this sound more professional: …" is offered clip, song and page-job tools | Done in v0.83.1 |
| Routing: coding questions not spotted (pasted Python error, "write a batch file", "fix this: <code>") | Done in v0.83.1 |

## Test models (2026-12-09)

| Item | Status |
|---|---|
| Test several installed models with ready-made prompts, side by side with key stats (speed, first word, load time, card and PC memory, context) | Done in v0.84.0 |
| Coding prompts graded for real: the code runs against hidden tests in the sandbox | Done in v0.84.0 |
| Everyday questions from Check chat answers as an optional suite through the real chat | Done in v0.84.0 |
| Ben runs Test models on his installed models and sends the summary | To do |

## Testing

| Item | Status |
|---|---|
| Remake the test document for v0.81.2 onward (after batch 2 ships) | To do |

## From other threads

| Item | Status |
|---|---|
| Right-click spelling suggestions (thread "Add spelling fixes on right-click") | Done in v0.81.4 |
| Model picks on Models → Get chat models, truer sizes before download (thread "Find an uncensored Qwen4 that fits") | Done in v0.81.3 |
| Two kinds of picks: fits on the card, and card + RAM; star = best quality that fits; "Uses RAM" badge | Done in v0.83.5 |
| No look-alike rows in a model's file list; real sizes for every file | Done in v0.83.5 |
| Civitai search (Models and LoRAs) failing with "error 400 browsingLevel"; readable Civitai error box (thread "Fix Civitai search error on image models") | Done in v0.84.1 |
| "What's new" notes: garbled arrow (â†’) and lines breaking mid-sentence | Done in v0.84.1 |
| Plain steps for models that need a Hugging Face sign-in; Download greyed out without a token | Done in v0.85.0 |
| An easy-to-find list of a chat's suggested story facts (thread "Show a chat's suggested story facts") | Done in v0.85.1 |
| Story facts in normal chats too (outside projects), kept with that chat | Done in v0.85.1 |
| Burrow's chat should answer "where do I find X?" about its own features | Done in v0.85.1 (story tools, notes, settings, export; more entries in selfhelp.py as needed) |
| Model menu cut off at the top in project chats (thread "Fix cut-off model menu in projects") | Done in v0.85.2 |
| Picks, labels and estimates always from the user's own hardware, never Ben's (friend's 4080 report) | Done in v0.83.8 |
| Where Models and Recommended setups live (now name menu → All tools; Settings move never built): Ben to pick | To do |
| Updater: no "missing files" message mid-update | Done in v0.81.1 |
| Model-load error box readable: one-line reason, scrollable copyable details (thread "Fix model load errors") | Done in v0.83.7 |
| Don't offer models the chat engine can't run (Strata builds); show the reason | Done in v0.83.7 |
| False "chat is too long" on a short chat; same message saved twice | Done in v0.83.7 |

## Pixel Designer (2026-12-09)

| Item | Status |
|---|---|
| Minecraft designer that uses the chat model and the picture model together | Done in v0.87.0 |
| Also makes 3D buildings and 3D assets | Done in v0.87.0 |
| Check there's enough memory (graphics card and RAM) to run both | Done in v0.87.0 |
| Pixel-art model picks sized to the user's own PC | Done in v0.87.0 |
| "What could my Minecraft item look like" gave realistic pictures with hands; should be design sheets (any chat model, e.g. Ternary Bonsai + Z-Image) | Done in v0.87.0 |
| Ben tests the Pixel Designer on his PC | To do |

## Image model downloads (Ben and a friend, 2026-12-09)

| Item | Status |
|---|---|
| Recommended image setups: let us get the normal (full) version, not only Turbo / the quick version | Done in v0.88.0 (full Z-Image and its INT8 copy next to Turbo) |
| Hugging Face image repos failing with "No .safetensors model files here" (GGUF repos) | Done in v0.88.0 (GGUF image models supported) |
| Diffusers-folder repos: hide or clearly mark ones Burrow can't run, working ones first | Done in v0.88.0 (marked with the reason, sorted last, one-file copy button) |
| Fit labels on image files from the user's own card | Done in v0.88.0 |
| Check a GGUF image model draws on a real graphics card | To do (Ben: try Z-Image Turbo GGUF Q8_0) |

## GitHub Actions minutes (2026-12-10)

| Item | Status |
|---|---|
| Cut GitHub Actions minutes without losing the safety checks | Done in v0.88.1 (docs-only skip, cancel older runs, caching, time limits) |
| Steps for Ben to set a $0 Actions budget so GitHub can never charge | Done in v0.88.1 (sent in the thread) |
| Clear old Actions storage and keep it small (storage alert 2026-12-10) | Done 2026-12-10 (285 old installer copies deleted, 1-day keep on PRs only) |
| Ben: check which repo used the minutes (Burrow is public, so its runs are free) | To do (Ben) |

## Image to 3D tool (Ben, 2026-12-15) — planned, not built

Plan: [plans/image-to-3d.md](plans/image-to-3d.md).

| Item | Status |
|---|---|
| Keep the design open for 3D models as an installable model kind (older Burrows skip unknown model kinds in the recommended list) | Done in v0.88.2 |
| Picture to 3D with a choice of installable 3D models (TRELLIS.2 default, Pixal3D, Hunyuan3D), "3D" filter on the Models page | To do (planned, waits for Ben's go) |
| Preview the 3D model in Burrow | To do (planned; the Figure tool already previews its GLB) |
| Export STL and 3MF for a 3D printer | To do (planned; STL exists, 3MF not yet) |
| Ben tests picture to 3D on his graphics card | To do (after it's built) |

## Manga Colorizer (Ben, 2026-12-15; build asked 2026-12-16)

Plan: docs/plans/manga-colorizer.md.

| Item | Status |
|---|---|
| Color black-and-white manga pages: one page or a whole chapter folder | Done in v0.90.0 (also .zip/.cbz) |
| Keep line art and text clean (keep the original page's lines, take only color from the model) | Done in v0.90.0 |
| Reference pictures so each character keeps the same hair, eye and outfit colors on every page | Done in v0.90.0 (pictures or saved characters) |
| Before/after preview | Done in v0.90.0 (slider, page 1 first) |
| Runs on installable image models (FLUX.2 Klein + colorize LoRA, two sizes by graphics card) | Done in v0.90.0 (SDXL ControlNet route for very small cards: later) |
| Keep today's code flexible for it (blockers listed in the plan) | Done 2026-12-15 (checked, nothing blocks it) |
| Ben tries the Manga Colorizer on his PC (a few pages, with and without a reference) | To do (Ben) |

## Still open from earlier plans

| Item | Status |
|---|---|
| Chat tools for the rest of the pages (Studio, AV, Minecraft, Apps, Helpers) | Done in v0.100.0 |
| One Library page | Done in v0.100.0 |
| Follow-ups act on the last card | Done in v0.100.0 ("again but darker" redoes the last job) |

## More descriptive answers and thinking, like Claude (batch 16, 2026-12-16)

| Item | Status |
|---|---|
| Show Ben an idea batch on making recommendations and thinking more descriptive | Done (batch 16 on the idea picker) |
| 1. Choice cards that explain themselves | Done in v0.89.0 |
| 2. A clear pick, with reasons | Done in v0.89.0 |
| 3. Says what it checked and what's a guess | Done in v0.89.0 |
| 4. Thinking you can read | Done in v0.89.0 |
| 5. Better thinking habits | Done in v0.89.0 |
| 6. Progress lines that say why | Done in v0.89.0 |
| 7. Explains the why on plans and fixes | Done in v0.89.0 |
| 8. One offer at the end, not a list of questions | Done in v0.89.0 |
| Check batch 16 on Ben's PC (next "Check chat answers" run: thinking length, "Checked:" lines, choice cards) | To do |
| Ben's test: "Open Minecraft" for a mod plan opened the packs page (confusing) | Done in v0.90.1 |
| Ben's test: thinking summary showed "Keep formatting light" instead of the decision | Done in v0.90.1 |
| Ben's test: choice card plus a second row of text buttons, "Great pick" opener, list of 3 questions at the end | Done in v0.90.1 |
| Ben's test: "let me search again" written mid-reply, then "check the website yourself" | Done in v0.90.1 |
| Trash for deleted chats: kept 24 hours, restore or delete for good (Ben's idea) | Done in v0.90.1 |
| Ben's test: logo "3 concepts" picture drew only the first logo, the other 2 panels empty (chat deleted; need the Code view next time) | To do |

## Bug hunt (Ben, 2026-12-17: "see what gaps we have or issues with bugs or code")

How it was checked: every page and every tab opened in a test browser (both UI styles), every web route called with
empty and wrong inputs, the whole test suite, the UI build, and a read of the newest code (Trash, Manga Colorizer).

| Item | Status |
|---|---|
| Tabs on nine tool pages jumped to the home page (address written without the slash) | Done in v0.90.2 |
| "Get it" did nothing for Manga Colorizer, picture editor, music, talking clips, figures, 3D from photos | Done in v0.90.2 |
| A late settings save could pull a chat out of the Trash, or put a restored one back in | Done in v0.90.2 |
| Artifacts page listed pages from chats in the Trash | Done in v0.90.2 |
| Deleting a project with its chats left their uploaded files on the drive | Done in v0.90.2 (they go when the chats leave the Trash) |
| 3D print "fix" showed "Internal Server Error" for an unreadable file | Done in v0.90.2 |
| Deleting a project together with its chats: chats go to the Trash for 24 hours (Ben: yes, 2026-12-17) | Done in v0.90.2 |
| A click-through browser check of every page and tab on every GitHub change (Ben: "Go for it", 2026-12-17) | Done 2026-12-17 (backend/tests/ui_clickthrough.py, a step in the GitHub checks; catches the tab bug, not the "Get it" one, which the v0.90.2 tests cover) |
| Tests replace the download step, so "does the button really start a download" was never checked; add real-start tests for the other buttons | To do |
| Health check "Take it off the list" also drops models when a whole models drive is unplugged | Done in v0.97.0 |
| The job list for Audio and video grows for as long as Burrow stays open (small memory creep) | Done in v0.97.0 |
| Chat.tsx (1,900 lines) and main.py (4,000 lines) are hard to change safely; split them over time | To do |
| Nothing has run on a real graphics card in these checks (cloud has none): Manga Colorizer, Pixel Designer, GGUF picture models, Test models still wait on Ben's PC | To do (Ben) |

## False "ran out of context room" error (a Burrow user via Ben, 2026-12-17)

| Item | Status |
|---|---|
| A reply comes through but Burrow still shows a false "ran out of context room" error (engine's "Context size has been exceeded." when its shared memory was briefly full) | Done in v0.90.7 (cleared and tried again quietly) |
| The same engine error part-way through a reply was skipped | Done in v0.90.7 (reply kept, Continue offered) |
| Continue on a long chat stopped with "didn't fit" instead of trimming | Done in v0.90.7 |
| Ask for a screenshot next time it happens, to check it's gone | To do (Ben's friend) |

## Faster start to Qwen4 (Ben, 2026-12-17: "From launching Burrow to Qwen 4 starting was around 30s. Can that be improved?")

Ben's log: the engine took 24.4 s, 21.5 s of it reading the 19 GB model (about 0.9 GB/s, 1 MB pieces through the
Windows file cache).

| Item | Status |
|---|---|
| Read models straight from the drive in 64 MB pieces (engine "dio" mode), cached read after preloading, fall back on failure | Done in v0.90.3 |
| Remember the engine's switch list instead of starting the engine to ask on every open | Done in v0.90.3 |
| Start loading 0.75 s sooner after opening; health check waits for the load | Done in v0.90.3 |
| Image model first start (Ben, 2026-12-17: "Are we also able to improve image model load time?"): start the picture engine in the background after the chat model is ready, when there's room | Done in v0.90.3 |
| Preload as much of the last picture model as fits in spare RAM (was all or nothing) | Done in v0.90.3 |
| "Starting the image engine" message shows the measured time on this PC | Done in v0.90.3 |
| Picture model load itself (20-40 s for Z-Image bf16 + text reader, ~20 GB from the drive) not changed yet | To do (idea: smaller fp8 text reader) |
| Check the new load times on Ben's PC (the number next to "Ready", and the first picture) | Checked 2026-12-18: the direct read took 44 s (slower) |
| Ben's model menu (2026-12-18 screenshot): "loads in 32 s" and "Tight fit" on Qwen4. Time each read way per model and keep the faster; menu shows the last 3 loads; running model shows "Fits" | Done in v0.91.5 |
| Check the next two Qwen4 loads after v0.91.5 (the second one tries the direct read once, then the faster way sticks) | Superseded by v0.96.2 check below |
| Ben's menu 2026-12-18 showed "loads in 78 s": log had 75 s because the v0.95 picture engine update downloaded and unpacked during the Qwen4 load. Update now waits for the chat model; loads during Burrow's own disk work aren't timed; read timings reset | Done in v0.96.2 |
| Check the next three Qwen4 loads after v0.96.2 (the second tries the direct read once) | To do (Ben) |

## Ideas from ChatGPT and Gemini (batch 17, 2026-12-18)

| Item | Status |
|---|---|
| Deep dig into GPT-6.3 Astra and Gemini 4 Neon, show Ben an idea batch | Done (batch 17 on the idea picker) |
| Build Ben's Yes picks from batch 17 (all 16 Yes; Ben said build 2026-12-18) | In progress (E1 v0.96.0) |
| 17.8 Keep at it with a time limit | Done in v0.96.0 |
| 17.9 Tell a running job more | Done in v0.96.0 |
| 17.11 Long jobs don't re-read | Done in v0.96.0 |
| 17.12 Proof for "done" | Done in v0.96.0 |
| 17.14 Rules for each kind of action | Done in v0.96.0 |
| 17.1 Sees and hears videos (watch.py timeline) | Done in v0.96.0 |
| 17.2 Ask about any video in chat (time buttons, look closer) | Done in v0.96.0 |
| 17.3 Clips check themselves (clipcheck.py) | Done in v0.96.0 |
| 17.4 Shot list before a longer clip | Done in v0.96.0 |
| 17.5 Pages checked at phone and PC size (pagecheck.py) | Done in v0.96.0 |
| 17.7 3D parts that fit + measured drawing (meshkit.fit_report, drawing_svg) | Done in v0.96.0 |
| 17.6 Three looks before a page (chatfirst._three_looks, "looks" card) | Done in v0.97.0 |
| 17.10 Take over the browser (browse take / take/act / hand-back) | Done in v0.97.0 |
| 17.13 Research weighs both sides (websearch.both_sides) | Done in v0.97.0 |
| 17.15 Forgotten subscriptions (subs.py, bank statement .csv) | Done in v0.97.0 |
| 17.16 One question across your things (askall.py, search box) | Done in v0.97.0 |
| Show Ben a batch of deeper mechanics | Done (batch 18 on the idea picker) |
| Batch 18 picks: 13 Yes, No to "learns your picture taste" | Done (logged) |
| 18.6 Tool calls that never break | Done in v0.92.0 |
| 18.8 Jobs survive a crash or a close | Done in v0.92.0 |
| 18.7 Exact memory use for pictures and clips | Done in v0.92.0 |
| 18.9 Chat engine 1.0 (Burrow's engine b12973 is already newer than 1.0): test run before keeping a new engine, roll back, expert cache | Done in v0.92.0 |
| 18.1 Face match score on every picture | Done in v0.93.0 (pictures; clip frames still to do) |
| 18.1 Face match on clip frames too | Done in v0.96.0 (clip self-check) |
| 18.2 LoRA strength tuned per character | Done in v0.93.0 |
| 18.3 A look that gets better with use | Done in v0.93.0 |
| 18.4 Stops asking what you always answer the same | Done in v0.94.0 |
| 18.14 Best model for each job from your own tests | Done in v0.94.0 (coding and writing switch; quick questions shown only) |
| 18.10 Spark Attention (newer picture engine 0.49.2, trial + roll-back; timed, kept only if 10% faster) | Done in v0.95.0 |
| 18.11 ACE Music V1 Flash (songs to 10 minutes) | Done in v0.95.0 |
| 18.12 BEN3 cut-outs: blocked. Only a PyTorch file (no ONNX copy like the cut-out tool uses), it needs a newer transformers in the picture engine and a community add-on. Revisit when an ONNX copy or a ComfyUI built-in node appears | Blocked |
| 18.13 Unlimited-SVG: blocked. Its makers support only Linux (vLLM or remote code), so it can't run in the Windows app | Blocked |
| Ben checks on his PC: the Carry on card after closing Burrow mid-picture, and a Qwen4 load still works | To do (Ben) |
| Ben checks on his PC: face match line under a character picture, Train look shows tuned strengths | To do (Ben) |

## Version 1 makeover (Ben, 2026-12-18: "massive overhaul to the look and feel of Burrow and its logo and potentially even a better name")

| Item | Status |
|---|---|
| Batch 19: pick a name (or keep Burrow) | Done: Ben kept Burrow (2026-12-18) |
| Batch 21: logo ideas for Burrow | Done: Ben liked the spiral (10) |
| Batch 22: spiral logo routes | Done: favourites 1, 2, 8 |
| Batch 23: polished spirals | Done: Ben chose batch 22 #1, the basic spiral (final logo) |
| Batch 24: redesign directions | Done: looks 1, 5, 6 |
| No yellow-orange theme or logo colour (Ben) | Done in v1.0.0 (neutral charcoal, Teal lagoon + 5 other accents) |
| Build: new spiral logo and icons (with the redesign, so colours match) | Done in v1.0.0 |
| Batch 26: cleaner look, navigation, settings areas | Done: picks logged; Ben chose build both looks with a switch |
| Navigation and every settings area redesign (Ben) | Done in v1.0.0 (sidebar, folders, All tools drawer, Ctrl+B, Settings window, 8 areas with More) |
| Build: redesign, both Solid and Glass with a switch (Ben) | Done in v1.0.0 |
| Glass as the default look (Ben) | Done in v1.0.0 |
| Projects like Claude: sidebar list of projects, click opens coordinator left + all threads with status right (Ben) | Done in v1.0.0 |
| Project icon colours, simple New project box, coordinator welcome with suggestions, Projects page like Claude (Ben) | Done in v1.0.0 |
| Project Context tab like Claude: instructions, pinned, all files, storage (Ben) | Done in v1.0.0 |
| Ben checks v1.0.0 on his PC: both looks, colours, folders, Settings window | To do (Ben) |
| Double focus box on text boxes and model menu (Ben, v1.0.0 check) | Done in v1.0.2 |
| Taskbar icon still showed the old logo (Ben) | Done in v1.0.2 |
| Logo with no background; drop the centre dot (Ben) | Done in v1.0.2 |
| Update now box opened behind the Settings window (Ben) | Done in v1.0.3 |
| All tools Ask buttons did nothing; click-through check for them (Ben) | Done in v1.0.3 |
| Download button text ran outside the hint box on Pictures (Ben) | Done in v1.0.3 |
| Logo line thickness the same everywhere, matching the in-app logo (Ben) | Done in v1.1.1 |

## More things to fix or add (Ben, 2026-12-18: "Find more things we need to fix or add")

| Item | Status |
|---|---|
| Bug sweep: every server route called (no crashes found) | Done 2026-12-18 |
| Unplugged models drive, Audio and video job list, card statements with plus amounts | Done in v0.97.0 |
| Batch 20 picks: Yes to 9, No to 8 (Try it buttons) | Done (logged) |
| 20.1 Change a picture with one sentence (Ideogram 4.6 Dev) | Done in v0.98.0 |
| 20.2 Sharper cut-outs (BiRefNet v2) | Done in v0.98.0 |
| 20.3 Clips up to 20 s from one picture (FastPAN2, test clip first) | Done in v0.99.0 |
| 20.4 Picture to 3D tool with a detail pass (Direct3D-V3) | Done in v0.99.0 |
| 20.5 New model alerts (weekly Inbox card) | Done in v0.100.0 |
| 20.6 Faster first picture (fp8 text reader, kept only if pictures match) | Done in v0.98.0 |
| 20.7 Chat-first leftovers (chat tools for other pages, one Library, follow-ups act on last card) | Done in v0.100.0 |
| 20.9 Every Get it button really starts (GitHub check) | Done in v0.98.0 |
| 20.10 Split Chat.tsx and main.py | Done in v0.98.0 |


## Methods check-up (Ben, 2026-12-18: "check how we are using Burrow ... if there are better methods")

| Item | Status |
|---|---|
| In-depth research report (https://claude.ai/artifact/6pjZAZVmvX2LUvBmthrc6r) | Done 2026-12-18 |
| Repeat the check-up regularly (Ben: "keep this level of research in mind ... as a check in") | Done: scheduled task, 1st and 15th of each month |
| Picture engine: CUDA 13 package on RTX cards, timed, rolls back if slower | Done in v1.0.5 |
| Faster replies (MTP) retried after a few days, draft length 2 | Done in v1.0.5 |
| Show why threads take turns (second lane off) | Done in v1.0.5 |
| Small jobs on the chat model's second lane | Done in v1.0.5 |
| 8-bit chat memory for expert models (Qwen4) | Done in v1.0.5 |
| INT8 picture picks on PCs with 32 GB RAM or less | Done in v1.0.5 |
| Read Ben's logs after v1.0.5: picture s/it, MTP flags, lanes, swap times | To do |
| 11 new method ideas on the idea picker (batch 27) | Done: Ben picked Yes to all 11 |
| 27.1 Picture check test bank | Done in v1.1.0 |
| 27.2 Reference pictures for story pictures (Yes since 2026-12-04) | Done in v1.1.2 |
| 27.3 Scene check with the chat model's eyes | Done in v1.1.0 |
| 27.4 Train looks for Z-Image (built with Musubi Tuner, which runs like the SDXL trainer) | Done in v1.1.2 |
| 27.5 Look bank offers training at 15 good pictures | Done in v1.1.2 |
| 27.6 Instant-pictures story setup (story paused: build as an option, test later) | Done in v1.2.1 |
| 27.7 Clips with sound and connected shots (LTX-2.5, asks before download) | Done in v1.2.1 |
| 27.8 Character voices with moods (read aloud only) | Done in v1.2.1 |
| 27.9 AI judge in Check chat answers | Done in v1.1.0 |
| 27.10 Planner and writer blind test (story paused: test only) | Done in v1.2.1 |
| 27.11 Try Anima Turbo (asks before download) | Done in v1.2.1 |
| Recommended setups shown inside Get models (Models page), easy to navigate, pretty and modern (Ben, 2026-12-18) | Done in v1.2.0 |
| Models page shows every kind of model Burrow can use (video, voices, music, picture tools, 3D, helpers) | Done in v1.2.0 |
| Models page uses the whole window on big screens | Done in v1.2.0 |
| Ben to check the new Models page on his PC | To do (Ben) |
| Chat models: fold "Recommended for your PC" and remember it through updates (Ben, 2026-12-19) | Done (release train) |
| Test on Ben's PC: Z-Image trainer setup + one training run (untested on a GPU) | To do |
| Test on Ben's PC: one LTX-2.5 clip with sound and the Anima Turbo side-by-side (untested on a GPU) | To do |


## Results in the chat (Ben, 2026-12-18)

| Item | Status |
|---|---|
| Show what tools make (textures, blocks, logos, icons, sounds, 3D) inside the chat, page only as an extra | Done in v1.1.3 |
| "Make a minecraft grass block" made a flat, basic square: make proper blocks (all faces, real texture) | Done in v1.1.3 |
| Ask for changes to a design from the chat | Done in v1.1.3 |
| Ben to re-test "Make a minecraft grass block" on his PC | To do |


## All-in-one check-up (2026-12-18)

Ben asked for a deep check of what Burrow is missing or has out of date as an all-in-one AI. Report:
https://claude.ai/artifact/BXjZiyCGhLEg48bWX85uFT (batches A to E, built only after Ben says which).

| Item | Status |
| --- | --- |
| Deep research and findings document | Done (2026-12-18) |
| Batch A: chat engines ask for a private key (the engine log warned "no API key is set and CORS allows all origins") | Done (engine key release, after v1.2.1) |
| Batch A: licences list (docs/THIRD-PARTY.md) | Done (engine key release, after v1.2.1) |
| Batch A: address check in Burrow's own guard | Already there since v0.8.1 (guard.host_ok); the report was corrected |
| Batch A: check Ben's llama-server.log after the engine key release: the "no API key" warning must be gone | Done: gone on v1.3.0 (proof round, 2026-12-19) |
| Batch A: signed updates (backend/burrow/signed.py, tools/sign_release.py, Sign step in release-build.yml), never installs an older version, build steps pinned to exact commits | Done (signed updates release, after v1.3.0) |
| Batch A: Ben made the release key on his PC and added the secret BURROW_RELEASE_KEY; public half is in signed.RELEASE_KEY | Done (2026-12-19) |
| Batch A: check the first release after this one has Burrow-Setup.exe.sig (the Sign step warns if the secret does not match) | To do |
| Batch A: after a signed release installs fine on a real PC, set signed.REQUIRED = True | To do |
| Batch A: chat template check, sandbox network test, licence on each model card | To do |
| Batch B: prove what exists (whole Burrow check on the card, job logs for pictures/clips/voices/training, picture engine still on the slow package, reuse log, harder test banks) | To do (waits for Ben's go) |
| Batch B: picture engine stayed on the slow package (it waited for a timed picture that never came); report line says which engine and why | Done (fast picture engine release, after 2026-12-19) |
| Batch C: modernise the core (reference-edit characters, smaller Qwen4 test, no-swap story setup, writer blind test, newer search model and re-ranker, structured story memory, Parakeet, strict tool calls, MCP July 2026, llama.cpp 1.2 trial) | To do (ideas go to the picker) |
| Batch D: new things (paint-to-fix, find pictures by description, talking characters, extend a clip, lore library, chat to skill, picture to 3D) | To do (ideas go to the picker) |
| Batch E: bigger decisions (installer signature, away-from-home access, help outside Burrow, split big files, fewer pages) | To do (Ben to decide) |
| Hands-on tour of every page on Ben's PC with one real job each | In progress (proof round thread, 2026-12-19; Ben picked the 67 GB test set) |
| Proof round: picture engine on CUDA 13 on Ben's PC | Done: cu130 running on v1.3.0 after one restart (on trial until a picture) |
| Proof round: Windows app couldn't set up the SDXL look trainer (only Docker had sd-scripts) | Done (release train, proof-round-fixes) |
| Proof round: talk to type failed on every recording (faster-whisper + PyAV 17+ TypeError) | Done (release train, proof-round-fixes) |
| Proof round: TRELLIS.2 picture to 3D failed on picture engine 0.49 (new widget kinds read one place off) | Done (release train, proof-round-fixes) |
| Proof round: Songs and music download 404 (repo renamed to Comfy-Org/ACE-Step-1.5) | Done (release train, proof-round-fixes) |
| Thread shows its own reply (plan, questions) in its chat (Ben's mod test) | Done in v1.1.4 |
| Clicking a thread opens it in the same right half, not a new page | Done in v1.1.4 |
| Coordinator card pick starts the waiting thread plan; plan no longer becomes a document | Done in v1.1.4 |

## Faster updates and releases (Ben, 2026-12-19)

| Item | Status |
| --- | --- |
| Release train: fixes merge without a version number, one release bundles what is waiting | Done (first train release after v1.2.0) |
| Faster checks: tests on every core, quick Windows check on fixes, full Windows build once per release | Done (first train release after v1.2.0) |
| Thread artifacts open beside the coordinator chat, not in the main window (Pocket Tavern test) | Done (release train) |
| Drag the divider to resize the thread side, like Claude | Done (release train) |
| "Ask me N questions first": all on one card, no thread before answers; titles without "And" | Done (release train) |
| Steps need their own work; no "ask questions"/"split into threads" steps in a thread | Done (release train) |
| Mockups as pages, pixel art drawn, page check plays the game before a thread can finish | Done (release train) |
| Project check scenario questions-then-game (titles, all questions, own work, page works, mockup, pixel art) | Done (release train) |

## One long chat (Ben, 2026-12-19)

| Item | Status |
| --- | --- |
| Continued chats (Continue in a new chat, Next chapter) show as one long chat; the AI works from the summary only | Done in v1.4.0 |

## One good picture (Ben, 2026-12-19)

| Item | Status |
| --- | --- |
| Pictures: make one good picture per ask, no extra versions or automatic redraws (switches bring them back) | Done (release train) |
| Ben to check picture speed on his PC | To do (Ben) |

## Memory numbers on other PCs (Ben, 2026-12-19)

| Item | Status |
| --- | --- |
| File list: RAM part, PC's RAM, drive part and which card the sums are for (friend's RTX 4080 16 GB, 32 GB RAM) | Done (release train) |
| RAM sums use the PC's RAM, not what's free while browsing | Done (release train) |
| Lag while browsing and downloading: lighter Hugging Face size checks | Done (release train) |
| One memory slider (card first, then normal RAM) that the lists and picks follow | Done (release train) |
| Friend to check the numbers and lag on his PC | To do (Ben's friend) |

## Windows test fix (2026-12-19)

| Item | Status |
| --- | --- |
| Windows CI: fast-mode training test failed because the second start came before the first run's clean-up ended | Done (release train) |
