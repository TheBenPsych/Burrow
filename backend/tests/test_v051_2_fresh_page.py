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
