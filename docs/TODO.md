# Burrow to-do tracker

Every requested change, fix and test item, with its status. Every thread adds new asks here and ticks them off
(with the version) when they ship. Check this list before calling work done.

Status: ☐ open · ◐ in progress · ☑ done (version)

## Everyday answers (Check chat answers, from v0.83.0)
- ☑ A bank of 119 everyday questions with checkable rules, a one-click "Check chat answers" run that saves results
  to the logs folder, routing checked in CI (v0.83.0)
- ☐ Ben runs the first full check on his PC (Qwen4-35B-A3B); Claude judges the answers and logs the findings here
- Found by Ben's hand tests (fixes in progress in the "Simplify Burrow to chat-first" thread, v0.82.0 / PR 177):
  - ◐ Gave up after one weak search (should retry with new words)
  - ◐ A suggested "search again" button searched the literal word "again"
  - ◐ No sources or dates on looked-up answers
  - ◐ Changed the user's own words (RAV4 roof "bar")
  - ☐ NHS discount suggested to a US user (Burrow has no idea of the user's country)
  - ◐ Hedging instead of answering
  - ☐ "Show me the Eiffel tower" drew AI pictures with story buttons instead of showing real photos
- Found by the CI routing check (v0.83.0, cases marked "known" in the bank):
  - ☐ Simple sums, unit questions, name ideas, rewrites and "what can you do?" still go through the "should I search?"
    step: an extra model call before every reply (math-05, math-08, write-01, write-03, write-06, chat-02)
  - ☐ "Make this sound more professional: …" is offered clip, song and page-job tools (write-03)
  - ☐ Coding questions not spotted: a pasted Python error, "write a batch file", "fix this: <code>"
    (code-02, code-06, code-08), so they miss coding mode's calm settings and self-check
