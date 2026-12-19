"""v1.2.0 release train: tools/release.py gathers changes/*.md notes into one CHANGELOG section and a version."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("release_tool", ROOT / "tools" / "release.py")
release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release)


def _note(folder: Path, name: str, bump: str, title: str, body: str) -> None:
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(f"---\nbump: {bump}\ntitle: {title}\n---\n{body}", encoding="utf-8")


def test_waiting_notes_in_the_repo_are_well_written():
    for p in release.notes():
        release.read_note(p)  # raises with the file name and what's wrong


def test_gathers_notes_into_one_release(tmp_path):
    ch = tmp_path / "changes"
    cfg = tmp_path / "config.py"
    log = tmp_path / "CHANGELOG.md"
    cfg.write_text('X = 1\nVERSION = "1.1.3"\n', encoding="utf-8")
    log.write_text("# Changelog\n\nintro\n\n## [1.1.3] – 2026-12-18 · Old\n\n### Bug fixes\n- old\n", encoding="utf-8")
    (ch / "README.md").parent.mkdir()
    (ch / "README.md").write_text("instructions, not a note", encoding="utf-8")
    _note(ch, "a.md", "patch", "Faster swaps", "### Bug fixes\n- fix one\n")
    _note(ch, "b.md", "minor", "Picture checks", "This update takes about 3 to 5 minutes.\n\n### Additions\n- new\n"
          "### Bug fixes\n- fix two\n")
    assert release.plan(ch, cfg) == {"current": "1.1.3", "notes": ["a.md", "b.md"], "version": "1.2.0",
                                     "title": "Faster swaps; Picture checks"}
    assert release.apply(ch, cfg, log, day="2026-12-19") == "1.2.0"
    assert 'VERSION = "1.2.0"' in cfg.read_text(encoding="utf-8")
    text = log.read_text(encoding="utf-8")
    assert text.index("## [1.2.0] – 2026-12-19 · Faster swaps; Picture checks") < text.index("## [1.1.3]")
    assert "- fix two\n\n## [1.1.3]" in text  # a blank line before the older version
    new = text.split("## [1.1.3]")[0]
    assert "3 to 5 minutes" in new and release.DEFAULT_NOTE not in new
    assert new.index("### Additions") < new.index("### Bug fixes") and "- fix one\n- fix two" in new
    assert [p.name for p in ch.iterdir()] == ["README.md"]
    assert release.apply(ch, cfg, log) is None  # nothing waiting: no release


def test_patch_only_and_default_note(tmp_path):
    ch = tmp_path / "changes"
    cfg = tmp_path / "config.py"
    log = tmp_path / "CHANGELOG.md"
    cfg.write_text('VERSION = "1.1.9"\n', encoding="utf-8")
    log.write_text("# Changelog\n", encoding="utf-8")
    for i in range(5):
        _note(ch, f"n{i}.md", "patch", f"Fix {i}", f"### Bug fixes\n- f{i}\n")
    assert release.apply(ch, cfg, log, day="2026-12-19") == "1.1.10"
    text = log.read_text(encoding="utf-8")
    assert "· Fix 0; Fix 1; and 3 more" in text and release.DEFAULT_NOTE in text


@pytest.mark.parametrize("text,why", [
    ("no front matter\n### Bug fixes\n- x\n", "--- block"),
    ("---\nbump: huge\ntitle: T\n---\n### Bug fixes\n- x\n", "bump must be"),
    ("---\nbump: patch\n---\n### Bug fixes\n- x\n", "title"),
    ("---\nbump: patch\ntitle: T\n---\n### Fixes\n- x\n", "isn't one of"),
    ("---\nbump: patch\ntitle: T\n---\njust words\n", "at least one"),
])
def test_bad_notes_are_refused(tmp_path, text, why):
    p = tmp_path / "bad.md"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(release.NoteError, match=why):
        release.read_note(p)
