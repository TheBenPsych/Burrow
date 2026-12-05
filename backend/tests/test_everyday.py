import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from burrow.main import app
    with TestClient(app) as c:
        yield c


def test_parse_when():
    from datetime import datetime

    from burrow.everyday import parse_when
    now = datetime(2026, 12, 2, 10, 0)  # a Wednesday
    assert parse_when("tomorrow 9am", now) == ("2026-12-03T09:00", False)
    assert parse_when("friday at 6pm", now) == ("2026-12-04T18:00", False)
    assert parse_when("wednesday", now) == ("2026-12-09T00:00", True)
    assert parse_when("in 2 hours", now) == ("2026-12-02T12:00", False)
    assert parse_when("2026-12-24 18:30", now) == ("2026-12-24T18:30", False)
    assert parse_when("today 12am", now) == ("2026-12-02T00:00", False)
    with pytest.raises(ValueError):
        parse_when("whenever", now)


def test_calendar_todos_ics_and_reminders(client):
    from datetime import datetime, timedelta

    from burrow import everyday
    soon = (datetime.now() + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M")
    e = client.post("/api/everyday/events", json={"title": "Dentist, top floor", "start": soon, "remind_min": 15}).json()
    assert e["title"] == "Dentist, top floor" and not e["all_day"]
    assert any(x["id"] == e["id"] for x in everyday.due_reminders())
    assert not any(x["id"] == e["id"] for x in everyday.due_reminders())  # only once
    month = e["start"][:7]
    cal = client.get(f"/api/everyday/calendar?month={month}").json()
    assert any(x["id"] == e["id"] for x in cal["events"])
    ics = client.get("/api/everyday/calendar.ics").text
    assert "SUMMARY:Dentist\\, top floor" in ics
    client.delete(f"/api/everyday/events/{e['id']}")
    n = client.post("/api/everyday/calendar/import", json={"text": ics}).json()["added"]
    assert n >= 1
    t = client.post("/api/everyday/todos", json={"text": "Buy milk", "list": "Shopping"}).json()
    client.put(f"/api/everyday/todos/{t['id']}", json={"done": True})
    assert any(x["id"] == t["id"] and x["done"] for x in client.get("/api/everyday/calendar").json()["todos"])
    client.post("/api/everyday/todos/clear-done")
    assert not any(x["id"] == t["id"] for x in client.get("/api/everyday/calendar").json()["todos"])


def test_spending(client):
    r = client.post("/api/everyday/spending", json={"day": "2026-11-03", "shop": "Market", "total": 12.5, "category": "food"}).json()
    assert r["category"] == "Food"
    m = client.get("/api/everyday/spending?month=2026-11").json()
    assert m["total"] >= 12.5 and m["by_category"]["Food"] >= 12.5
    assert "Market" in client.get("/api/everyday/spending.csv").text
    client.delete(f"/api/everyday/spending/{r['id']}")


def test_chat_tools_and_writers(client, monkeypatch):
    import asyncio

    from burrow import agent, everyday
    assert "add_to_calendar" in agent.ACTIONS and "add_to_list" in agent.ACTIONS
    out = asyncio.run(everyday._a_todo({"items": ["eggs", "bread"], "list": "Shopping"}, {}))
    assert "Added 2" in out
    out = asyncio.run(everyday._a_event({"title": "Call mum", "when": "tomorrow 6pm"}, {}))
    assert "Call mum" in out

    async def fake_ask(system, user, images=None, max_tokens=2000, temp=0.5):
        if "JSON" in system:
            return '```json\n{"shop": "Corner shop", "date": "2026-11-30", "total": 7.2, "category": "Food", "items": [{"name": "Milk", "price": 1.2}]}\n```'
        if "emails" in system:
            return "Subject: Thursday works\n\nHi Sam,\n\nThursday is great.\n\nBen"
        return "## Day 1\nCastle\n## Day 2\nMuseum\n\nSHOPPING: rice, onions"
    monkeypatch.setattr(everyday, "ask", fake_ask)
    r = client.post("/api/everyday/write/receipt", json={"fields": {"text": "MILK 1.20 TOTAL 7.20"}}).json()
    assert r["extra"]["receipt"]["total"] == 7.2
    m = client.post("/api/everyday/write/meals", json={"fields": {"have": "eggs"}}).json()
    assert m["extra"]["shopping"] == ["rice", "onions"] and "SHOPPING" not in m["text"]
    e = client.post("/api/everyday/write/email", json={"fields": {"want": "yes to thursday"}}).json()
    assert e["extra"]["subject"] == "Thursday works" and e["text"].startswith("Hi Sam")
    t = client.post("/api/everyday/write/trip", json={"fields": {"where": "Edinburgh"}}).json()
    assert t["extra"]["days"] == 2
    assert client.post("/api/everyday/trip-to-calendar", json={"id": t["id"], "start": "2027-04-01"}).json()["added"] == 2
    f = client.get(f"/api/everyday/docs/{t['id']}/file?fmt=docx")
    assert f.status_code == 200 and f.content[:2] == b"PK"
    assert client.post("/api/everyday/write/job", json={"fields": {}}).status_code == 400
    assert client.post("/api/everyday/write/nope", json={"fields": {}}).status_code == 404
