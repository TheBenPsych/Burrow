import io
import zipfile
from xml.dom import minidom

from fastapi.testclient import TestClient


def _jpeg():
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (2400, 1200), "red").save(out, "PNG")
    return out.getvalue()


def test_build_has_valid_parts_and_pictures(tmp_path):
    from burrow import ebook
    png = tmp_path / "a.png"
    png.write_bytes(_jpeg())
    jpg = ebook.picture_jpeg(png)
    assert jpg and jpg[:2] == b"\xff\xd8"
    from PIL import Image
    assert max(Image.open(io.BytesIO(jpg)).size) == ebook.MAX_SIDE
    body = "<p>Line one<br>two</p>\n<p>@@PIC:abc@@</p>\n<hr>\n<p>@@PIC:missing@@</p>"
    data = ebook.build("My <Tale>", [("One", body), ("Two", "<p>end</p>")],
                       lambda i: jpg if i == "abc" else None)
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    assert names[0] == "mimetype" and z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
    assert z.read("mimetype") == b"application/epub+zip"
    for n in names:  # every XML part parses
        if n.endswith((".xhtml", ".opf", ".ncx", ".xml")):
            minidom.parseString(z.read(n))
    ch1 = z.read("OEBPS/chapter1.xhtml").decode()
    assert '<img src="images/p1.jpg"' in ch1 and "@@PIC" not in ch1 and "<h2>One</h2>" in ch1
    opf = z.read("OEBPS/content.opf").decode()
    assert "My &lt;Tale&gt;" in opf and 'properties="cover-image"' in opf and "cover.xhtml" in opf
    assert "OEBPS/images/p1.jpg" in names


def test_export_epub_api():
    from burrow import config, db, main
    with TestClient(main.app) as client:
        p = client.post("/api/projects", json={"name": "Book"}).json()
        c = client.post("/api/conversations", json={"project_id": p["id"], "title": "Start"}).json()
        db.add_message(c["id"], "user", "go")
        db.add_message(c["id"], "assistant", "Once upon a *time*.")
        r = client.get(f"/api/projects/{p['id']}/export", params={"format": "epub"})
        assert r.status_code == 200 and r.headers["content-type"] == "application/epub+zip"
        assert 'filename="Book.epub"' in r.headers["content-disposition"]
        z = zipfile.ZipFile(io.BytesIO(r.content))
        ch = z.read("OEBPS/chapter1.xhtml").decode()
        assert "<em>time</em>" in ch and "go" not in ch.split("<body>")[1]
