# Release notes waiting for the next release

From v1.2.0 Burrow ships on a **release train**. A pull request never changes `VERSION` in
`backend/burrow/config.py` and never edits `CHANGELOG.md`. It adds one small file here instead, named after what it
does (for example `changes/faster-swaps.md`):

```markdown
---
bump: patch
title: Faster picture swaps
---
This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept.

### Performance fixes
- Swapping from chat to pictures is about twice as fast.

### Bug fixes
- The picture button no longer stays grey after a swap.
```

- `bump`: `patch` for fixes, `minor` for new features, `major` only when Ben says so. The release takes the biggest.
- `title`: a short headline with no version number. Several notes become one headline.
- The intro line is optional. Leave it out and the release adds the usual "1 to 2 minutes" line. Write it when the
  update takes longer or downloads something.
- Only these headings: `### Additions`, `### Changes`, `### Performance fixes`, `### Bug fixes`.
- Never describe uncensored specifics (tags, scenes, names): headlines only.

When notes are waiting, the **Release** workflow waits 10 quiet minutes after the last merge, then builds and checks
the Windows app once, writes the CHANGELOG section, bumps the version and publishes `Burrow-Setup.exe`. To ship right
away: Actions → Release → Run workflow (or `POST /repos/TheBenPsych/Burrow/actions/workflows/release.yml/dispatches`
with `{"ref":"main","inputs":{"now":"true"}}`). `python tools/release.py plan` shows what the next release would be.
