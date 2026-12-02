"""v0.26.0: the Windows quick-open setup file."""
import base64
import re

from fastapi.testclient import TestClient


def test_quick_open_bat_is_windows_ready():
    from burrow import main
    with TestClient(main.app) as c:
        r = c.get("/api/quick-open.bat")
    assert r.status_code == 200 and "Burrow Quick Open.bat" in r.headers["content-disposition"]
    bat = r.text
    assert "\r\n" in bat and "\n" not in bat.replace("\r\n", "")  # Windows line endings only
    assert all(len(line) < 8000 for line in bat.split("\r\n"))  # cmd's line limit
    b64 = re.search(r"FromBase64String\('([^']+)'\)", bat).group(1)
    ps1 = base64.b64decode(b64).decode("utf-8-sig")
    assert "RegisterHotKey" in ps1 and "http://localhost:7700" in ps1 and "--app=" in ps1 and "__URL__" not in ps1
