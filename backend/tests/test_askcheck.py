from pathlib import Path

import pytest


@pytest.fixture()
def ac(monkeypatch):
    from burrow import askcheck, tagger
    names = [("1girl", 0), ("2girls", 0), ("red dress", 0), ("holding sword", 0), ("forest", 0), ("smile", 0)]
    monkeypatch.setattr(tagger, "_load_names", lambda: names)
    return askcheck, tagger


def test_checkable_keeps_known_things(ac):
    askcheck, _ = ac
    got = askcheck.checkable("masterpiece, best quality, (red_dress:1.2), 2girls, holding sword, forest, smile, sparkles")
    assert got == ["red dress", "2girls", "holding sword", "forest"]


def test_score_and_wrong_count(ac, monkeypatch, tmp_path):
    askcheck, tagger = ac
    f = tmp_path / "a.png"
    f.write_bytes(b"x")
    monkeypatch.setattr(tagger, "raw_tags", lambda b: ([("1girl", 0.9), ("2girls", 0.1), ("red_dress", 0.8), ("forest", 0.7)], []))
    sc, missing = askcheck.score(Path(f), ["2girls", "red dress", "holding sword", "forest"])
    assert set(missing) == {"2girls", "holding sword"}
    assert sc == 0.5


def test_only_tag_models(ac):
    askcheck, _ = ac
    assert askcheck.worth_checking({}, "sdxl", True)
    assert not askcheck.worth_checking({}, "flux", False)
    assert not askcheck.worth_checking({"init_image": "x"}, "sdxl", True)
