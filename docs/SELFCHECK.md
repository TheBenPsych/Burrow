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
