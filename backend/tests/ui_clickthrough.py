"""Click-through check (v0.90.3): opens every page of the built UI in a real browser and clicks every tab.

Why: in v0.90.2 two bugs had been live for weeks because no test ever clicked anything. Tab buttons on nine tool
pages sent you to the home page, and nobody noticed until a person did it by hand.

What it does: starts Burrow with the fake engines (no graphics card, no downloads), reads the page list straight from
frontend/src/App.tsx (so a new page is covered without touching this file), then for each page, in each look (glass and solid):
  - opens it and fails on a JavaScript error, the "This page hit a problem" box, a blank page or a server crash (500);
  - clicks every tab and fails if that leaves the page (the address must still start with the same page).

Run it:   cd frontend && npm run build && cd .. && python backend/tests/ui_clickthrough.py
Needs a browser once:   python -m playwright install chromium      (or set BURROW_UI_CHROME to a Chrome/Chromium file)
It is not a pytest test (the name doesn't start with test_): GitHub runs it as its own step after the UI is built.
"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STYLES = ["glass", "solid"]  # v1.0.0: one UI style, two looks (theme.ts, key burrow.look)
# answers that only mean "this test machine can't reach that website", not a bug
OFFLINE_OK = (502, 503, 504)
HIDE_WELCOME = ".welcome-back{display:none!important}"  # the first-run welcome covers the page; it has its own tests


def pages_from_app() -> list[str]:
    src = (ROOT / "frontend" / "src" / "App.tsx").read_text("utf-8")
    body = src[src.index("const pageFor"):]
    found = re.findall(r'case "([a-z0-9-]+)":', body[:body.index("default:")])
    return ["chat"] + [p for p in dict.fromkeys(found) if p != "project"]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_app(tmp: Path, port: int) -> subprocess.Popen:
    env = {**os.environ,
           "BURROW_DATA_DIR": str(tmp / "data"), "BURROW_MODELS_DIR": str(tmp / "models"),
           "BURROW_STATIC_DIR": str(ROOT / "frontend" / "dist"),
           "LLAMA_SERVER_BIN": str(HERE / "fake_llama_server.py"),
           "BURROW_COMFY_MAIN": str(HERE / "fake_comfyui.py"), "BURROW_COMFY_PYTHON": sys.executable,
           "BURROW_HF_ENDPOINT": "http://127.0.0.1:9", "BURROW_AUTO_LOAD": "0", "BURROW_WEB_AUTO": "0",
           "BURROW_FACE_FINDER": "off", "BURROW_POSE_FINDER": "off", "BURROW_TAGGER_AUTO": "off"}
    log = open(tmp / "app.log", "w")  # noqa: SIM115 - lives as long as the app
    return subprocess.Popen([sys.executable, "-m", "uvicorn", "burrow.main:app", "--host", "127.0.0.1", "--port", str(port),
                             "--log-level", "warning"], cwd=ROOT / "backend", env=env, stdout=log, stderr=log)


def api(base: str, method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(base + path, method=method, headers={"content-type": "application/json"},
                                 data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"{}")


def wait_up(base: str, app: subprocess.Popen) -> None:
    for _ in range(120):
        if app.poll() is not None:
            raise SystemExit("Burrow stopped while starting. See the log above.")
        try:
            api(base, "GET", "/api/system")
            return
        except Exception:  # noqa: BLE001 - not up yet
            time.sleep(0.5)
    raise SystemExit("Burrow didn't start within a minute.")


def check(base: str, pages: list[str], project_id: str, conv_id: str) -> list[str]:
    from playwright.sync_api import sync_playwright
    problems: list[str] = []
    clicks = 0
    with sync_playwright() as pw:
        exe = os.environ.get("BURROW_UI_CHROME") or None
        browser = pw.chromium.launch(headless=True, executable_path=exe, args=["--no-sandbox"])
        for style in STYLES:
            ctx = browser.new_context(viewport={"width": 1400, "height": 900})
            # the look lives in the browser (theme.ts, key burrow.look)
            ctx.add_init_script(f"try{{localStorage.setItem('burrow.look','{style}')}}catch(e){{}}")
            ctx.add_init_script("addEventListener('DOMContentLoaded',()=>{const s=document.createElement('style');"
                                f"s.textContent='{HIDE_WELCOME}';document.head.appendChild(s)}})")
            for name in pages + ["project/" + project_id, "project-info/" + project_id]:
                where = f"[{style}] {name}"
                page = ctx.new_page()
                seen: list[str] = []
                page.on("pageerror", lambda e, s=seen: s.append(f"JavaScript error: {str(e)[:200]}"))
                page.on("response", lambda r, s=seen: s.append(f"server error {r.status} on {r.url.replace(base, '')[:120]}")
                        if r.status >= 500 and r.status not in OFFLINE_OK else None)

                def look(what: str, page=page, seen=seen, name=name) -> None:  # noqa: ANN001
                    text = page.locator("body").inner_text()
                    if "This page hit a problem" in text:
                        seen.append(f"{what}: the page crashed ({text.split('This page hit a problem')[1][:160].strip()!r})")
                    if len(text.strip()) < 30:
                        seen.append(f"{what}: blank page")
                    at = page.evaluate("location.hash")
                    # v1.0.0: opening a project opens its coordinator chat (threads on the right)
                    home = "chat" if name.split("/")[0] == "project" else name.split("/")[0]
                    if not re.match(rf"^#/{re.escape(home)}(/|$)", at):
                        seen.append(f"{what}: left the page (address became {at!r})")

                page.goto(f"{base}/#/{name}")
                page.wait_for_timeout(700)
                if page.evaluate("document.documentElement.dataset.look") != style:
                    seen.append(f"the {style} look didn't switch on")
                look("opening it")
                tabs = page.locator(".tabs button")
                for i in range(tabs.count()):
                    label = ""
                    try:
                        label = (tabs.nth(i).inner_text(timeout=1500) or "").strip()[:40]
                        tabs.nth(i).click(timeout=3000)
                        clicks += 1
                    except Exception as e:  # noqa: BLE001
                        seen.append(f"tab {i + 1} {label!r}: couldn't be clicked ({str(e).splitlines()[0][:120]})")
                        break
                    page.wait_for_timeout(300)
                    look(f"tab {i + 1} {label!r}")
                problems += [f"{where}: {s}" for s in dict.fromkeys(seen)]
                page.close()
            ctx.close()
        problems += check_ask_buttons(browser, base, conv_id)
        browser.close()
    print(f"Opened {len(pages) + 2} pages in {len(STYLES)} looks and clicked {clicks} tabs.")
    if clicks < 50:
        problems.append(f"only {clicks} tabs were clicked: the tab buttons weren't found (did the 'tabs' class change?)")
    return problems


def check_ask_buttons(browser, base: str, conv_id: str) -> list[str]:  # noqa: ANN001 - a Playwright browser
    """v1.0.3 (Ben: "When I press ask nothing happens"): All tools → Ask must open a new chat with the example in the box,
    from the home screen (where it used to do nothing), from an open chat and from another page."""
    problems: list[str] = []
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    ctx.add_init_script("addEventListener('DOMContentLoaded',()=>{const s=document.createElement('style');"
                        f"s.textContent='{HIDE_WELCOME}';document.head.appendChild(s)}})")
    page = ctx.new_page()
    for start in ["chat", f"chat/{conv_id}", "projects"]:
        for nth in (0, 3):
            where = f"All tools → Ask (button {nth + 1}) from #/{start}"
            try:
                page.goto(f"{base}/#/{start}")
                page.wait_for_timeout(600)
                page.evaluate("window.dispatchEvent(new Event('burrow-tools-drawer'))")
                page.wait_for_timeout(500)  # v1.2.2 the drawer checks which tools have their model first
                row = page.locator(".tools-drawer button:has-text('Ask')").nth(nth)
                row.wait_for(timeout=3000)
                # v1.2.2 the example comes from the Ask button's own tile (tools without their model have no Ask button)
                say = row.evaluate("b => ((b.closest('.tool-tile') || b.parentElement).innerText.match(/[\"\u201c](.+?)[\"\u201d]/) || [])[1] || ''")
                row.click()
                page.wait_for_timeout(500)
                at = page.evaluate("location.hash")
                box = page.locator(".composer-box textarea").first.input_value(timeout=3000)
                if at not in ("#/chat", "#/chat/"):
                    problems.append(f"{where}: didn't open a new chat (address {at!r})")
                elif not box.strip():
                    problems.append(f"{where}: the new chat's box is empty")
                elif say and say.rstrip(".…") not in box and box not in say:
                    problems.append(f"{where}: the box has {box[:60]!r}, not the example {say[:60]!r}")
                elif page.locator(".tools-drawer").count():
                    problems.append(f"{where}: the All tools drawer stayed open")
            except Exception as e:  # noqa: BLE001
                problems.append(f"{where}: {str(e).splitlines()[0][:160]}")
    ctx.close()
    print("Checked the All tools Ask buttons.")
    return problems


def main() -> int:
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        print("Build the UI first: cd frontend && npm ci && npm run build")
        return 2
    pages = pages_from_app()
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        app = start_app(tmp, port)
        try:
            wait_up(base, app)
            cid = api(base, "POST", "/api/conversations", {"title": "Hello"})["id"]
            pid = api(base, "POST", "/api/projects", {"name": "Test project"})["id"]
            problems = check(base, pages, pid, cid)
        finally:
            app.terminate()
            try:
                app.wait(15)
            except subprocess.TimeoutExpired:
                app.kill()
            if "problems" not in locals() or problems:
                print("---- last lines of Burrow's log ----")
                print("\n".join((tmp / "app.log").read_text("utf-8", "replace").splitlines()[-40:]))
    if problems:
        print(f"\n{len(problems)} problem(s):")
        for p in problems:
            print(" -", p)
        return 1
    print("Click-through check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
