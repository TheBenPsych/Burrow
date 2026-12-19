---
bump: patch
title: Safety: signed updates and locked build steps
---
### Changes
- **Updates are signed.** Each new Burrow installer carries a signature made with Burrow's own release key, and
  Update now refuses an installer whose signature doesn't match. Burrow also never installs an older version than
  the one you have.
- The steps that build Burrow on GitHub are pinned to exact versions, so a hijacked build tool can't slip in.
