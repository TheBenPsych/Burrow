"""The release train (v1.2.0).

Pull requests no longer pick a version number. Each one adds a short note to changes/ instead (see changes/README.md).
Every so often the Release workflow runs this script: it gathers every waiting note into one CHANGELOG section, picks
the next version number, writes it into backend/burrow/config.py and removes the notes it used.

    python tools/release.py check     fail if a note in changes/ is badly written (CI runs this on every pull request)
    python tools/release.py plan      print what the next release would be, as JSON (changes nothing)
    python tools/release.py apply     write the release: CHANGELOG.md, config.py VERSION, remove the used notes
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGES = ROOT / "changes"
CONFIG = ROOT / "backend" / "burrow" / "config.py"
CHANGELOG = ROOT / "CHANGELOG.md"
HEADINGS = ("Additions", "Changes", "Performance fixes", "Bug fixes")
BUMPS = ("patch", "minor", "major")
DEFAULT_NOTE = "This update takes about 1 to 2 minutes for the desktop app. Everything you made is kept."
VERSION_RE = re.compile(r'^VERSION = "(\d+)\.(\d+)\.(\d+)"', re.M)


class NoteError(ValueError):
    pass


def notes(folder: Path = CHANGES) -> list[Path]:
    """The waiting notes, oldest name first (README.md is the instructions, not a note)."""
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.glob("*.md") if p.name.lower() != "readme.md")


def read_note(path: Path) -> dict:
    """One note: front matter (bump, title) then optional intro lines, then ### sections with bullets."""
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = re.match(r"---\n(.*?)\n---\n(.*)\Z", text, re.S)
    if not m:
        raise NoteError(f"{path.name}: must start with a --- block holding bump: and title:")
    meta = {}
    for line in m.group(1).splitlines():
        if line.strip():
            if ":" not in line:
                raise NoteError(f"{path.name}: front matter line without a colon: {line!r}")
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip().strip('"')
    bump = meta.get("bump", "patch").lower()
    if bump not in BUMPS:
        raise NoteError(f"{path.name}: bump must be one of {', '.join(BUMPS)}, not {bump!r}")
    title = meta.get("title", "")
    if not title:
        raise NoteError(f"{path.name}: needs a title: line (a short headline, no version number)")
    body = m.group(2)
    parts = re.split(r"^### +(.+?)\s*$", body, flags=re.M)
    intro = parts[0].strip()
    sections: dict[str, str] = {}
    for name, content in zip(parts[1::2], parts[2::2]):
        name = name.strip()
        if name not in HEADINGS:
            raise NoteError(f"{path.name}: heading {name!r} isn't one of: {', '.join(HEADINGS)}")
        content = content.strip()
        if content:
            sections[name] = (sections[name] + "\n" + content) if name in sections else content
    if not sections:
        raise NoteError(f"{path.name}: needs at least one ### section (Additions, Changes, Performance fixes, Bug fixes)")
    if re.search(r"^## ", body, re.M):
        raise NoteError(f"{path.name}: use ### headings only; the release writes the ## version line")
    return {"file": path.name, "bump": bump, "title": title, "intro": intro, "sections": sections}


def current_version(config_text: str) -> tuple[int, int, int]:
    m = VERSION_RE.search(config_text)
    if not m:
        raise NoteError("can't find VERSION in config.py")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def next_version(cur: tuple[int, int, int], bumps: list[str]) -> str:
    a, b, c = cur
    if "major" in bumps:
        return f"{a + 1}.0.0"
    if "minor" in bumps:
        return f"{a}.{b + 1}.0"
    return f"{a}.{b}.{c + 1}"


def headline(titles: list[str]) -> str:
    seen = list(dict.fromkeys(t.rstrip(".") for t in titles))
    if len(seen) <= 3:
        return "; ".join(seen)
    return f"{seen[0]}; {seen[1]}; and {len(seen) - 2} more"


def section(version: str, items: list[dict], day: str) -> str:
    intros = list(dict.fromkeys(i["intro"] for i in items if i["intro"]))
    if not any("minute" in t for t in intros):
        intros.insert(0, DEFAULT_NOTE)
    out = [f"## [{version}] – {day} · {headline([i['title'] for i in items])}", ""]
    for t in intros:
        out += [t, ""]
    for h in HEADINGS:
        got = [i["sections"][h] for i in items if h in i["sections"]]
        if got:
            out += [f"### {h}", *got, ""]
    return "\n".join(out).rstrip() + "\n\n"


def plan(folder: Path = CHANGES, config_path: Path = CONFIG) -> dict:
    items = [read_note(p) for p in notes(folder)]
    cur = current_version(config_path.read_text(encoding="utf-8"))
    out = {"current": ".".join(map(str, cur)), "notes": [i["file"] for i in items]}
    if items:
        out["version"] = next_version(cur, [i["bump"] for i in items])
        out["title"] = headline([i["title"] for i in items])
    return out


def apply(folder: Path = CHANGES, config_path: Path = CONFIG, changelog: Path = CHANGELOG,
          day: str | None = None) -> str | None:
    """Write the release. Returns the new version, or None when nothing is waiting."""
    files = notes(folder)
    if not files:
        return None
    items = [read_note(p) for p in files]
    cfg = config_path.read_text(encoding="utf-8")
    version = next_version(current_version(cfg), [i["bump"] for i in items])
    config_path.write_text(VERSION_RE.sub(f'VERSION = "{version}"', cfg, count=1), encoding="utf-8")
    log = changelog.read_text(encoding="utf-8")
    new = section(version, items, day or _dt.date.today().isoformat())
    first = re.search(r"^## \[", log, re.M)
    log = (log[:first.start()] + new + log[first.start():]) if first else log.rstrip() + "\n\n" + new
    changelog.write_text(log, encoding="utf-8")
    for p in files:
        p.unlink()
    return version


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "plan"
    try:
        if cmd == "check":
            for p in notes():
                read_note(p)
            print(f"{len(notes())} release note(s) waiting, all fine")
        elif cmd == "plan":
            print(json.dumps(plan()))
        elif cmd == "apply":
            v = apply()
            print(v or "")
        else:
            print(__doc__)
            return 2
    except NoteError as e:
        print(f"release note problem: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
