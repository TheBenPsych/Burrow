---
bump: minor
title: Threads open pages beside the chat, a resizable thread side, and checked game work
---
### Additions
- **Drag to resize the thread side.** The bar between the coordinator chat and an open thread can be dragged to make
  the thread wider or narrower, like Claude. Burrow remembers the width; double-click the bar to reset it.
- **The project check has a new test** built from your Pocket Tavern run: questions asked first, a picture-style
  mockup, pixel art, a page that works when it's played, and steps that each have their own work.

### Changes
- **Pages, code and pictures a thread made open right beside the coordinator chat**, in the same half of the screen,
  instead of moving the thread to the main window. Close the page to go back to the thread.
- **"Ask me 3 questions first" asks all three on one card** before any thread starts. The work starts once you answer,
  with your answers in it.
- **Mockups and games are drawn.** A mockup is now a page that looks like the real screen, not text boxes, and pixel art
  is drawn as real pixels.
- **Pages are played before they count as done.** The page check now presses Start and clicks around for a few seconds.
  A thread with a page that still has errors is sent back to fix it before it can finish, and the same check runs on
  pages in normal chats.

### Bug fixes
- Thread names no longer start with "And" (for example "And build a small browser game").
- A thread no longer plans steps like "Ask 3 questions" or "Split into threads", which only the coordinator does.
- Steps are no longer ticked off together from one written part. Each step needs its own work, and steps with nothing
  done stay open instead of being ticked at the end.
