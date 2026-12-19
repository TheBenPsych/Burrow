---
bump: patch
title: Steadier training finish
---
### Bug fixes
- Training in fast mode could be stopped and started again with the memory saver while it was saving the finished
  look, if saving took a while. Saving no longer counts as a slow step.
