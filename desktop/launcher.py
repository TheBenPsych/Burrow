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
from collections.abc import Callable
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


class _Mutex:
    """Windows' own "only one copy" lock. (A port can't be used for this on Windows: Docker/WSL2 sometimes reserve
    whole ranges of ports, and then every start would wrongly say Burrow is already open.)"""

    def __init__(self, handle: int) -> None:
        self.handle = handle

    def close(self) -> None:
        if self.handle:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(self.handle)
            self.handle = 0


def single_instance() -> socket.socket | _Mutex | None:
    if os.name == "nt":
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        handle = k32.CreateMutexW(None, False, "Local\\BurrowDesktopApp")
        if handle and ctypes.get_last_error() != 183:  # 183: another Burrow already has it
            return _Mutex(handle)
        if handle:
            k32.CloseHandle(ctypes.c_void_p(handle))
        return None
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", LOCK_PORT))
        s.listen(1)
        return s
    except OSError:
        s.close()
        return None


def sticky_port() -> int:
    """The same address as last time when it's free. The page remembers your theme and other choices per address,
    so a new address each start would make them seem to reset."""
    from burrow import host
    f = host.home() / "port.txt"
    try:
        last = int(f.read_text().strip())
    except (OSError, ValueError):
        last = FIRST_PORT
    port = free_port(last) if 1024 < last < 65000 else free_port(FIRST_PORT)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(str(port))
    except OSError:
        pass
    return port


def crash_log(text: str) -> Path | None:
    """Writes what went wrong where Copy for Claude and Ben can find it."""
    try:
        from burrow import host
        logs = host.home() / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        f = logs / "desktop-start.log"
        f.write_text(time.strftime("%Y-%m-%d %H:%M:%S\n") + text, encoding="utf-8")
        return f
    except Exception:  # noqa: BLE001
        return None


def message(text: str) -> None:
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, "Burrow", 0x40)
    else:
        print(text)


def ask(text: str) -> bool:
    """A Yes/No box. True for Yes."""
    if os.name == "nt":
        import ctypes
        return ctypes.windll.user32.MessageBoxW(0, text, "Burrow", 0x04 | 0x20) == 6  # MB_YESNO|MB_ICONQUESTION, IDYES
    print(text)
    return False


def end_other_copies() -> None:
    """End every other running Burrow.exe (not this one). Its engines end with it (the Windows job). No /T: this copy
    may have been started by the old one (restart), and must not end itself."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    name = Path(sys.executable).name
    subprocess.run(["taskkill", "/F", "/IM", name, "/FI", f"PID ne {os.getpid()}"], capture_output=True,
                   creationflags=0x08000000, check=False)


class Server:
    """Burrow's backend running in a thread of this program."""

    def __init__(self, port: int) -> None:
        import uvicorn

        os.environ["BURROW_PORT"] = str(port)  # before Burrow loads: the phone's https door passes visits to it
        from burrow import main, phone
        self.port = port
        # v0.79.0: this PC only, unless phone access is on (Settings → Privacy) and a PIN is set
        self.bind = phone.desktop_bind() if "--self-test" not in sys.argv else "127.0.0.1"
        os.environ["BURROW_BIND"] = self.bind
        # loop="none": Python's own Windows event loop (it can start the engines as child programs)
        # timeout_graceful_shutdown: on close, don't wait forever for a page still connected; the engines must stop
        self.config = uvicorn.Config(main.app, host=self.bind, port=port, loop="none", log_level="warning",
                                     lifespan="on", timeout_graceful_shutdown=5)
        self.server = uvicorn.Server(self.config)
        self.thread = threading.Thread(target=self._run, name="burrow-server", daemon=True)
        self.failure = ""

    def _run(self) -> None:
        import asyncio
        try:
            asyncio.run(self.server.serve())
        except BaseException:  # noqa: BLE001 - kept for the start-up log
            import traceback
            self.failure = traceback.format_exc()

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


def leave_for_sure(why: str, after: float = 50) -> None:
    """Safety net when Burrow closes itself (Update now, Shut down, restart): if closing hangs somewhere, an invisible
    Burrow would stay behind, block the next start ("already open") and stop the installer replacing it. So after
    `after` seconds (enough for the engines to stop), leave anyway. The engines end with Burrow (the Windows job)."""
    def go() -> None:
        crash_log(f"Closing ({why}) took over {after:.0f} seconds, so Burrow ended itself.")
        if why == "restart":
            from burrow import host
            exe = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, __file__]
            subprocess.Popen(exe, close_fds=True, **host.outside_job())
        os._exit(0)
    t = threading.Timer(after, go)
    t.daemon = True
    t.start()


