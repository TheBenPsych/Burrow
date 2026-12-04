"""v0.51.2: the page is always asked for again (an updated Burrow never shows an older page's menus)."""
from pathlib import Path


def test_page_is_never_kept_from_an_older_version(tmp_path):
    from burrow import main
    f = tmp_path / "index.html"
    f.write_text("<html></html>")
    assert main.page_file(f).headers["cache-control"] == "no-cache"
    launcher = (Path(__file__).parents[2] / "desktop" / "launcher.py").read_text()
    assert '/?v={config.VERSION}"' in launcher  # the window asks for this version's page
    iss = (Path(__file__).parents[2] / "desktop" / "installer.iss").read_text()
    assert "[InstallDelete]" in iss and "burrow\\static" in iss  # old page files go before an update


def test_window_cache_is_emptied_after_an_update(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("launcher", Path(__file__).parents[2] / "desktop" / "launcher.py")
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    cache = tmp_path / "EBWebView" / "Default" / "Cache"
    cache.mkdir(parents=True)
    (cache / "old").write_text("old page")
    keep = tmp_path / "EBWebView" / "Default" / "Local Storage"
    keep.mkdir(parents=True)
    launcher.fresh_window_cache(tmp_path, "0.51.2")
    assert not cache.exists() and keep.exists()  # saved pages go, settings stay
    cache.mkdir()
    launcher.fresh_window_cache(tmp_path, "0.51.2")
    assert cache.exists()  # same version: left alone
