"""Ben's six-part chat test on v1.3.0: made files were nowhere to be found, a stale plan card, the wrong picture style."""
import pytest
from fastapi.testclient import TestClient



@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c

PAGE = '<artifact id="picker" type="html" title="December 2026 Game Picker">\n<!DOCTYPE html><p>spin</p>\n</artifact>'
DOC = '<file name="Game comparison.docx">\n| Game | Date |\n|---|---|\n| A | Dec 11 |\n</file>'


def test_pages_and_documents_are_in_the_library(client):
    from burrow import artifacts, db, feel, flows, helpful, library, pictures, selfcheck  # noqa: F401
    cid = client.post("/api/conversations", json={}).json()["id"]
    db.add_message(cid, "user", "make them")
    m = db.add_message(cid, "assistant", f"Here.\n\n{DOC}\n\n{PAGE}\n\nDone.")
    got = library.everything()
    page = next(i for i in got["items"] if i["kind"] == "page" and i["title"] == "December 2026 Game Picker")
    assert page["art"] == {"cid": cid, "id": "picker"}
    doc = next(i for i in got["items"] if i["kind"] == "file" and i["title"] == "Game comparison.docx")
    r = client.get(doc["file"])
    assert r.status_code == 200 and r.content[:2] == b"PK"  # a real Word file
    assert client.get(f"/api/library/made/{m['id']}/5").status_code == 404
    assert library.everything("file")["items"] and all(i["kind"] == "file" for i in library.everything("file")["items"])
    assert artifacts.made_files(DOC)[0]["name"] == "Game comparison.docx"


def test_numbered_asks_get_no_plan_card_and_plan_cards_finish():
    from burrow import artifacts, db, feel, flows, helpful, library, pictures, selfcheck  # noqa: F401
    six = "1. What are the 3 biggest games? Search the web.\n2. Make a table.\n3. Draw cover art, and make it cozy."
    assert helpful.jobs_in(six) == []
    assert helpful.jobs_in("draw a cat and then search the web for cat facts")


def test_plan_card_is_marked_started_after_its_reply(client):
    from burrow import artifacts, db, feel, flows, helpful, library, pictures, selfcheck  # noqa: F401
    cid = client.post("/api/conversations", json={}).json()["id"]
    f = flows.create("choice", cid, question="Doing these in order", options=[{"label": "Draw the picture"}],
                     recommended=0, picked=-1, card="plan", result="")
    m = db.add_message(cid, "assistant", "All done.")
    flows.attach_to_reply(cid, m["id"])
    assert flows._all()[f["id"]]["state"] == "done"


def test_asked_style_reaches_the_picture():
    from burrow import artifacts, db, feel, flows, helpful, library, pictures, selfcheck  # noqa: F401
    asked = "3. Draw cover art for the first one, cozy pixel style."
    p = pictures.asked_style(asked, "gothic castle in the snow")
    assert p.startswith("pixel art") and "gothic castle" in p
    assert pictures.asked_style("tell me about pixel art", "a cat") == "a cat"  # no picture asked for
    assert pictures.asked_style(asked, "pixel art castle").count("pixel") == 1


def test_no_search_again_under_made_things_and_new_checks():
    from burrow import artifacts, db, feel, flows, helpful, library, pictures, selfcheck  # noqa: F401
    sourced = "Answer [1].\n\nSources:\n[1] a - https://x"
    assert feel.offer_steps(sourced) == ["Search again with different wording"]
    assert feel.offer_steps(f"## 1\nA\n## 2\nB\n## 3\n{PAGE}\n\nSources:\n[1] a - https://x") == []
    case = next(c for c in selfcheck.bank(everything=True) if c["id"] == "multi-01")
    reply = f"## 1\nGames [1]\n{DOC}\n<picture>gothic castle</picture>\n{PAGE}\n\nSources:\n[1] a - https://x"
    out = selfcheck.check(case["expect"], {"reply": reply, "say": case["say"]}, case)
    assert out["made_whole"]["ok"] and out["no_plan"]["ok"] and out["no_stale_search"]["ok"] and out["style_kept"]["ok"]
    cut = selfcheck.check(["made_whole"], {"reply": '<file name="a.docx">\nhalf'}, case)
    assert not cut["made_whole"]["ok"]
