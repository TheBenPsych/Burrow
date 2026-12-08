# Notes for Claude

- Owner: Ben (GitHub TheBenPsych). Ben does no coding: give him numbered, click-by-click steps. Claude does all code,
  commits, pushes, merges and releases.
- Target machine: Windows, RTX 3090 24 GB, 32 GB RAM, Docker Desktop + WSL2. Never risk freezing the PC: anything
  that uses VRAM must go through Burrow's fit checks.
- End goal: uncensored story writer + image generator with persistent characters. Ben can't use node graphs.
- See docs/DEVELOPING.md for layout and how to run tests (`pytest -q backend/tests`, `npm run build` in frontend).
- Keep README (beginner install), CHANGELOG, ROADMAP current with every stage.
- docs/DECISIONS.md records every list Ben was shown and his yes/no picks. Add to it whenever Ben answers a
  list, and check it before pitching ideas (never re-pitch a "No" as-is).
- docs/TODO.md is the running to-do list: add every ask Ben makes, mark items Done in vX as they ship, and check it
  before saying a batch is done.
