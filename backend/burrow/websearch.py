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
import time
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

from . import config, sandbox, updater

SEARX_IMAGE = ("searxng/searxng", "latest")
SEARX_NAME = "burrow-search"
SEARX_DIR = config.DATA_DIR / "searxng"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0"
# v0.83.3: Wikipedia and Wikimedia Commons refuse (403) browser look-alikes; their rules ask apps to name themselves
BOT_UA = "Burrow/0.83 (https://github.com/TheBenPsych/Burrow; local desktop app) httpx"
BOT_UA_HOSTS = ("wikipedia.org", "wikimedia.org", "wikidata.org", "wiktionary.org")


def ua_for(host: str) -> str:
    return BOT_UA if (host or "").endswith(BOT_UA_HOSTS) else UA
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
    if not search_url and not sandbox.docker_ok():  # the desktop app (no Docker): ask DuckDuckGo directly
        return await _duckduckgo(query, n)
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


DDG_URL = "https://html.duckduckgo.com/html/"
DDG_GAP = 1.0  # seconds between two searches
_ddg_last = [0.0]
_DDG_LINK = re.compile(r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_DDG_SNIP = re.compile(r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>', re.S)


def _plain(fragment: str) -> str:
    return " ".join(htmllib.unescape(re.sub(r"<[^>]+>", "", fragment)).split())


def parse_duckduckgo(page: str, n: int) -> list[dict[str, str]]:
    links = _DDG_LINK.findall(page)
    snips = _DDG_SNIP.findall(page)
    out: list[dict[str, str]] = []
    for i, (href, title) in enumerate(links):
        href = htmllib.unescape(href)
        if "uddg=" in href:  # DuckDuckGo's own redirect: the real address is inside
            href = (parse_qs(urlparse(href).query).get("uddg") or [""])[0]
        if href.startswith("//"):
            href = "https:" + href
        if not href.startswith(("http://", "https://")) or "duckduckgo.com/y.js" in href or \
                any(o["url"] == href for o in out):
            continue  # ads and repeats
        out.append({"title": _plain(title)[:200] or href, "url": href,
                    "snippet": _plain(snips[i])[:400] if i < len(snips) else ""})
        if len(out) >= n:
            break
    return out


async def _duckduckgo(query: str, n: int) -> list[dict[str, str]]:
    """v0.33.6: web search without Docker. Only the search words go to DuckDuckGo (no cookies, no account), the same
    as the private search box sends on to its search sites. The full private search box comes to the desktop app
    in v0.34."""
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True,
                                     headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}) as c:
            for attempt in range(3):  # v0.83.3 a moment apart, and again after "202, try again" (Ben's check)
                slot = _ddg_last[0] = max(time.monotonic(), _ddg_last[0] + DDG_GAP)  # this search's turn
                await asyncio.sleep(max(0.0, slot - time.monotonic()))
                r = await c.post(DDG_URL, data={"q": query, "kl": "us-en"})
                if r.status_code != 202:
                    break
                await asyncio.sleep(1.5 * (attempt + 1))
    except (httpx.HTTPError, OSError) as e:
        raise WebError(f"Web search didn't answer ({e.__class__.__name__}). Check your internet connection.") from e
    if r.status_code != 200:
        raise WebError(f"Web search said {r.status_code}. Try again in a minute.")
    return parse_duckduckgo(r.text, n)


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
                async with c.stream("GET", url, headers={"User-Agent": ua_for(host)}) as r:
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
If it needs current facts, news, prices, versions, known problems with a specific product, car or device (make,
model and year: search its known issues, recalls and service bulletins), documentation, code for a particular library, game, mod loader
or version (their APIs change often), or anything you might not know for sure, reply with 1 or 2 short web search
queries, one per line, and nothing else. When unsure, search. If the user asks to look something up or check online,
always search. Don't put a year in a query unless the user named that
year (write "latest" instead). If the latest message asks to search again, write different queries (other words,
names of the people or groups involved) for the earlier question it refers to. Write only the queries themselves: no
labels, headings or notes.{where} If no search is needed (chit-chat, stories, role-play, opinions, things that never
change, sums and unit conversions you can work out, well-known explanations, writing or rewriting the user's own
text, changing a recipe or answer you already gave), reply with exactly: NONE"""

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


def _queries(text: str, most: int = 2) -> list[str]:
    out = []
    for line in text.strip().splitlines():
        q = re.sub(r"^\s*(?:[-*\d.)]+\s*)?(?:query\s*\d*\s*:\s*)?", "", line, flags=re.I).strip().strip('"').strip()
        # v0.83.2 Ben's chat check: the model copied the prompt's words ("NEW queries:", "NEW searches for …")
        q = re.sub(r"^(new|different|other)\s+(search(es)?|quer(y|ies))\b\s*(for)?\s*:?\s*", "", q, flags=re.I).strip()
        if q.upper() in ("NEW", "NEW:", "QUERIES", "QUERIES:"):
            continue
        q = re.sub(r"^(search(es)?|quer(y|ies))\s*(for)?\s*:\s*", "", q, flags=re.I).strip().strip('"').rstrip(".").strip()
        if not q or q.upper().startswith("NONE") or q.endswith(":") or len(q) < 3:
            continue
        out.append(q[:200])
    return out[:most]


CHECK = re.compile(r"^\s*(are you sure|is that (right|true|correct|still true)|really\b|double.?check|verify|"
                   r"(can you |please )?check (it |that |this )?(online|on the web|again))", re.I)
AGAIN = re.compile(r"^\s*(please\s+)?(search|look|try|check|dig)\b.{0,30}\b(again|harder|more|deeper|different (wording|words)|"
                   r"other (words|wording))\b|^\s*(try|search) again\b", re.I)

# v0.90.6 (Ben's ninth check: "what about the deluxe one" after Ninja Creami reviews ran no search, and the reply said
# the search found nothing new): a short follow-up to an answer built from web results searches again, with the
# earlier question for context.
FOLLOW_ON = re.compile(r"^\s*(and |ok |okay |so |but )?(what about|how about|and the|what of|same for|same but|"
                       r"compare (it|that|them) (to|with)|vs\.?|versus)\b", re.I)


def follow_on(question: str, recent: list[dict[str, Any]]) -> str:
    """ "what about the deluxe one" after a sourced answer -> the earlier question plus this one ("" otherwise)."""
    if not FOLLOW_ON.search(question or "") or len((question or "").split()) > 14:
        return ""
    last_ai = next((m["content"] for m in reversed(recent) if m["role"] == "assistant"), "") or ""
    if not re.search(r"^\s*(\*\*)?sources?(\*\*)?\s*:|\[\d+\]", last_ai, re.I | re.M):
        return ""
    earlier = [m["content"] for m in recent if m["role"] == "user" and m["content"].strip() != question.strip()]
    return f"{earlier[-1][:300]} {question}" if earlier else ""


_TOPIC_SKIP = {"look", "find", "search", "check", "tell", "what", "which", "when", "where", "how", "who", "why", "the",
               "a", "an", "is", "are", "for", "me", "please", "can", "could", "you", "up", "about", "reviews", "review",
               "i", "my", "best", "good", "should", "do", "does", "get", "buy"}


def topic_of(text: str) -> str:
    """The thing an earlier question was about: its run of capitalised words ("Ninja Creami"), else its last few
    plain words. "" when there's nothing to keep."""
    runs = re.findall(r"(?:\b(?=[\w'+-]*[A-Z])[\w'+-]+(?:\s+|$)){1,4}", text or "")
    runs = [" ".join(w for w in r.split() if w.lower() not in _TOPIC_SKIP) for r in runs]
    runs = [r for r in runs if r]
    if runs:
        return max(runs, key=len)
    words = [w for w in re.findall(r"[\w'+-]+", (text or "").lower()) if w not in _TOPIC_SKIP]
    return " ".join(words[-3:])


