"""Web search and page reading, for the coding helper and for chats with "Web" switched on (v0.10.1).

Privacy first:
  * Nothing here runs unless you switched the web on (per chat, or per coding task). Every search and every page
    shows up on screen.
  * Searches go to Burrow's own private search box: SearXNG, running in its own small container next to Burrow
    (started the first time it's needed, downloaded once, about 200 MB). It asks the big search engines for you
    without cookies or an account, and it is set up to keep no log of what you search.
  * Reading a page fetches it from Burrow itself with a plain browser name (nothing about you), and only addresses on
    the public internet: never your PC, your router, your home network or Docker's own addresses.
"""

from __future__ import annotations

import asyncio
import html as htmllib
import ipaddress
import re
import secrets
import socket
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from . import config, sandbox, updater

SEARX_IMAGE = ("searxng/searxng", "latest")
SEARX_NAME = "burrow-search"
SEARX_DIR = config.DATA_DIR / "searxng"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0"
MAX_PAGE = 3 * 1024 * 1024
search_url: str | None = None  # tests point this at a fake search box

SETTINGS_YML = """\
# Written by Burrow: a private search box only Burrow uses.
use_default_settings: true
general:
  debug: false
  instance_name: "Burrow search"
  enable_metrics: false
search:
  safe_search: 0
  formats: [html, json]
server:
  secret_key: "{secret}"
  limiter: false
  public_instance: false
  image_proxy: false
  method: "GET"
outgoing:
  request_timeout: 6.0
"""


class WebError(RuntimeError):
    pass


# ---------- the private search box ----------

