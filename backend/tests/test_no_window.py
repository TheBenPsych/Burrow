"""v0.33.2: on Windows, programs Burrow starts must never flash a console window (the desktop app has none)."""
import re
import subprocess
from pathlib import Path

from burrow import host

SRC = Path(__file__).resolve().parents[1] / "burrow"


def test_every_program_start_hides_its_window() -> None:
    bad = []
    for f in SRC.glob("*.py"):
        lines = f.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            if re.search(r"subprocess\.(run|Popen|check_output|call)\(|create_subprocess_exec\(", line):
                if f.name == "host.py":
                    continue
                near = "\n".join(lines[i:i + 10])
                if not re.search(r"no_window\(\)|spawn_kwargs\(\)|creationflags", near):
                    bad.append(f"{f.name}:{i + 1}")
    assert not bad, bad


def test_no_window_flags() -> None:
    got = host.no_window()
    if host.WINDOWS:
        assert got["creationflags"] & 0x8000000
    else:
        assert got == {}


def test_hide_console_windows_is_safe_off_windows() -> None:
    if host.WINDOWS:  # the desktop app turns it on at start; the tests leave Popen as it is
        return
    host.hide_console_windows()
    assert not getattr(subprocess.Popen, "_burrow_quiet", False)
