---
bump: patch
title: Safety: ready for signed updates, locked build steps
---
### Changes
- **Burrow is ready for signed updates.** Once Burrow's release key is in place, each new installer carries a
  signature and Update now refuses one whose signature doesn't match. Burrow also never installs an older version
  than the one you have.
- The steps that build Burrow on GitHub are pinned to exact versions, so a hijacked build tool can't slip in.
