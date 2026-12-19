---
bump: minor
title: Train looks in the Windows app; talk to type and songs fixed
---
### Additions
- The Windows app can now set up the look trainer for Illustrious, NoobAI, Pony and other SDXL-type models: one
  "Get the trainer" press on the LoRA training page. Before, it only said "Update Burrow", which didn't help.

### Bug fixes
- Talk to type failed on every recording ("Couldn't understand that recording (TypeError)"). It works again.
- Picture to 3D with TRELLIS.2 stopped with "no 3D shape came out": the newer picture engine's workflow has new
  kinds of settings (a colour picker, a list that adds its own settings) that Burrow read one place off.
- The Songs and music download stopped with "isn't on the server any more": its files moved to a new place.