# v0.91.2 (Ben's 12th check: "Narrow it down for a specific size or room" after 4K TV deals searched TV sizes with no
# "4K" or "deals"): short follow-ups that point back at the last answer keep its topic too.
_VAGUE_FOLLOW = re.compile(r"^\s*(narrow (it|that|them|this) down|dig (into|deeper)|go deeper|which (one|of (them|those|these))|any (cheaper|better|other)|"
                           r"(show|give) me (more|others|cheaper|the best)|more (like|on) (that|this|those)|"
                           r"(the )?(cheapest|best) (one|of them))\b|\b(that one|this one|those ones|these ones)\b", re.I)


def keep_topic(queries: list[str], question: str, recent: list[dict[str, Any]]) -> list[str]:
    """v0.91.1 (Ben's chat check: "what about the deluxe one" after Ninja Creami reviews searched "What is the price
    range for the Deluxe 11-in-1 model?", no brand at all): a follow-on's searches keep the earlier question's topic."""
    if not queries or not (FOLLOW_ON.search(question or "") or _VAGUE_FOLLOW.search(question or "")) \
            or len((question or "").split()) > 14:
        return queries
    earlier = [m["content"] for m in recent if m["role"] == "user" and m["content"].strip() != (question or "").strip()]
    topic = topic_of(earlier[-1][:300]) if earlier else ""
    if not topic:
        return queries
    keys = [w.lower() for w in topic.split() if len(w) > 2]
    return [q if any(k in q.lower() for k in keys) else f"{topic} {q}" for q in queries]


