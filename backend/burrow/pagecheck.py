"""v0.96.0 (batch 17, idea 5) web pages Burrow makes are checked at phone and PC size before you see them.

The page is opened in the same locked browser Burrow's browser use has (on the processor, no internet: a page that
needs something online simply shows without it), once as a phone (390 × 844) and once as a PC (1366 × 768). It
looks for what usually goes wrong: the page wider than the screen (sideways scrolling on a phone), parts that stick
out past the edge, text too small to read on a phone, buttons too small to tap, pictures that don't load and script
errors. When something is found, a card under the reply lists it with a Fix them button.
"""

from __future__ import annotations

import asyncio
import re
import sys
from typing import Any

from . import db

SIZES = {"phone": {"width": 390, "height": 844}, "PC": {"width": 1366, "height": 768}}
TIMEOUT = 35

CHECK_JS = r"""
(W) => {
  const out = {wide: 0, past: [], tiny: 0, small_taps: 0, broken: 0,
    viewport: !!document.querySelector('meta[name=viewport]')};
  out.wide = Math.max(0, document.documentElement.scrollWidth - W);
  const seen = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0'; };
  const name = (el) => (el.id ? '#' + el.id : el.tagName.toLowerCase() + (el.className && typeof el.className === 'string'
    ? '.' + el.className.trim().split(/\s+/)[0] : ''));
  for (const el of document.body ? document.body.querySelectorAll('*') : []) {
    if (!seen(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.right > W + 2 && r.left < W && out.past.length < 5 && !['html','body'].includes(el.tagName.toLowerCase())) {
      const p = el.parentElement; if (!p || p.getBoundingClientRect().right <= W + 2) out.past.push(name(el));
    }
    const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim().length > 2);
    if (own && parseFloat(getComputedStyle(el).fontSize) < 12) out.tiny++;
    if (el.matches('a,button,input,select,textarea,[role=button]') && (r.height < 30 || r.width < 30)) out.small_taps++;
  }
  out.words = document.body ? (document.body.innerText || '').trim().split(/\s+/).filter(Boolean).length : 0;
  out.shown = document.body ? [...document.body.querySelectorAll('*')].filter(seen).length : 0;
  for (const im of document.images) if (im.complete && im.naturalWidth === 0 && im.src && !im.src.startsWith('http')) out.broken++;
  return out;
}
"""


def on() -> bool:
    return db.get_setting("page_check", True) is not False


def problems_of(size: str, r: dict[str, Any], errors: list[str]) -> list[str]:
    out = []
    if size == "phone" and r.get("viewport") is False:
        out.append('On a phone the whole page shows shrunk to fit (it has no viewport line). Add <meta name="viewport" '
                   'content="width=device-width, initial-scale=1"> to its head.')
    if r.get("wide", 0) > 4:
        out.append(f"On a {size} the page is {r['wide']} px wider than the screen, so it scrolls sideways"
                   + (f" ({', '.join(r['past'][:3])} sticks out)" if r.get("past") else "") + ".")
    elif r.get("past"):
        out.append(f"On a {size}, {', '.join(r['past'][:3])} goes past the edge of the screen.")
    if size == "phone" and r.get("tiny", 0) >= 3:
        out.append(f"On a phone, {r['tiny']} bits of text are smaller than 12 px (hard to read).")
    if size == "phone" and r.get("small_taps", 0) >= 2:
        out.append(f"On a phone, {r['small_taps']} buttons or links are smaller than 30 px (hard to tap).")
    if size == "PC" and "words" in r and not r["words"] and r.get("shown", 0) < 2:  # v1.2.2 Ben's piano page: only its background
        out.append("The page shows nothing but its background: no text, buttons or other parts appear.")
    if r.get("broken"):
        out.append(f"{r['broken']} picture(s) don't load.")
    out += [f"Script error: {e}" for e in errors[:2]]
    return out


def cut_off(html: str) -> str:
    """v1.2.2 (Ben's "calm piano loop" page came out blank: its code stops partway through the styles): a page whose
    code was cut off before the end. Returns the problem in plain words, or ""."""
    h = html or ""
    low = h.lower()
    if "<html" in low and "</html>" not in low or "<body" in low and "</body>" not in low:
        return "The page's code stops partway (it was cut off before the end), so parts of it are missing."
    for tag in ("style", "script"):
        if low.count(f"<{tag}") > low.count(f"</{tag}>"):
            return f"The page's code stops partway through its {'styles' if tag == 'style' else 'script'} (it was cut off)."
    for block in re.findall(r"<style[^>]*>([\s\S]*?)</style>", h, re.I):
        if block.count("{") != block.count("}"):
            return "The page's styles have an unfinished rule, so the browser skips the rest of them."
    if "<body" not in low and len(re.sub(r"<style[\s\S]*?</style>|<script[\s\S]*?</script>|<[^>]+>", "", h).strip()) == 0:
        return "The page has no visible content: only styles or scripts."
    return ""