def fresh_window_cache(storage: Path, version: str) -> None:
    """v0.51.2: after an update, empty the window's saved copies of pages (not its settings), so the window never
    shows the page of an older version (it did: old menus without Game art, Browser or Music & sounds)."""
    import shutil
    mark = storage / "burrow-version.txt"
    try:
        if mark.exists() and mark.read_text(encoding="utf-8").strip() == version:
            return
        for cache in list(storage.glob("**/Cache")) + list(storage.glob("**/Code Cache")) + list(storage.glob("**/Service Worker")):
            if cache.is_dir():
                shutil.rmtree(cache, ignore_errors=True)
        storage.mkdir(parents=True, exist_ok=True)
        mark.write_text(version, encoding="utf-8")
    except OSError:
        pass


def enable_text_menus() -> None:
    """v0.81.4: turn the window's own right-click menu back on, so a red-underlined word offers its fixes and text
    boxes get Cut, Copy and Paste. pywebview switches that menu off unless it runs in debug mode, so its WebView2
    start-up is wrapped here: it runs as before, then the one setting is turned back on. The page itself decides where
    the menu may show (frontend/src/textmenu.ts). If anything here fails the window still opens, just without the menu."""
    try:
        from webview.platforms import edgechromium
    except Exception:  # noqa: BLE001 - not Windows, or another renderer
        return
    chrome = getattr(edgechromium, "EdgeChrome", None)
    ready = getattr(chrome, "on_webview_ready", None)
    if ready is None or getattr(ready, "_burrow_menus", False):
        return

    def on_webview_ready(self, sender, args):  # noqa: ANN001
        ready(self, sender, args)
        try:
            if args.IsSuccess:
                sender.CoreWebView2.Settings.AreDefaultContextMenusEnabled = True
        except Exception:  # noqa: BLE001
            pass

    on_webview_ready._burrow_menus = True  # type: ignore[attr-defined]
    chrome.on_webview_ready = on_webview_ready


