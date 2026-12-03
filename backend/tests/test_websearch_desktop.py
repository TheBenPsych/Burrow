"""v0.33.6: web search in the desktop app (no Docker) asks DuckDuckGo directly."""
import asyncio

PAGE = '''
<div class="result results_links"><a rel="nofollow" class="result__a"
 href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fpage%3Fa%3D1&amp;rut=x">Example &amp; <b>Page</b></a>
<a class="result__snippet" href="x">The <b>first</b> result.</a></div>
<div class="result"><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Ad</a>
<a class="result__snippet" href="x">An ad.</a></div>
<div class="result"><a class="result__a" href="https://other.org/">Other</a>
<a class="result__snippet" href="x">Second.</a></div>
'''


def test_parse_duckduckgo_results():
    from burrow import websearch  # inside: Burrow's settings must load after the test folders are set
    got = websearch.parse_duckduckgo(PAGE, 5)
    assert got[0] == {"title": "Example & Page", "url": "https://example.com/page?a=1", "snippet": "The first result."}
    assert [g["url"] for g in got] == ["https://example.com/page?a=1", "https://other.org/"]


def test_search_without_docker_uses_duckduckgo(monkeypatch):
    from burrow import websearch
    monkeypatch.setattr(websearch, "search_url", "")
    monkeypatch.setattr(websearch.sandbox, "docker_ok", lambda: False)

    async def fake(query, n):
        return [{"title": "t", "url": "https://a.b/", "snippet": query}]
    monkeypatch.setattr(websearch, "_duckduckgo", fake)
    assert asyncio.run(websearch.search("hello"))[0]["snippet"] == "hello"
