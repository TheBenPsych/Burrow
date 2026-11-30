"""Known characters: exact Danbooru tags for named anime / game characters, autocomplete, and other clothes winning."""
from test_pictures import client  # noqa: F401  (the same app with a chat model and an anime image model)


def test_find_named_characters():
    from burrow import known
    tags = lambda s, skip=(): [f["tag"] for f in known.find_in_text(s, skip=skip)]  # noqa: E731
    assert tags("Show Albedo from Overlord staring at the user") == ["albedo (overlord)"]
    assert tags("draw makima from chainsaw man and frieren at a cafe") == ["makima (chainsaw man)", "frieren"]
    # a bare first name with no series is usually the user's own character (Yuna, not "yuna (ff10)")
    assert tags("Yuna standing in a garden") == []
    assert tags("Yuna from Final Fantasy X") == ["yuna (ff10)"]
    assert tags("Albedo from Overlord", skip=["Albedo"]) == []  # the user's own Albedo wins
    assert tags("Rem from Re:Zero") == ["rem (re:zero)"]
    assert tags("Reimu Hakurei at the shrine") == ["hakurei reimu"]  # either name order
    # ordinary words and the user's own made-up names never count
    assert tags("a girl in the rain with an angel") == []
    assert tags("Daichi and Mika at the bakery") == []
    assert tags("show albedo") == []  # two famous Albedos and no series named: don't guess


def test_escape_and_lines():
    from burrow import known
    assert known.escape("(adult, albedo (overlord), wings:1.1), smile (happy)") == \
        "(adult, albedo \\(overlord\\), wings:1.1), smile (happy)"
    assert known.add_tag("adult, long black hair", "albedo (overlord)") == "adult, albedo (overlord), long black hair"
    assert known.add_tag("1girl, albedo (overlord), smile", "albedo (overlord)") == "1girl, albedo (overlord), smile"
    found = known.in_tags("(adult, albedo (overlord), black wings:1.15), hatsune miku")
    assert [f["tag"] for f in found] == ["albedo (overlord)", "hatsune miku"] and found[0]["how"] == "well"


def test_other_clothes_win():
    from burrow import known
    p, avoid = known.change_wins("1girl, (albedo (overlord), long black hair:1.1), nude, lying on bed",
                                 ["white dress", "white gloves"], True)
    assert p == "1girl, (nude:1.2), (albedo (overlord), long black hair:1.1), lying on bed"
    assert avoid == ["white dress", "white gloves"]
    # a different dress was asked for: "dress" isn't avoided, only the gloves
    assert known.change_wins("1girl, red dress", ["white dress", "white gloves"], False) == \
        ("1girl, (red dress:1.2)", ["white gloves"])
    assert known.change_wins("1girl, dancing", ["white dress"], True) == ("1girl, dancing", [])


def test_search_api(client):  # noqa: F811
    r = client.get("/api/tags/search", params={"q": "albe", "kind": "character"}).json()
    assert {"albedo (overlord)", "albedo (genshin impact)"} <= {h["tag"] for h in r}
    assert all(h["kind"] == "character" for h in r)
    assert client.get("/api/tags/search", params={"q": "long ha"}).json()[0]["tag"] == "long hair"
    chk = client.get("/api/tags/check", params={"text": "adult, makima (chainsaw man), red hair"}).json()
    assert chk["tags"][0]["tag"] == "makima (chainsaw man)"


def test_chat_uses_exact_tag(client, monkeypatch):  # noqa: F811
    """The model wrote its own description of Albedo: Burrow still draws her by her exact tag, saves that in her look,
    tells the model the tag next time, and her usual dress gives way when the user asks for other clothes."""
    from burrow import context as ctxm, db, pictures
    conv = client.post("/api/conversations", json={}).json()
    db.add_message(conv["id"], "user", "Show Albedo from Overlord staring at the user")
    c = db.get_conversation(conv["id"])
    system = ctxm.compose_system(c, None, recent=db.list_messages(conv["id"]))
    assert "Albedo: albedo (overlord)" in system and "exact Danbooru character tag" in system

    msg = db.add_message(conv["id"], "assistant",
                         '<picture who="Albedo" look="adult, female, long black hair, red eyes, white dress">'
                         '1girl, staring at viewer, throne room</picture>')
    monkeypatch.setattr(pictures, "_start", lambda pic, conv, shape="": pic)  # no drawing, just the bookkeeping
    pictures.start_for_message(c, msg)
    c = db.get_conversation(conv["id"])
    assert pictures.chat_looks(c)["Albedo"].startswith("adult, albedo (overlord), female")

    p = pictures.job_params(c, "1girl, nude, lying on bed", "Albedo")
    assert "albedo (overlord)" in p["prompt"] and "white dress" not in p["prompt"]
    assert p["outfit_was"] == "white dress"

    # a look saved before this fix (no tag): the tag is added when drawing
    c["settings"]["picture_looks"]["Albedo"] = "adult, long black hair, white dress"
    p = pictures.job_params(c, "1girl, smile", "Albedo")
    assert "albedo (overlord)" in p["prompt"]
