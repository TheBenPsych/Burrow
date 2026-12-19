---
bump: patch
title: Music asks make music, no blank pages, and suggestions you can use
---
### Bug fixes
- **"Make a calm piano loop" makes music**: it used to write a web page instead (which came out blank). Music asks
  now go to the music tool, and with no music model installed you get a card with a Get it button.
- **Missing models are offered, never faked**: when you ask for a picture, clip, music or a sound effect and the
  model for it isn't installed, a card under the reply offers ones that fit your PC, each with a Get it button
  (nothing downloads until you press it). For pictures it also offers "Try without it" (a simple drawing made with
  code). For clips, music and sound effects the reply says plainly they need the model, instead of making a stand-in.
- **Broken pages are caught**: a page whose code was cut off partway, or that shows nothing but its background, is
  found when it's made, with a Fix it button under the reply.

### Changes
- **Suggestions only for tools you have**: in All tools, a tool whose model isn't installed says "Needs a model
  first" instead of offering an example to ask. Next-step buttons like "Make it move" or "Make a song" only show
  when that model is there.
- **Short answers about speeches, poems and songs**: Burrow quotes a line or two and offers the full text, instead of
  pasting a whole speech (unless you ask for all of it).
- **"What does X do?"** questions get the short-answer budget too.
- Check chat answers: the diamonds question accepts "Y −59" written with a real minus sign, and a question that was
  asked twice is replaced with a new one. New questions check that music asks use the music tool and that pages
  come out whole.
