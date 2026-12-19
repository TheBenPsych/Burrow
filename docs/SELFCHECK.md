# Check chat answers (v0.83.1)

A bank of everyday questions a normal person asks, run through Burrow's real chat with the loaded model, so Claude
can judge the answers against how Claude itself would answer, then fix what's wrong.

## The pieces
- `backend/burrow/assets/selfcheck_bank.json`: the questions. Each case has `say` (first message), optional `then`
  (follow-ups: `say` text or `press` = Nth suggested next-step button), `route` (what the code should decide, checked
  in CI), `expect` (rule names from `selfcheck.RULES`), `mention` / `avoid` / `answer` regexes, `good` (what a
  Claude-quality answer looks like, for the judge) and `known` (a route bug tracked in docs/TODO.md).
- `backend/burrow/selfcheck.py`: the runner, the rule checks and the API (`/api/selfcheck`, `/start`, `/stop`).
- Settings → Updates and help → **Check chat answers**: "Check all" or "Quick check" (2 per kind).
- Results in the logs folder (desktop: `C:\Users\<you>\AppData\Local\Burrow\data\logs`):
  `selfcheck-YYYYMMDD-HHMM.jsonl` (one JSON line per case: every turn's reply, steps, searches, pages read, tools,
  pictures, cards, timings and rule results) and `selfcheck-latest.md` (summary).
- CI: `backend/tests/test_v0830_selfcheck.py` checks the bank's shape, the routing of every case (no model), the rules
  on Ben's real failures, and a two-case run with the fake engine.

## How Claude judges a run
1. Read `selfcheck-latest.md` for the rule misses, then the `.jsonl` for the full answers.
2. For each case, compare the final reply with the case's `good` note and with what Claude would answer: correct and
   current facts (check against the run's date and the searches/pages listed), direct answer first, sources for
   anything looked up, the user's own words kept, no hedging or capability denials, right region (US), right length,
   follow-ups that remember the topic, real photos/links (never AI drawings) for real things.
3. Score 1–5 and note the fault class: routing (code decided wrong), search (bad queries, gave up, didn't read),
   prompt (model told the wrong thing), model (small-model limit), or rule false alarm (fix the rule/bank).
4. Log findings in docs/TODO.md, fix routing and prompts, add or tighten cases so the bug stays caught.

## Adding a case
Copy a line in the bank, give it a new `id`, and run `pytest -q backend/tests/test_v0830_selfcheck.py`.

## Retiring cases (v0.90.6)
Ben asked (2026-12-17) to stop re-asking what keeps working and add new scenarios instead. A case that passed every
check in four runs in a row gets `"retired": "<version>"`. A full run skips retired cases and spot-checks 10 of them
(a different 10 each day), so a later break still shows up. CI still checks every case's routing. After each run,
retire what stayed green and add new scenarios for areas the bank doesn't cover yet.

## Check project chats (v0.91.0)

The same idea for projects: `backend/burrow/projectcheck.py` runs the scenarios in
`backend/burrow/assets/projectcheck_bank.json` (Settings → Updates and help → Check project chats).

- Each scenario makes a test project (its description marks it as one). The coordinator gets `say` through the real
  chat. The threads it starts run to the end; a question a thread asks gets the scenario's `answer`. `then` turns go to
  the coordinator afterwards: `"when": "started"` while threads still run (to test changes mid-way), `"done"` after.
- Test chats are `selfcheck` chats: tools that would change something pretend, `goals._draw` draws nothing, no
  pop-ups, and threads skip the plan check. The project, its chats, goals and inbox questions are deleted afterwards
  (or at the next run if Burrow closed mid-run).
- Results: `logs/projectcheck-<time>.jsonl` (per scenario: coordinator turns and tools, every thread's plan, steps,
  wait and work time, words, questions and full text, and the rule results) and `logs/projectcheck-latest.md`.
- Rules (`expect`): `threads` [min, max], `min_words`, `mention` (regex in what the threads wrote), `short` (coordinator
  reply words), `reply_mentions`, `in_order` (a thread waited and was handed the earlier work), `same_names`
  (character names carried into the later thread). Always checked when threads ran: finished (no step-limit stop),
  wrote, plan ticked, no duplicate threads or parts, a done note per thread. `then` rules: `no_new_threads`, `tool`,
  `short`, `answer_from_threads`. `final.mention` checks a mid-way change reached the work.
- Since the Pocket Tavern test (v1.3): `card_questions` (how many questions the coordinator's first card asked),
  `no_thread_first` (no thread before the answers), `page` (each thread's last page is opened, Start pressed and played;
  no script errors), `mockup` (at least two pages: the mockup and the result), `pixel` (a canvas or pixel grid).
  Always checked: `titles_read_right` (no "And ..." titles) and `own_work` (no step ticked with nothing of its own or
  sharing one part with another step).
- How Claude judges: did the coordinator split the work sensibly and stay short, did threads hand over and keep names,
  is the writing good and the right length, how long threads waited vs worked, and how many steps they wasted.

## AI judge (v1.1.0)

After the fixed checks of each case, the chat model grades the first reply from 1 to 5 (helpful, correct, clear,
kind), using the case's `good` line as a hint. It never changes the pass/fail checks. The summary gets an
"AI judge" section with the average and every reply scored 2 or lower; each case line shows "judge N/5". Turn it off
with the setting `selfcheck_judge`. A low judge score with all checks passing is a hint to add a new check.

## Check pictures (v1.1.0)

Settings → Updates and help → Check pictures draws every case in `backend/burrow/assets/picturecheck_bank.json` with
the picture model a new chat would use, then scores it: `scene` and `people` (the chat model looks with its picture
reader, scenecheck.py), `tags` (the picture tagger, tag models only), `face` (face match with the first saved character,
70% to pass). Results: `picturecheck-<time>.jsonl`, `picturecheck-latest.md` and the pictures in
`picturecheck-<time>/` in the logs folder. Compare `s per step` and the pass count between runs; retire cases that
pass four runs in a row and add new ones, as with the chat check.
