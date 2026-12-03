"""Burrow desktop app (v0.33.0): the window you open from the Start menu.

It starts Burrow inside this program (no Docker), shows it in its own window (Windows' built-in Edge view), and when
you close the window it stops everything: the chat model, the picture engine and any training, so the graphics card
and RAM are free again straight away.

    Burrow.exe               open Burrow
    Burrow.exe --self-test   start Burrow without a window, check it answers, and quit (used by the build)
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("BURROW_DESKTOP", "1")
if sys.stdout is None or sys.stderr is None:  # the windowed app has no console: give the libraries somewhere to write
    sys.stdout = sys.stdout or open(os.devnull, "w")  # noqa: SIM115
    sys.stderr = sys.stderr or open(os.devnull, "w")  # noqa: SIM115
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
if not getattr(sys, "frozen", False):  # running from the source folder
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

LOCK_PORT = 47700  # only one Burrow window at a time
FIRST_PORT = 7700  # the same address as the Docker version; the next free one if Docker is using it


def free_port(start: int) -> int:
    for port in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit("No free port for Burrow.")


def single_instance() -> socket.socket | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", LOCK_PORT))
        s.listen(1)
        return s
    except OSError:
        s.close()
        return None


def message(text: str) -> None:
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, "Burrow", 0x40)
    else:
        print(text)


class Server:
    """Burrow's backend running in a thread of this program."""

    def __init__(self, port: int) -> None:
        import uvicorn

        from burrow import main
        self.port = port
        # loop="none": Python's own Windows event loop (it can start the engines as child programs)
        self.config = uvicorn.Config(main.app, host="127.0.0.1", port=port, loop="none", log_level="warning",
                                     lifespan="on")
        self.server = uvicorn.Server(self.config)
        self.thread = threading.Thread(target=self._run, name="burrow-server", daemon=True)

    def _run(self) -> None:
        import asyncio
        asyncio.run(self.server.serve())

    def start(self, wait: float = 60) -> bool:
        self.thread.start()
        end = time.time() + wait
        while time.time() < end:
            if self.server.started:
                return True
            if not self.thread.is_alive():
                return False
            time.sleep(0.1)
        return False

    def stop(self, wait: float = 40) -> None:
        """Stops Burrow, which stops every engine (the app's shutdown step)."""
        self.server.should_exit = True
        self.thread.join(wait)


# ---------- the window ----------

def window_file() -> Path:
    from burrow import host
    return host.home() / "window.json"


def load_window() -> dict[str, int | bool]:
    try:
        w = json.loads(window_file().read_text())
        return {k: w[k] for k in ("width", "height", "x", "y", "maximized") if k in w}
    except (OSError, ValueError, TypeError):
        return {}


def save_window(state: dict[str, int | bool]) -> None:
    try:
        window_file().parent.mkdir(parents=True, exist_ok=True)
        window_file().write_text(json.dumps(state))
    except OSError:
        pass


class Api:
    """What the page can ask the window for (window.pywebview.api).

    Only public methods here: pywebview hands every public attribute to the page and walks into objects, so the
    window is kept as `_window` (walking Windows' own window objects froze the app on first open in v0.33.0)."""

    def __init__(self) -> None:
        self._window = None

    def pick_folder(self, start: str = "") -> str:
        import webview
        kind = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        got = self._window.create_file_dialog(kind, directory=start or "") if self._window else None
        return got[0] if got else ""

    def is_desktop(self) -> bool:
        return True


def run_window(port: int, server: Server) -> str:
    """Show Burrow until the window closes. Returns "restart" when Burrow asked to restart."""
    import webview

    from burrow import host
    w = load_window()
    api = Api()
    window = webview.create_window(
        "Burrow", f"http://127.0.0.1:{port}/", js_api=api, width=int(w.get("width", 1280)),
        height=int(w.get("height", 820)), x=w.get("x"), y=w.get("y"), min_size=(420, 560),
        maximized=bool(w.get("maximized")), background_color="#1E1C1A", text_select=True, zoomable=True)
    api._window = window  # noqa: SLF001
    state = dict(w)
    outcome = {"why": "closed"}

    def remember_size(width: int, height: int) -> None:
        if not state.get("maximized"):
            state.update(width=width, height=height)

    def remember_place(x: int, y: int) -> None:
        if not state.get("maximized") and x > -10000:
            state.update(x=x, y=y)

    window.events.resized += remember_size
    window.events.moved += remember_place
    window.events.maximized += lambda: state.update(maximized=True)
    window.events.restored += lambda: state.update(maximized=False)

    def watch() -> None:
        """Burrow asks for a restart (new folders, things from Docker) or to quit (Shut down) through a file."""
        home = host.home()
        while True:
            time.sleep(0.5)
            for name, why in (("restart-now", "restart"), ("quit-now", "quit")):
                f = home / name
                if f.exists():
                    f.unlink(missing_ok=True)
                    outcome["why"] = why
                    window.destroy()
                    return

    def on_start() -> None:
        threading.Thread(target=watch, daemon=True).start()

    icon = HERE / "burrow.ico"
    webview.start(on_start, private_mode=False, storage_path=str(host.home() / "webview"),
                  icon=str(icon) if icon.exists() else None)
    save_window(state)
    return outcome["why"]