def _fallback_query(question: str) -> str:
    """When you asked for a search outright but the AI suggested none: search your own words, minus the asking."""
    question = question.split("\n(The user asked", 1)[0]
    q = re.sub(r"\b(please|can you|could you|check online|look (it |this |that )?up|search( the web)?( for)?|google|"
               r"online|on the web|for me)\b", " ", question, flags=re.I)
    q = re.sub(r"^(for|about|on)\s+", "", " ".join(q.split()), flags=re.I)
    return q[:150] or question[:150]


async def research(question: str, recent: list[dict[str, Any]], stream: Any, auto: bool = False,
                   force: bool = False):
    """Before a chat reply with Web on: pick searches, run them, read the best pages. Yields
    ("step", id, text, state) as it goes and finally ("found", "", block for the system prompt, "")."""
    # auto: Web wasn't switched on, the AI decides by itself. Then the "deciding" step stays hidden unless it searches.
    if not auto:
        yield ("step", "web", "Deciding whether to search the web", "active")
    last_ai = next((m["content"] for m in reversed(recent) if m["role"] == "assistant"), "")[:1200]
    # v0.82.0 "Search again with different wording" (a next-step button) is about the EARLIER question: search that,
    # with new words, never the button's own text (Ben's test searched for "again" and got a thesaurus).
    if AGAIN.search(question):
        earlier = [m["content"] for m in recent if m["role"] == "user" and m["content"].strip() != question.strip()]
        if earlier:
            question = (f"{earlier[-1][:1500]}\n(The user asked to search again for this with different words: "
                        f"{question[:200]})")
    elif CHECK.search(question) and len(question.split()) <= 12:
        # v0.83.4 "are you sure? check online" checks the EARLIER answer (Ben's check searched "are you sure?")
        earlier = [m["content"] for m in recent if m["role"] == "user" and m["content"].strip() != question.strip()]
        if earlier:
            question = f"{earlier[-1][:1500]}\n(The user asked to check this online: {question[:200]})"
    from . import context, modes  # v0.83.3 Ben's check searched UK and Australian passport prices for a US user
    where = context.region()
    # v0.83.4 the place goes BEFORE the "reply NONE" line: after it, the small helper model answered NONE far more often
    msgs = [{"role": "system", "content": QUERY_PROMPT.format(today=today(), where=(
                f" The user is in {where}: for prices, rules, stores and services, search for {where} unless they "
                "named another place." if where else ""))},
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
    said = "".join(got)
    queries = [q for q in dict.fromkeys(_drop_old_years(q, question) for q in _queries(said)) if q]
    # v0.83.4 Ben's second check: news, prices and deals got no search at all. The helper wrote only a label ("NEW
    # queries:") or said NONE to "who won last night". Then Burrow searches the question's own words: when you asked,
    # when the question is plainly about current facts, or when the helper wanted a search but wrote no usable query.
    wanted = bool(said.strip()) and "NONE" not in said.upper()
    if not queries and (force or wanted or modes.current_facts(question)):
        queries = [_fallback_query(question)]
    if not queries and follow_on(question, recent):
        queries = [_fallback_query(follow_on(question, recent))]
    queries = keep_topic(queries, question, recent)
    from . import selfhelp  # v1.2.3 a question about Burrow searches only for the other thing it names
    me = selfhelp.about_self(question.split("\n(The user", 1)[0])
    if me:
        queries = [q for q in dict.fromkeys(selfhelp.strip_name(q) for q in queries) if q]
    if not queries:
        if not auto:
            yield ("step", "web", "No web search needed for this one", "done")
        return
    hits: list[dict[str, str]] = []
    why = modes.web_why(question.split("\n(The user", 1)[0], asked=force or not auto)
    for i, q in enumerate(queries):
        yield ("step", f"web{i}", f"Searching the web for “{q}”" + (f", {why}" if i == 0 else ""), "active")
        try:
            res = await search(q, 5)
        except WebError as e:
            yield ("step", f"web{i}", f"Search failed: {e}", "error")
            continue
        for h in res:
            if all(h["url"] != x["url"] for x in hits):
                hits.append(h)
        yield ("step", f"web{i}", f"Searched “{q}” ({len(res)} results)", "done")
    # v0.82.0 like Claude: when the first searches found little that fits, search again with other words by itself
    # (Ben's test: one search found nothing, and the reply asked him to reword it or switch Web to Always).
    if weak(hits, question):
        tried = ", ".join(f"“{q}”" for q in queries)
        seen = "\n".join(f"- {h['title']}" for h in hits[:6]) or "(nothing)"
        try:
            again = await _ask(stream, RETRY_PROMPT.format(today=today()),
                               f"Question: {question[:1500]}\nAlready searched: {tried}\nFound:\n{seen}", 80)
        except Exception:  # noqa: BLE001
            again = ""
        more = [q for q in dict.fromkeys(_drop_old_years(q, question) for q in _queries(again, 3))
                if q and q not in queries]
        for i, q in enumerate(more, len(queries)):
            yield ("step", f"web{i}", f"Searching again for “{q}”", "active")
            try:
                res = await search(q, 5)
            except WebError as e:
                yield ("step", f"web{i}", f"Search failed: {e}", "error")
                continue
            for h in res:
                if all(h["url"] != x["url"] for x in hits):
                    hits.append(h)
            yield ("step", f"web{i}", f"Searched “{q}” ({len(res)} results)", "done")
        queries += more
    yield ("step", "web", "Web search", "done")
    hits = rank(hits, question)
    if me:  # results about other things called Burrow aren't this app
        hits = [h for h in hits if not re.search(r"burrow", f"{h['title']} {h['url']}", re.I)
                or "thebenpsych" in h["url"].lower()]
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
             "results win. Compare every date in them with today's date: something dated before today has already happened "
             "(never call it upcoming). Keep official news (the maker's own site or announcements) apart from leaks, "
             "rumors and speculation, and label those as unconfirmed; prefer official sources when they disagree. "
             "If they don't clearly answer it, give what they do show, then say plainly what's still unknown; "
             "never ask the user to reword the question or change a setting (Burrow already searched again by itself). Cite the results you use "
             "like [3], using the numbers below. End with a short Sources list of only the results you cited, each "
             "keeping its SAME number from below (never renumber them 1, 2, 3), like: [3] Title - link\n"
             "Results don't make the answer longer: give only the few points that answer the question (an everyday "
             "question gets about 150 words before the Sources list).\n\n"
             + "\n\n".join(lines))
    yield ("found", "", block, "")


