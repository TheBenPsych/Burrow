---
bump: patch
title: Recommended setups start downloading straight away
---
### Bug fixes
- **Installing a recommended setup took minutes to start**, and meanwhile the Models pages stopped loading. Burrow
  was checking every size of the chat model on Hugging Face first. It now starts all of the setup's downloads at
  once, in a second or two.
- **The setup window stayed open** after pressing Install. It now closes and shows what is downloading at the top
  of the page.
- A stray "0" no longer shows under Downloads.