def self_test() -> int:
    """For the build: start Burrow without a window, check the main pages answer, find the engine downloads."""
    import asyncio
    import tempfile
    os.environ.setdefault("BURROW_HOME", tempfile.mkdtemp(prefix="burrow-selftest-"))
    report = os.environ.get("BURROW_SELFTEST_OUT")
    out: dict[str, object] = {"stage": "starting"}

    def note(**kw: object) -> None:
        out.update(kw)
        if report:
            Path(report).write_text(json.dumps(out, indent=2))

    limit = 1320 if "--install-engines" in sys.argv else 300

    def give_up() -> None:  # never hang the build
        time.sleep(limit)
        note(error=f"self-test took longer than {limit // 60} minutes")
        os._exit(3)
    threading.Thread(target=give_up, daemon=True).start()
    if report:  # if anything hangs, write where every thread is, once a minute (works even when Python is stuck)
        import faulthandler
        faulthandler.dump_traceback_later(60, repeat=True, file=open(report + ".stacks.txt", "w"))  # noqa: SIM115
    if os.name == "nt":  # a missing library becomes an error message here instead of a hidden Windows dialog
        import ctypes
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002 | 0x8000)
    import importlib
    import pkgutil
    for mod in ("fastapi", "uvicorn", "httpx", "psutil", "PIL", "cv2", "onnxruntime", "kokoro_onnx", "faster_whisper",
                "docx", "pptx", "openpyxl", "fpdf", "cryptography", "pypdf"):
        note(stage="importing " + mod)
        try:
            importlib.import_module(mod)
        except Exception as e:  # noqa: BLE001
            note(**{"import:" + mod: repr(e)})
    class _Watch:  # notes every module as it starts loading, so a hang names the exact one
        def find_spec(self, name, path=None, target=None):  # noqa: ANN001, ANN201
            if report:
                Path(report + ".last-import.txt").write_text(name)
            return None
    sys.meta_path.insert(0, _Watch())
    import burrow
    for m in pkgutil.iter_modules(burrow.__path__):
        if m.name == "__main__":
            continue
        note(stage="importing burrow." + m.name)
        importlib.import_module("burrow." + m.name)
    note(stage="checking the window bridge")
    public = [n for n in dir(Api()) if not n.startswith("_")]
    if any(not callable(getattr(Api(), n)) for n in public):  # an object here would be walked by pywebview and freeze it
        note(error="Api has public non-method attributes: " + ", ".join(public))
    note(stage="importing Burrow")
    port = free_port(FIRST_PORT + 100)
    server = Server(port)
    note(stage="starting the server")
    ok = server.start(120)
    note(started=ok, stage="checking pages")
    try:
        if ok:
            for path in ("/api/health", "/api/desktop", "/api/system", "/"):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=30) as r:
                    note(**{path: r.status})
            from burrow import desktop
            if "--offline" not in sys.argv:
                for name in [*desktop.ENGINES, *desktop.TOOLS]:
                    note(stage="finding " + name)
                    items = asyncio.run(desktop.resolve(name))
                    note(**{"engine:" + name: [i["name"] for i in items]})
            if "--install-engines" in sys.argv:  # the whole first-start download and unpack, for real
                for name in desktop.ENGINES:
                    note(stage="installing " + name)
                    asyncio.run(desktop.install_engine(name))
                    job = desktop._job(name)  # noqa: SLF001
                    note(**{"install:" + name: job["state"] + (" " + job["error"] if job["error"] else "")})
                    if job["state"] != "done":
                        note(error=f"installing {name} failed: {job['error']}")
    except Exception as e:  # noqa: BLE001
        note(error=repr(e))
    finally:
        note(stage="stopping")
        server.stop()
        note(stage="stopped")
    print(json.dumps(out, indent=2))
    good = ok and "error" not in out and all(v == 200 for k, v in out.items() if k.startswith("/"))
    return 0 if good else 1


def main() -> int:
    from burrow import host
    host.hide_console_windows()  # no black windows flashing up for nvidia-smi and friends
    import multiprocessing
    multiprocessing.freeze_support()  # a library starting a helper process must not open a second Burrow
    if "--self-test" in sys.argv:
        try:
            return self_test()
        except BaseException:  # noqa: BLE001 - report it, the build reads the file
            import traceback
            if os.environ.get("BURROW_SELFTEST_OUT"):
                Path(os.environ["BURROW_SELFTEST_OUT"] + ".crash.txt").write_text(traceback.format_exc())
            return 2
    lock = single_instance()
    if lock is None:
        message("Burrow is already open. Look for it in your taskbar.")
        return 0
    from burrow import desktop
    desktop.finish_pending_import()  # things brought from Docker go in place before Burrow starts
    port = free_port(FIRST_PORT)
    server = Server(port)
    if not server.start():
        message("Burrow couldn't start. Its log is in %LOCALAPPDATA%\\Burrow\\data\\logs.")
        return 1
    why = run_window(port, server)
    server.stop()
    lock.close()
    if why == "restart":
        exe = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, __file__]
        subprocess.Popen(exe, close_fds=True)
    return 0


if __name__ == "__main__":
    code = main()
    # Leave straight away: some graphics and AI libraries can hang while Python tidies up at exit, which would leave
    # an invisible Burrow behind (and block the next start). Everything that matters was stopped and saved already.
    sys.stdout.flush()
    os._exit(code)