_HIT = re.compile(r"^\[(\d+)\] (.+?) \((https?://[^\s)]+)\)$", re.M)


def has_hits(block: str) -> bool:
    return bool(_HIT.search(block or ""))


def add_sources(reply: str, block: str, question: str = "") -> str:
    """v0.82.0 every answer from the web shows where it came from: if the reply left out its Sources list, Burrow adds
    one (the sources it cited, or else the top results), with the same numbers as in the results."""
    hits = {int(n): (t, u) for n, t, u in _HIT.findall(block or "")}
    if not hits or re.search(r"(?im)^\W*sources\W*:?\W*$|^\*\*sources:?\*\*|^#+\s*sources", reply or ""):
        return drop_stray(renumber(reply)) if hits else reply
    cited = [int(n) for n in dict.fromkeys(re.findall(r"\[(\d{1,2})\]", reply or "")) if int(n) in hits]
    use = cited or [n for n in sorted(hits) if not question or relevance({"title": hits[n][0]}, question) > 0][:4]
    if not use:
        return reply
    return drop_stray(renumber(reply.rstrip() + "\n\n**Sources**\n"
                               + "\n".join(f"[{n}] [{hits[n][0][:90]}]({hits[n][1]})" for n in use)))


_SOURCES_HEAD = re.compile(r"(?im)^\W*\**sources:?\**:?\W*$|^#+\s*sources\W*$")


