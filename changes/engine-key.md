---
bump: patch
title: Safety: the chat engines only answer Burrow
---
### Changes
- **The chat engines now ask for a key that only Burrow knows.** Before, a web page open in your browser could have
  talked to the chat model on your PC behind Burrow's back. The key is new every time Burrow starts and is never
  written to a log. Nothing looks or works differently for you.
- **A list of the engines and tools Burrow uses and their licences**: docs/THIRD-PARTY.md.