async def check(html: str) -> dict[str, Any]:
    """{"problems": [...], "ran": bool}. Never raises."""
    cut = cut_off(html)
    try:
        r = await asyncio.wait_for(_check(html), TIMEOUT)
    except Exception as e:  # noqa: BLE001 - no browser here, or the page hung: say nothing rather than guess
        r = {"problems": [], "ran": False, "error": str(e)[:200]}
    if cut:  # found from the code itself, so it holds even with no browser to open the page in
        r = {**r, "problems": [cut, *r["problems"]], "ran": True}
    return r


PLAY_JS = r"""
(round) => {
  const seen = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && !el.disabled; };
  const label = (el) => (el.innerText || el.value || el.getAttribute('aria-label') || el.id || el.tagName).trim().slice(0, 30);
  const all = [...document.querySelectorAll('button,input[type=button],input[type=submit],[onclick],[role=button]')]
    .filter((el) => seen(el) && !el.closest('a[href]') && !(el.form && el.type === 'submit' && el.form.action));
  const start = all.find((el) => /\b(start|play|begin|new game|go|open)\b/i.test(label(el)));
  const pick = round === 0 ? (start ? [start] : all.slice(0, 1)) : all.slice(0, 6);
  const done = [];
  for (const el of pick) { try { el.click(); done.push(label(el)); } catch (e) { /* the page's own error shows */ } }
  // things to click in a game: cells, customers, tiles (anything with a pointer cursor)
  if (round > 0) for (const el of [...document.querySelectorAll('div,span,canvas,li,td,img')]
      .filter((x) => seen(x) && getComputedStyle(x).cursor === 'pointer').slice(0, 6)) {
    try { el.click(); el.dispatchEvent(new MouseEvent('mousedown', {bubbles: true})); } catch (e) { /* shows */ }
  }
  return done.join(', ');
}
"""


async def _play(page: Any) -> str:
    """Press Start (or the first button), let it run, then press a few more things. Returns what was pressed."""
    pressed = []
    try:
        for rnd in range(3):
            got = await page.evaluate(PLAY_JS, rnd)
            if got:
                pressed.append(got)
            await page.wait_for_timeout(1800 if rnd == 0 else 900)
        await page.wait_for_timeout(1500)
    except Exception:  # noqa: BLE001 - a page that navigated away or hung: what was caught still counts
        pass
    return pressed[0].split(", ")[0] if pressed else ""


async def _offline(route: Any) -> None:
    """No internet for the page being checked (nothing it loads can reach out)."""
    if route.request.url.startswith(("data:", "about:", "blob:")):
        await route.continue_()
    else:
        await route.abort()


async def _check(html: str) -> dict[str, Any]:
    from playwright.async_api import async_playwright
    async with async_playwright() as pw:
        browser = None
        tries: list[dict[str, Any]] = [{"channel": "msedge"}, {"channel": "chrome"}, {}] if sys.platform == "win32" else [{}]
        for extra in tries:
            try:
                browser = await pw.chromium.launch(headless=True, args=["--disable-gpu", "--mute-audio"], **extra)
                break
            except Exception:  # noqa: BLE001 - the next browser
                continue
        if browser is None:
            return {"problems": [], "ran": False}
        problems: list[str] = []
        try:
            for size, vp in SIZES.items():
                ctx = await browser.new_context(viewport=vp, is_mobile=size == "phone", has_touch=size == "phone",
                                                service_workers="block", accept_downloads=False)
                await ctx.route("**/*", _offline)
                page = await ctx.new_page()
                errors: list[str] = []
                page.on("pageerror", lambda e: errors.append(str(e).split("\n")[0][:160]))
                await page.set_content(html, wait_until="load", timeout=10000)
                await page.wait_for_timeout(400)
                r = await page.evaluate(CHECK_JS, vp["width"])
                if size == "PC":  # v1.2.3 (Ben's Pocket Tavern game broke once it was played): press Start and play
                    before = len(errors)
                    pressed = await _play(page)
                    if len(errors) > before and pressed:
                        errors[before:] = [f"{e} (after pressing {pressed})" for e in errors[before:]]
                for p in problems_of(size, r, errors):
                    if p not in problems:
                        problems.append(p)
                await ctx.close()
        finally:
            await browser.close()
        return {"problems": problems, "ran": True}
