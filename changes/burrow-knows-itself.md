---
bump: patch
title: Burrow answers questions about itself
---
### Bug fixes
- **"How does Burrow differ from …?" is about this Burrow**: the answer used to search the web for "Burrow", find a
  different project with the same name and describe that one. Questions that name Burrow now answer from what
  Burrow knows about itself, the web search only looks up the other thing you named, and results about other
  things called Burrow are left out.
- **No citation numbers without a source**: a number like [4] with no matching line in the Sources list is taken
  out of the answer.

### Changes
- Check chat answers: three new questions comparing Burrow with other apps, and a check that every citation has a
  source.
