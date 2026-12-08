"""v0.81.3: right-click in a text box shows the window's own menu (spelling fixes, Cut, Copy, Paste)."""
import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).parents[2]


def _launcher():
    spec = importlib.util.spec_from_file_location("launcher_v0813", ROOT / "desktop" / "launcher.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_window_menu_is_turned_back_on(monkeypatch):
    calls = []

    class Settings:
        AreDefaultContextMenusEnabled = False

    class EdgeChrome:
        def on_webview_ready(self, sender, args):
            calls.append("original")
            sender.CoreWebView2.Settings.AreDefaultContextMenusEnabled = False  # what pywebview does

    edge = types.ModuleType("webview.platforms.edgechromium")
    edge.EdgeChrome = EdgeChrome
    platforms = types.ModuleType("webview.platforms")
    platforms.edgechromium = edge
    pkg = types.ModuleType("webview")
    pkg.platforms = platforms
    monkeypatch.setitem(sys.modules, "webview", pkg)
    monkeypatch.setitem(sys.modules, "webview.platforms", platforms)
    monkeypatch.setitem(sys.modules, "webview.platforms.edgechromium", edge)

    launcher = _launcher()
    launcher.enable_text_menus()
    launcher.enable_text_menus()  # twice (a restart) wraps only once
    settings = Settings()
    sender = types.SimpleNamespace(CoreWebView2=types.SimpleNamespace(Settings=settings))
    EdgeChrome().on_webview_ready(sender, types.SimpleNamespace(IsSuccess=True))
    assert calls == ["original"] and settings.AreDefaultContextMenusEnabled is True


def test_no_webview_is_fine(monkeypatch):
    monkeypatch.setitem(sys.modules, "webview.platforms.edgechromium", None)  # import fails off Windows
    _launcher().enable_text_menus()


def test_page_limits_menu_to_text():
    src = (ROOT / "frontend" / "src" / "textmenu.ts").read_text()
    assert "pywebview" in src and "textarea" in src and "isContentEditable" in src
    assert "setupTextMenu()" in (ROOT / "frontend" / "src" / "main.tsx").read_text()
    assert "enable_text_menus()" in (ROOT / "desktop" / "launcher.py").read_text()