def run_window(port: int, server: Server) -> str:
    """Show Burrow until the window closes. Returns "restart" when Burrow asked to restart."""
    import webview

    from burrow import host
    from burrow import config
    w = load_window()
    api = Api()
    # v0.51.2: the version in the address makes the window load this version's page, never one it kept from before
    window = webview.create_window(
        "Burrow", f"http://127.0.0.1:{port}/?v={config.VERSION}", js_api=api, width=int(w.get("width", 1280)),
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
                    leave_for_sure(why)
                    window.destroy()
                    return

    def on_start() -> None:
        threading.Thread(target=watch, daemon=True).start()

    enable_text_menus()
    icon = HERE / "burrow.ico"
    fresh_window_cache(host.home() / "webview", config.VERSION)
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

    limit = 1320 if "--install-engines" in sys.argv or "--sandbox" in sys.argv else 300

    def give_up() -> None:  # never hang the build
        time.sleep(limit)
        note(error=f"self-test took longer than {limit // 60} minutes")
        os._exit(3)
    threading.Thread(target=give_up, daemon=True).start()
    if report:  # if it hangs, write where every thread is shortly before giving up (works even when Python is stuck).
        # Only then: dumping while threads are busy (unpacking) can itself bring the program down.
        import faulthandler
        faulthandler.dump_traceback_later(limit - 30, repeat=False, file=open(report + ".stacks.txt", "w"))  # noqa: SIM115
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
    from burrow import host as _host
    note(shared=str(_host.shared_home() or ""))  # v0.54.0: the build checks the "for everyone" install finds its folder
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
                    elif name == "pictures":  # v0.86: the GGUF loader bundled with Burrow loads in the real engine
                        from burrow import comfy
                        note(stage="checking picture add-ons")
                        bad = comfy.addon_check()
                        note(**{"addons:pictures": bad or "ok"})
                        if bad:
                            note(error="picture add-on check failed: " + bad[:1500])
            if "--sandbox" in sys.argv:  # v0.79.0: the coding sandbox without Docker, for real
                sandbox_test(note)
    except Exception as e:  # noqa: BLE001
        note(error=repr(e))
    finally:
        note(stage="stopping")
        server.stop()
        note(stage="stopped")
    print(json.dumps(out, indent=2))
    good = ok and "error" not in out and all(v == 200 for k, v in out.items() if k.startswith("/"))
    return 0 if good else 1


def sandbox_test(note: Callable[..., None]) -> None:
    """Set up the Windows sandbox and check it: the tools work, the project can be changed, nothing outside can."""
    import asyncio

    from burrow import sandbox, winsandbox
    note(stage="setting up the sandbox")
    asyncio.run(winsandbox.setup.build())
    st = asyncio.run(sandbox.status())
    note(sandbox_status={k: st.get(k) for k in ("ready", "locked", "note")}, sandbox_log=winsandbox.setup.log[-12:],
         sandbox_state=winsandbox.state())
    if winsandbox.setup.error or not st.get("ready"):
        note(error="sandbox setup failed: " + winsandbox.setup.error)
        return
    pid = "selftest0000"
    root = sandbox.CODE_DIR / pid
    root.mkdir(parents=True, exist_ok=True)
    (root / "Hello.java").write_text('public class Hello { public static void main(String[] a) '
                                     '{ System.out.println("java ok"); } }')
    (root / "made-by-burrow.txt").write_text("before")  # written by Burrow itself, then changed by a command
    outside = sandbox.CODE_DIR.parent / "code-meta" / "selftest-outside.txt"
    outside.parent.mkdir(parents=True, exist_ok=True)
    checks = {
        "python": ('python3 -c "import PIL, numpy; print(\'py ok\')"', "py ok", False),
        "java": ("javac Hello.java && java Hello", "java ok", False),
        "git": ("git init -q . && git --version", "git version", False),
        "node": ("node -e \"console.log('node ok')\"", "node ok", False),
        "tools": ("echo 'a b' | sed 's/a/x/' && ls | grep -c Hello && zip -q -r t.zip Hello.java && unzip -l t.zip",
                  "Hello.java", False),
        "change": ("echo after > made-by-burrow.txt && cat made-by-burrow.txt", "after", False),
        "offline": ('python3 -c "import urllib.request; urllib.request.urlopen(\'https://example.com\', timeout=10); '
                    'print(\'went online\')" || echo blocked', "blocked", False),
        "online": ('python3 -c "import urllib.request; urllib.request.urlopen(\'https://example.com\', timeout=20); '
                   'print(\'went online\')"', "went online", True),
        "outside": (f'echo bad > "{outside.as_posix()}" || echo refused', "", False),
    }
    for name, (cmd, want, internet) in checks.items():
        note(stage="sandbox: " + name)
        buf: list[str] = []
        try:
            res = asyncio.run(sandbox.run(pid, cmd, internet=internet, on_output=buf.append, timeout_min=5))
        except Exception as e:  # noqa: BLE001
            note(**{"sandbox:" + name: "error " + repr(e)})
            continue
        text = sandbox.clean("".join(buf)).strip()
        good = want in text if want else True
        note(**{"sandbox:" + name: ("ok" if good else "FAILED") + f" (exit {res['exit']}): {text[-300:]}"})
    note(**{"sandbox:outside-file": "written (NOT locked)" if outside.exists() else "refused (locked)"},
         sandbox_git=str(winsandbox.git_exe() or "missing"),
         sandbox_git_top=sorted(p.name for p in winsandbox.git_root().iterdir())[:30])


def reset_pin() -> int:
    """Remove the PIN and turn phone access off. Only while Burrow is closed (it holds the settings open)."""
    if single_instance() is None:
        message("Close Burrow first (click your name at the bottom left, then Shut down), then open Reset Burrow PIN "
                "again.")
        return 1
    if not ask("Remove Burrow's PIN and turn phone access off?"):
        return 0
    from burrow import lock
    lock.reset_pin()
    message("Done. The PIN is removed and phone access is off. Open Burrow as usual.")
    return 0


def page_files_present() -> bool:
    """v0.55.1: the app's own screens are there. An old "for me only" copy that was uninstalled while it was still
    running keeps Burrow.exe (Windows won't delete a running file) but loses its page, and then only showed
    {"detail": "Not Found"}. Only the installed app is checked; running from source always counts as fine."""
    if not getattr(sys, "frozen", False):
        return True
    import burrow
    return (Path(burrow.__file__).parent / "static" / "index.html").exists()


def main() -> int:
    try:
        return _main()
    except Exception:  # noqa: BLE001 - a windowed app has nowhere to show an error, so say it in a box
        import traceback
        f = crash_log(traceback.format_exc())
        message("Burrow couldn't start." + (f" What went wrong is written in {f}" if f else ""))
        return 1


def _main() -> int:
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
    if "--reset-pin" in sys.argv:  # v0.79.0: Start menu → Reset Burrow PIN (forgot the PIN)
        return reset_pin()
    from burrow import selfupdate
    if selfupdate.update_installing():  # v0.81.1: opened again while the update is still being put in place
        message("Burrow is installing an update right now.\n\n"
                "It opens by itself when the update is done, usually within two minutes. You don't need to do anything.")
        return 0
    lock = single_instance()
    for _ in range(30):  # v0.51.1: an old copy that is still closing (after Update now) gets 15 seconds, quietly
        if lock is not None:
            break
        time.sleep(0.5)
        lock = single_instance()
    if lock is None and ask("Burrow is already open, or an old copy is still closing in the background.\n\n"
                            "Click Yes to close the old copy and open Burrow fresh. Click No to keep it "
                            "(look for Burrow in your taskbar)."):
        end_other_copies()
        for _ in range(20):  # it can take a moment for Windows to let go
            lock = single_instance()
            if lock is not None:
                break
            time.sleep(0.5)
    if lock is None:
        return 0
    from burrow import sharing
    elsewhere = sharing.shared_copy_elsewhere()
    if elsewhere is not None:  # v0.54.0: an old "for me only" copy; Burrow is installed for everyone now: open that one
        lock.close()
        subprocess.Popen([str(elsewhere)], close_fds=True)
        return 0
    if not page_files_present():  # v0.55.1: a copy half removed by an update showed only "Not Found"
        lock.close()
        other = sharing.shared_install()
        if other is not None and other.exists() and not sharing._same(other.parent, host.install_dir()):
            subprocess.Popen([str(other)], close_fds=True)
            return 0
        message("This copy of Burrow is missing some of its files (an update or uninstall removed them).\n\n"
                "Open Burrow from the Start menu instead. If that doesn't work, download Burrow-Setup.exe again from "
                "https://github.com/TheBenPsych/Burrow/releases/latest and run it. Your chats and models are kept.")
        return 1
    host.stop_children_with_app()  # the chat model and picture engine end with Burrow, even after a crash
    for stale in ("quit-now", "restart-now"):  # left over if Burrow was ended halfway: must not close the new window
        (host.home() / stale).unlink(missing_ok=True)
    # v0.54.0: installed for everyone: this account's own engines (and models) move into the shared folder first,
    # before the rest of Burrow decides where things are
    sharing.prepare()
    busy_with = sharing.data_in_use_by()
    if busy_with:  # v0.54.1: both accounts picked the same chats folder: one Burrow at a time, or the chats get damaged
        message(f"Burrow is already open in another Windows account ({busy_with}), using the same chats folder.\n\n"
                "Close Burrow there first (or sign that account out), then open it here again.")
        lock.close()
        return 0
    sharing.claim_data()
    from burrow import desktop
    problem = desktop.finish_pending_import()  # things brought from Docker go in place before Burrow starts
    if isinstance(problem, str):
        message(problem)
    port = sticky_port()
    server = Server(port)
    if not server.start():
        crash_log("The server didn't start.\n" + (server.failure or "It took longer than a minute."))
        message("Burrow couldn't start. What went wrong is written in %LOCALAPPDATA%\\Burrow\\logs\\desktop-start.log. "
                "Restarting the PC usually helps; if not, send that file to Claude.")
        return 1
    why = run_window(port, server)
    server.stop()
    sharing.leave()
    sharing.release_data()
    lock.close()
    if why == "restart":
        exe = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, __file__]
        subprocess.Popen(exe, close_fds=True, **host.outside_job())
    return 0


if __name__ == "__main__":
    code = main()
    # Leave straight away: some graphics and AI libraries can hang while Python tidies up at exit, which would leave
    # an invisible Burrow behind (and block the next start). Everything that matters was stopped and saved already.
    sys.stdout.flush()
    os._exit(code)