def drop_stray(reply: str) -> str:
    """v1.2.3 (Ben's screenshot: "[4]" in the text, but the Sources list stopped at 3): a citation number with no
    line in the Sources list is taken out of the text."""
    if not reply or "```" in reply:
        return reply
    m = _SOURCES_HEAD.search(reply)
    if not m:
        return reply
    body, tail = reply[:m.start()], reply[m.start():]
    listed = {int(n) for n in re.findall(r"(?m)^\W*\[(\d{1,2})\]", tail)}
    if not listed:
        return reply
    body = re.sub(r" ?\[(\d{1,2})\]", lambda x: x.group(0) if int(x.group(1)) in listed else "", body)
    return body + tail


def renumber(reply: str) -> str:
    """v0.83.3 like Claude: the sources an answer cites are numbered 1, 2, 3 in the order it cites them (Ben's check
    showed [6], [7], [8]: the numbers of the search results). Citations and the Sources list change together."""
    if not reply or "```" in reply:
        return reply
    order = list(dict.fromkeys(int(n) for n in re.findall(r"\[(\d{1,2})\]", reply)))
    if not order or order == list(range(1, len(order) + 1)):
        return reply
    new = {old: i for i, old in enumerate(order, 1)}
    out = re.sub(r"\[(\d{1,2})\]", lambda m: f"[{new.get(int(m.group(1)), int(m.group(1)))}]", reply)
    parts = re.split(r"(?im)(^\W*\**sources:?\**:?\W*$)", out, maxsplit=1)
    if len(parts) == 3:  # the Sources list in number order
        lines = parts[2].strip("\n").splitlines()
        def key(ln: str) -> int:
            m = re.match(r"\W*\[(\d{1,2})\]", ln)
            return int(m.group(1)) if m else 999
        if all(key(ln) < 999 for ln in lines if ln.strip()):
            parts[2] = "\n" + "\n".join(sorted((ln for ln in lines if ln.strip()), key=key))
        out = "".join(parts)
    return out


RETRY_PROMPT = """Today's date is {today}. A web search for the question below found little that fits. Write up to 3 NEW,
different web search queries that are more likely to find it: other words, the names of the people, groups or
products involved, broader or simpler phrasing, a news angle. One per line, nothing else. Don't repeat the old
queries and don't add a year the question didn't name."""

