---
bump: minor
title: Memory slider for models; fit numbers for every graphics card
---
### Additions
- Models → Recommended and Chat models have a "Memory for models" slider. It fills your graphics card first, then adds
  normal RAM. The file lists, fit marks and recommended picks change with it. Burrow keeps its safety margins, so
  even the top of the slider is safe.

### Changes
- Each model size now says how much of it goes in normal RAM and how much RAM your PC has, how much stays on the
  drive, and which graphics card the sums are for. A size that would need more RAM than you have says so.
- The RAM sums use your PC's own RAM, not what happened to be free while you browsed.

### Performance fixes
- Opening a model's sizes no longer makes Burrow lag: Burrow reads only as much of each file as it needs, two at a
  time, and remembers it after a restart (it used to read up to 16 files of up to 48 MB at once).