class SearchBox:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.state = "off"  # off / starting / ready / error
        self.note = ""

    def status(self) -> dict[str, str]:
        return {"state": self.state, "note": self.note}

    async def ensure(self) -> str:
        """The search box's address, starting (and the first time downloading) it if needed."""
        if search_url:
            return search_url
        if not sandbox.docker_ok():
            raise WebError("Burrow can't reach Docker, so its private search box can't start.")
        async with self.lock:
            url = f"http://{SEARX_NAME}:8080"
            if self.state == "ready" and await self._alive(url):
                return url
            self.state, self.note = "starting", "Starting Burrow's private search box…"
            try:
                await self._start()
                for _ in range(60):
                    if await self._alive(url):
                        self.state, self.note = "ready", ""
                        return url
                    await asyncio.sleep(1)
                raise WebError("Burrow's private search box didn't start. Try again in a minute.")
            except WebError as e:
                self.state, self.note = "error", str(e)
                raise
            except (httpx.HTTPError, OSError) as e:
                self.state, self.note = "error", f"Couldn't start the search box ({e.__class__.__name__})."
                raise WebError(self.note) from e

    async def _alive(self, url: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                return (await c.get(url + "/healthz")).status_code == 200
        except (httpx.HTTPError, OSError):
            return False

    async def _start(self) -> None:
        SEARX_DIR.mkdir(parents=True, exist_ok=True)
        yml = SEARX_DIR / "settings.yml"
        if not yml.exists():
            yml.write_text(SETTINGS_YML.format(secret=secrets.token_hex(24)))
        async with sandbox._docker(timeout=None) as d:
            info = await d.get(f"/containers/{SEARX_NAME}/json")
            if info.status_code == 200:
                if not info.json().get("State", {}).get("Running"):
                    await d.post(f"/containers/{SEARX_NAME}/start")
                return
            img = ":".join(SEARX_IMAGE)
            if (await d.get(f"/images/{img}/json")).status_code != 200:
                self.note = "Downloading Burrow's private search box (once, about 200 MB)…"
                async with d.stream("POST", "/images/create",
                                    params={"fromImage": SEARX_IMAGE[0], "tag": SEARX_IMAGE[1]}) as r:
                    async for _ in r.aiter_lines():
                        pass
                if (await d.get(f"/images/{img}/json")).status_code != 200:
                    raise WebError("Couldn't download the private search box. Check your internet connection.")
            volume = await sandbox._data_volume(d)
            me = (await d.get(f"/containers/{updater.SELF_CONTAINER}/json")).json()
            nets = list((me.get("NetworkSettings") or {}).get("Networks") or {})
            r = await d.post("/containers/create", params={"name": SEARX_NAME}, json={
                "Image": img,
                "Env": ["SEARXNG_BASE_URL=http://burrow-search:8080/"],
                "Labels": {"burrow.search": "1"},
                "HostConfig": {
                    "Mounts": [{"Type": "volume", "Source": volume, "Target": "/etc/searxng",
                                "VolumeOptions": {"Subpath": SEARX_DIR.name}}],
                    "NetworkMode": nets[0] if nets else "bridge",
                    "RestartPolicy": {"Name": "no"},
                    "Memory": 512 * 1024 * 1024,
                    "CapDrop": ["ALL"], "CapAdd": ["CHOWN", "SETGID", "SETUID", "DAC_OVERRIDE"],
                    "SecurityOpt": ["no-new-privileges"],
                    "LogConfig": {"Type": "none", "Config": {}},  # nothing about your searches is kept
                },
            })
            if r.status_code >= 300:
                raise WebError(f"Couldn't start the private search box: {r.text[:200]}")
            await d.post(f"/containers/{SEARX_NAME}/start")

    async def stop(self) -> None:
        if search_url or not sandbox.docker_ok():
            return
        try:
            async with sandbox._docker(timeout=20) as d:
                await d.post(f"/containers/{SEARX_NAME}/stop", params={"t": "3"})
        except (httpx.HTTPError, OSError):
            pass
        self.state = "off"


box = SearchBox()


async def search(query: str, n: int = 6) -> list[dict[str, str]]:
    """[{title, url, snippet}] for a query, from the private search box."""
    query = (query or "").strip()[:300]
    if not query:
        raise WebError("Empty search.")
    url = await box.ensure()
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(url + "/search", params={"q": query, "format": "json", "language": "en"})
    except (httpx.HTTPError, OSError) as e:
        raise WebError(f"The search box didn't answer ({e.__class__.__name__}).") from e
    if r.status_code != 200:
        raise WebError(f"The search box said {r.status_code}.")
    out = []
    for x in (r.json().get("results") or [])[: n * 2]:
        u = str(x.get("url") or "")
        if not u.startswith(("http://", "https://")) or any(o["url"] == u for o in out):
            continue
        out.append({"title": str(x.get("title") or u)[:200], "url": u, "snippet": str(x.get("content") or "")[:400]})
        if len(out) >= n:
            break
    return out


# ---------- reading a page ----------

def _public(host: str) -> bool:
    """Only addresses on the public internet (never this PC, the home network or Docker's own)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            return False
    return bool(infos)


def check_url(url: str) -> str:
    u = urlparse((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise WebError("Only http:// and https:// web addresses can be read.")
    if u.username or u.password:
        raise WebError("Addresses with a user name or password aren't allowed.")
    return u.geturl()


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "iframe", "template"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "section", "article", "table",
             "blockquote", "dd", "dt"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False
        self.pre = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self._in_title = True
        if tag == "pre":
            self.pre += 1
        if tag in self.BLOCK:
            self.out.append("\n")
        if tag in ("h1", "h2", "h3"):
            self.out.append("## ")
        if tag == "li":
            self.out.append("- ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self._in_title = False
        if tag == "pre" and self.pre:
            self.pre -= 1
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
            return
        if self.skip:
            return
        self.out.append(data if self.pre else re.sub(r"\s+", " ", data))


def html_to_text(raw: str) -> tuple[str, str]:
    p = _Text()
    try:
        p.feed(raw)
    except Exception:  # noqa: BLE001 - broken HTML: keep what was read
        pass
    text = "".join(p.out)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return htmllib.unescape(p.title.strip()), text


async def read(url: str, limit: int = 12000) -> dict[str, str]:
    """{url, title, text} of a public web page (text only, at most `limit` characters)."""
    url = check_url(url)
    async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=8), follow_redirects=False,
                                 headers={"User-Agent": UA, "Accept": "text/html,text/plain,application/json;q=0.9,*/*;q=0.5",
                                          "Accept-Language": "en"}) as c:
        for _ in range(6):
            host = urlparse(url).hostname or ""
            if not await asyncio.to_thread(_public, host):
                raise WebError(f"{host} isn't on the public internet, so it won't be opened.")
            try:
                async with c.stream("GET", url) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        url = check_url(urljoin(url, r.headers["location"]))
                        continue
                    if r.status_code >= 400:
                        raise WebError(f"The page answered {r.status_code}.")
                    kind = r.headers.get("content-type", "").lower()
                    if not any(k in kind for k in ("html", "text", "json", "xml")) and kind:
                        raise WebError(f"That address isn't a page to read ({kind.split(';')[0]}).")
                    body = b""
                    async for chunk in r.aiter_bytes():
                        body += chunk
                        if len(body) > MAX_PAGE:
                            break
                    raw = body.decode(r.encoding or "utf-8", errors="replace")
            except httpx.HTTPError as e:
                raise WebError(f"Couldn't open the page ({e.__class__.__name__}).") from e
            if "html" in kind or raw.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
                title, text = html_to_text(raw)
            else:
                title, text = "", raw
            more = "\n… (page cut short)" if len(text) > limit else ""
            return {"url": url, "title": title[:200], "text": text[:limit] + more}
    raise WebError("Too many redirects.")


# ---------- web in normal chats ----------

QUERY_PROMPT = """Today's date is {today}. Your own knowledge stops well before that, so anything about "newest",
"latest", "current" or recent events must be searched.
You decide whether a web search would help answer the user's latest message.
If it needs current facts, news, prices, versions, documentation, or anything you might not know, reply with 1 or 2
short web search queries, one per line, and nothing else. Don't put a year in a query unless the user named that
year (write "latest" instead). If no search is needed (chit-chat, stories, role-play, opinions, things that never
change), reply with exactly: NONE"""

# Pages that are video or sign-in walls: their search snippet is kept, but they aren't opened.
NO_READ = ("youtube.com", "youtu.be", "tiktok.com", "instagram.com", "facebook.com", "x.com", "twitter.com",
           "pinterest.com", "linkedin.com")


def today() -> str:
    from . import autoupdate  # late import: the browser's time zone lives there
    return autoupdate.local_now().strftime("%A %d %B %Y")


def _this_year() -> int:
    from . import autoupdate
    return autoupdate.local_now().year


def _drop_old_years(q: str, question: str) -> str:
    """Models add the year they were trained in ("latest Minecraft 2024"). Past years the user didn't type go."""
    year = _this_year()
    for y in set(re.findall(r"\b(19\d\d|20\d\d)\b", q)):
        if int(y) < year and y not in question:
            q = re.sub(rf"\s*\b{y}\b", "", q)
    return re.sub(r"\s{2,}", " ", q).strip()


def _queries(text: str) -> list[str]:
    out = []
    for line in text.strip().splitlines():
        q = re.sub(r"^\s*(?:[-*\d.)]+\s*)?(?:query\s*\d*\s*:\s*)?", "", line, flags=re.I).strip().strip('"').strip()
        if not q or q.upper().startswith("NONE"):
            continue
        out.append(q[:200])
    return out[:2]


async def research(question: str, recent: list[dict[str, Any]], stream: Any, auto: bool = False):
    """Before a chat reply with Web on: pick searches, run them, read the best pages. Yields
    ("step", id, text, state) as it goes and finally ("found", "", block for the system prompt, "")."""
    # auto: Web wasn't switched on, the AI decides by itself. Then the "deciding" step stays hidden unless it searches.
    if not auto:
        yield ("step", "web", "Deciding whether to search the web", "active")
    last_ai = next((m["content"] for m in reversed(recent) if m["role"] == "assistant"), "")[:1200]
    msgs = [{"role": "system", "content": QUERY_PROMPT.format(today=today())},
            {"role": "user", "content": (f"(The assistant's previous reply, for context: {last_ai})\n\n" if last_ai else "")
                                        + f"Latest message: {question[:3000]}"}]
    got: list[str] = []
    try:
        async for ev in stream(msgs, {"think": False, "max_tokens": 80, "temperature": 0.2}):
            if ev["type"] == "content":
                got.append(ev["text"])
    except Exception as e:  # noqa: BLE001 - the reply can still be written without the web
        if not auto:
            yield ("step", "web", f"Couldn't decide on a search ({e}). Answering without the web.", "error")
        return
    queries = [q for q in dict.fromkeys(_drop_old_years(q, question) for q in _queries("".join(got))) if q]
    if not queries:
        if not auto:
            yield ("step", "web", "No web search needed for this one", "done")
        return
    hits: list[dict[str, str]] = []
    for i, q in enumerate(queries):
        yield ("step", f"web{i}", f"Searching the web for “{q}”", "active")
        try:
            res = await search(q, 5)
        except WebError as e:
            yield ("step", f"web{i}", f"Search failed: {e}", "error")
            continue
        for h in res:
            if all(h["url"] != x["url"] for x in hits):
                hits.append(h)
        yield ("step", f"web{i}", f"Searched “{q}” ({len(res)} results)", "done")
    yield ("step", "web", "Web search", "done")
    if not hits:
        return
    pages: dict[str, str] = {}
    readable = [h for h in hits if not any((urlparse(h["url"]).hostname or "").endswith(d) for d in NO_READ)]
    for h in readable[:3]:
        host = urlparse(h["url"]).hostname or h["url"]
        yield ("step", f"read{len(pages)}", f"Reading {host}", "active")
        try:
            page = await read(h["url"], limit=4500)
            pages[h["url"]] = page["text"]
            yield ("step", f"read{len(pages) - 1}", f"Read {host}", "done")
        except WebError as e:
            yield ("step", f"read{len(pages)}", f"Couldn't read {host}: {e}", "error")
    lines = []
    for n, h in enumerate(hits[:8], 1):
        lines.append(f"[{n}] {h['title']} ({h['url']})\n{h['snippet']}")
        if h["url"] in pages:
            lines.append(f"Page text:\n{pages[h['url']]}")
    block = (f"WEB RESULTS. Today's date is {today()}. These were found on the web just now for the user's latest "
             "message (searched because the question needed current facts).\n"
             "Your own training knowledge is out of date. For anything current (newest versions, recent releases, "
             "news, prices) answer ONLY from these results, even if they disagree with what you remember; the "
             "results win. If they don't clearly answer it, say so instead of guessing. Cite the results you use "
             "like [3], using the numbers below. End with a short Sources list of only the results you cited, each "
             "keeping its SAME number from below (never renumber them 1, 2, 3), like: [3] Title - link\n\n"
             + "\n\n".join(lines))
    yield ("found", "", block, "")