_STOP = set("the a an and or of to in on for with is are was were be been do does did have has had will would can could "
            "what who when where which why how this that these those there their they them it its about after before "
            "come came when you your me my i we our us any some recent big".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", (text or "").lower()) if w not in _STOP}


def relevance(h: dict[str, str], question: str) -> int:
    """How many real words of the question a result's title and snippet share."""
    return len(_words(question.split("\n(The user asked", 1)[0]) & _words(h.get("title", "") + " " + h.get("snippet", "")))


def rank(hits: list[dict[str, str]], question: str) -> list[dict[str, str]]:
    """v0.83.3 (Ben's chat check): best-fitting results first, and results that share no word with the question
    dropped when others fit (a bad query once put Excel help pages first, and they were read and cited)."""
    scored = [(relevance(h, question), i, h) for i, h in enumerate(hits)]
    if any(sc for sc, _, _ in scored):
        scored = [x for x in scored if x[0] > 0]
    return [h for _, _, h in sorted(scored, key=lambda x: (-x[0], x[1]))]


def weak(hits: list[dict[str, str]], question: str) -> bool:
    """Few results, or none of the top ones shares two real words with the question."""
    if len(hits) < 2:
        return True
    want = _words(question.split("\n(The user asked", 1)[0])
    if not want:
        return False
    need = 1 if len(want) <= 3 else 2
    return not any(len(want & _words(h.get("title", "") + " " + h.get("snippet", ""))) >= need for h in hits[:5])


# ---------- Research mode (v0.23.0) ----------
# Like Claude's Research: plan several searches from different angles, read many pages, look for gaps and search
# once more, then write a structured report with numbered citations. Slower (a few minutes) but much more thorough.

PLAN_PROMPT = """Today's date is {today}. You are planning web research to answer the user's question thoroughly.
Write 4 short, different web search queries that together cover the question from different angles (facts, recent
news, expert explanations, comparisons, official sources). One per line, nothing else. Don't put a year in a query
unless the user named it."""

GAP_PROMPT = """Today's date is {today}. You are doing web research for the question below. Here is what was found so
far (titles and snippets). What important part of the question is still not covered? Reply with up to 2 new, short
web search queries, one per line, and nothing else. If everything important is covered, reply with exactly: NONE"""

REPORT_RULES = ("RESEARCH RESULTS. Today's date is {today}. You researched the user's question on the web just now "
                "({n_q} searches, {n_p} pages read). Write a clear research report from these sources:\n"
                "- Start with a # title naming the topic, then a short summary (2 to 4 sentences) that answers the "
                "question directly.\n"
                "- Then sections with ## headings for the main points, in plain words.\n"
                "- Where sources disagree or are unsure, say so.\n"
                "- Your own training knowledge is out of date: for anything current, the sources win.\n"
                "- Cite sources like [3] right after the facts they support, using the numbers below.\n"
                "- End with a Sources list of only the sources you cited, each keeping its SAME number "
                "(never renumber them), like: [3] Title - link\n\n")


# v0.97.0: research that weighs both sides. A question with more than one fair answer (should I, is it worth it,
# A vs B, does it really work, pros and cons) gets searches for each side and a report that weighs them.
TWO_SIDED = re.compile(
    r"\b(should (i|we|you)|is it (worth|safe|good|bad|true|a good idea)|worth it|good idea|bad idea|pros and cons|"
    r"for and against|vs\.?|versus|better than|or (should|is|are)|does .{1,40} (really |actually )?work|"
    r"is .{1,40} (really |actually )?(true|safe|healthy|harmful|bad|good|effective|a scam)|debate|controversial|"
    r"argument|myth|overrated|underrated|both sides|which is better|recommend .{1,30} or)\b", re.I)

SIDES_PLAN = """Today's date is {today}. The user's question has more than one fair answer. Plan web research that
looks at every side fairly. Write 4 short web search queries, one per line, nothing else:
1. a query finding evidence or reasons FOR (or for the first option)
2. a query finding evidence or reasons AGAINST (or for the other option)
3. a query finding expert reviews, studies or official guidance
4. a query finding real people's experiences or known problems
Don't put a year in a query unless the user named it."""

SIDES_RULES = ("- This question has more than one fair answer. After the summary, use these ## sections: "
               "\"The case for\" (or the first option), \"The case against\" (or the other option), \"Where they "
               "agree\", and \"What tips it\" (which side the better sources back and why, or what about the "
               "user's own situation decides it). Give each side its strongest points, not a straw man. Say how "
               "strong each side's sources are (study, expert, official, company selling it, one person's story).\n")


def both_sides(question: str) -> bool:
    from . import db
    return db.get_setting("both_sides", True) is not False and bool(TWO_SIDED.search(question[:600]))


async def _ask(stream: Any, system: str, user: str, max_tokens: int = 120) -> str:
    got: list[str] = []
    async for ev in stream([{"role": "system", "content": system}, {"role": "user", "content": user}],
                           {"think": False, "max_tokens": max_tokens, "temperature": 0.3}):
        if ev["type"] == "content":
            got.append(ev["text"])
    return "".join(got)


def _lines(text: str, most: int) -> list[str]:
    out = []
    for line in text.strip().splitlines():
        q = re.sub(r"^\s*(?:[-*\d.)]+\s*)?(?:query\s*\d*\s*:\s*)?", "", line, flags=re.I).strip().strip('"').strip()
        if q and not q.upper().startswith("NONE"):
            out.append(q[:200])
    return out[:most]


async def deep_research(question: str, stream: Any, room_chars: int = 24000):
    """Yields ("step", id, text, state) and finally ("found", "", block, "") like research(). room_chars: how much
    page text fits in the model's memory next to the chat and the report."""
    sides = both_sides(question)
    yield ("step", "plan", "Planning the research (looking at both sides)" if sides else "Planning the research", "active")
    try:
        queries = _lines(await _ask(stream, (SIDES_PLAN if sides else PLAN_PROMPT).format(today=today()),
                                    f"Question: {question[:3000]}"), 4)
    except Exception as e:  # noqa: BLE001
        yield ("step", "plan", f"Couldn't plan the research ({e}). Answering without the web.", "error")
        return
    queries = [q for q in dict.fromkeys(_drop_old_years(q, question) for q in queries) if q] or [question[:200]]
    yield ("step", "plan", f"Planned {len(queries)} searches" + (", for and against" if sides else ""), "done")

    hits: list[dict[str, str]] = []
    done_q: list[str] = []

    async def run(qs: list[str]):
        for q in qs:
            sid = f"rs{len(done_q)}"
            done_q.append(q)
            yield ("step", sid, f"Searching “{q}”", "active")
            try:
                res = await search(q, 6)
            except WebError as e:
                yield ("step", sid, f"Search failed: {e}", "error")
                continue
            new = [h for h in res if all(h["url"] != x["url"] for x in hits)]
            hits.extend(new)
            yield ("step", sid, f"Searched “{q}” ({len(new)} new results)", "done")

    async for ev in run(queries):
        yield ev
    for rnd in range(2 if room_chars >= 20000 else 1):  # v0.42.0: a second look for gaps when there's room
        if not hits:
            break
        gid = "gaps" if rnd == 0 else f"gaps{rnd}"
        yield ("step", gid, "Looking for gaps" if rnd == 0 else "Checking what's still missing", "active")
        seen = "\n".join(f"- {h['title']}: {h['snippet'][:160]}" for h in hits[:24])
        try:
            more = _lines(await _ask(stream, GAP_PROMPT.format(today=today()),
                                     f"Question: {question[:2000]}\n\nFound so far:\n{seen}"), 2)
        except Exception:  # noqa: BLE001 - what was found is enough
            more = []
        more = [q for q in (_drop_old_years(q, question) for q in more) if q and q not in done_q]
        yield ("step", gid, f"Searching {len(more)} more angles" if more else "The searches cover the question", "done")
        if not more:
            break
        async for ev in run(more):
            yield ev
    if not hits:
        yield ("step", "plan", "Nothing found on the web. Answering from what the AI knows.", "error")
        return

    readable = [h for h in hits if not any((urlparse(h["url"]).hostname or "").endswith(d) for d in NO_READ)]
    want = max(3, min(10, room_chars // 3000))
    per_page = max(1500, min(5000, room_chars // want))
    pages: dict[str, str] = {}
    tried = 0
    queue = readable[:want + 4]
    while queue and len(pages) < want:  # v0.42.0: three pages at a time, so research is quicker
        batch, queue = queue[:min(3, want - len(pages))], queue[min(3, want - len(pages)):]
        sids = []
        for h in batch:
            tried += 1
            sids.append(f"rr{tried}")
            yield ("step", sids[-1], f"Reading {urlparse(h['url']).hostname or h['url']}", "active")
        got = await asyncio.gather(*(read(h["url"], limit=per_page) for h in batch), return_exceptions=True)
        for h, sid, page in zip(batch, sids, got):
            host = urlparse(h["url"]).hostname or h["url"]
            if isinstance(page, dict) and page.get("text"):
                pages[h["url"]] = page["text"]
                yield ("step", sid, f"Read {host}", "done")
            else:
                yield ("step", sid, f"Couldn't read {host}: {page if isinstance(page, Exception) else 'empty page'}", "error")
    lines = []
    for n, h in enumerate(hits[:20], 1):
        lines.append(f"[{n}] {h['title']} ({h['url']})\n{h['snippet']}")
        if h["url"] in pages:
            lines.append(f"Page text:\n{pages[h['url']]}")
    yield ("step", "write", f"Writing the report from {len(pages)} pages", "done")
    rules = REPORT_RULES.format(today=today(), n_q=len(done_q), n_p=len(pages))
    if sides:
        rules = rules.replace("- Cite sources", SIDES_RULES + "- Cite sources", 1)
    yield ("found", "", rules + "\n\n".join(lines), "")
