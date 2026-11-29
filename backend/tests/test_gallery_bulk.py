import io
import zipfile

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from burrow import main
    with TestClient(main.app) as c:
        yield c


def _pic(name: str) -> dict:
    from burrow import config, db
    config.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    (config.GALLERY_DIR / name).write_bytes(b"\x89PNG fake " + name.encode())
    return db.add_image(name, 64, 64, f"bulk test {name}", {"seed": 1})


def test_bulk_favorite_tag_zip_delete(client):
    a, b, c = _pic("bulk-a.png"), _pic("bulk-b.png"), _pic("bulk-c.png")
    ids = [a["id"], b["id"], c["id"]]
    char = client.post("/api/characters", json={"name": "Bulk Tester", "description": "", "system_prompt": "x"}).json()

    assert client.post("/api/images/bulk", json={"ids": ids, "action": "favorite"}).json()["count"] == 3
    favs = {g["id"] for g in client.get("/api/images", params={"favorites": True}).json()}
    assert set(ids) <= favs
    client.post("/api/images/bulk", json={"ids": [a["id"]], "action": "unfavorite"})
    favs = {g["id"] for g in client.get("/api/images", params={"favorites": True}).json()}
    assert a["id"] not in favs and b["id"] in favs

    # tag two to a character: the character filter finds them; untag one
    client.post("/api/images/bulk", json={"ids": ids[:2], "action": "tag", "character_id": char["id"]})
    client.post("/api/images/bulk", json={"ids": ids[:2], "action": "tag", "character_id": char["id"]})  # no dupes
    got = {g["id"]: g for g in client.get("/api/images", params={"character": char["id"]}).json()}
    assert set(got) == set(ids[:2]) and got[a["id"]]["params"]["tagged"] == [char["id"]]
    client.post("/api/images/bulk", json={"ids": [b["id"]], "action": "untag", "character_id": char["id"]})
    assert [g["id"] for g in client.get("/api/images", params={"character": char["id"]}).json()] == [a["id"]]
    assert client.post("/api/images/bulk", json={"ids": ids, "action": "tag", "character_id": "nope"}).status_code == 404
    assert client.post("/api/images/bulk", json={"ids": ids, "action": "explode"}).status_code == 400

    r = client.post("/api/images/zip", json={"ids": ids + ["missing"]})
    assert r.status_code == 200
    assert sorted(zipfile.ZipFile(io.BytesIO(r.content)).namelist()) == ["bulk-a.png", "bulk-b.png", "bulk-c.png"]

    assert client.post("/api/images/bulk", json={"ids": ids[:2] + ["missing"], "action": "delete"}).json()["count"] == 2
    left = {g["id"] for g in client.get("/api/images").json()}
    assert a["id"] not in left and b["id"] not in left and c["id"] in left
    assert client.get(f"/api/images/{a['id']}/file").status_code == 404
    assert client.post("/api/images/zip", json={"ids": [a["id"]]}).status_code == 404
    client.post("/api/images/bulk", json={"ids": [c["id"]], "action": "delete"})  # leave the shared gallery as it was
