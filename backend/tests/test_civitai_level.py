"""v0.83.7: Civitai's search refused Burrow's browsing level with a 400 (ZodError). Burrow tries the other way once,
keeps what works, and shows a plain sentence with Civitai's own words folded under Details."""
import asyncio

import httpx


def _setup(monkeypatch, handler):
    from burrow import civitai, config
    monkeypatch.setattr(config, "CIVITAI_RED_ENDPOINT", "https://red.test")
    monkeypatch.setattr(config, "CIVITAI_ENDPOINT", "https://main.test")
    monkeypatch.setattr(civitai, "transport", httpx.MockTransport(handler))
    return civitai


ZOD = '{"error":{"name":"ZodError","message":"[{\\"expected\\":\\"number\\",\\"path\\":[\\"browsingLevel\\"]}]"}}'


def test_level_left_out_when_civitai_refuses_it(monkeypatch):
    seen = []

    def handler(req):
        seen.append(dict(req.url.params))
        if "browsingLevel" in req.url.params:
            return httpx.Response(400, text=ZOD)
        return httpx.Response(200, json={"items": [], "metadata": {}})

    civitai = _setup(monkeypatch, handler)
    civitai.level_mode["send"] = True
    for kind in ("checkpoint", "lora"):
        res = asyncio.run(civitai.search("", kind))
        assert res["items"] == []
    assert civitai.level_mode["send"] is False
    assert "browsingLevel" not in seen[-1]  # remembered: the LoRA search asked only once
    assert len(seen) == 3


def test_level_added_when_civitai_wants_it(monkeypatch):
    def handler(req):
        if "browsingLevel" not in req.url.params:
            return httpx.Response(400, text=ZOD)
        return httpx.Response(200, json={"items": [], "metadata": {}})

    civitai = _setup(monkeypatch, handler)
    civitai.level_mode["send"] = False
    asyncio.run(civitai.search("girl", "lora"))
    assert civitai.level_mode["send"] is True
    civitai.level_mode["send"] = True


def test_refusal_is_a_plain_sentence_with_details(monkeypatch):
    civitai = _setup(monkeypatch, lambda req: httpx.Response(400, text=ZOD))
    try:
        asyncio.run(civitai.search())
    except civitai.CivitaiError as e:
        assert "{" not in str(e) and "turned down" in str(e)
        assert "ZodError" in e.details
    else:
        raise AssertionError("expected CivitaiError")
    civitai.level_mode["send"] = True


def test_changelog_reads_utf8_and_joins_wrapped_lines(tmp_path, monkeypatch):
    """v0.83.7: on Windows the notes showed "â†’" for → and broke sentences at the file's line wraps."""
    from burrow import autoupdate, config, updater
    p = tmp_path / "CHANGELOG.md"
    p.write_bytes("## [0.1.0] – 2026-12-09 · x\n\n- **A.** Models → Get chat models now show\n  two lists.\n"
                  "- B\n".encode("utf-8"))
    monkeypatch.setattr(config, "CHANGELOG_PATH", p)
    monkeypatch.setattr(config, "VERSION", "0.1.0")
    import locale
    monkeypatch.setattr(locale, "getpreferredencoding", lambda *a, **k: "cp1252")
    notes = autoupdate.changelog()[0]["notes"]
    assert "Models → Get chat models now show two lists." in notes and "\n- B" in notes
    assert updater.unwrap("- a\n  b\n  - c") == "- a b\n  - c"
