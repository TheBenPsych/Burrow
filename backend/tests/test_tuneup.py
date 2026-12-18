"""v0.74.2: tune-up choices, thinking levels, reading ahead, several look-ups in one step."""


def test_draft_args_only_for_mtp_and_known_flag():
    from burrow import coder, db, modes, reuse, tuneup  # noqa: F401
    db.set_setting(tuneup.TUNE, {"m1": {"draft_n": 3}})
    help_text = "... --spec-draft-n-max N ..."
    assert tuneup.draft_args("m1", "mtp", help_text) == ["--spec-draft-n-max", "3"]
    assert tuneup.draft_args("m1", "ngram", help_text) == []
    assert tuneup.draft_args("m1", "mtp", "no such flag") == []
    assert tuneup.draft_args("other", "mtp", help_text) == ["--spec-draft-n-max", "2"]  # v1.0.4 default
    tuneup.drop_draft("other")
    assert tuneup.draft_args("other", "mtp", help_text) == []


def test_trial_wins_over_saved_and_drop_draft():
    from burrow import coder, db, modes, reuse, tuneup  # noqa: F401
    db.set_setting(tuneup.TUNE, {"m1": {"draft_n": 3, "bites": True}})
    tuneup.trial = {"model_id": "m1", "draft_n": 2, "bites": False}
    try:
        assert tuneup.choice("m1")["draft_n"] == 2
        assert tuneup.bites_wanted("m1") is False
        tuneup.drop_draft("m1")
        assert tuneup.trial["draft_n"] is None
    finally:
        tuneup.trial = None
    assert tuneup.saved("m1")["draft_n"] is None
    assert tuneup.bites_wanted("m1") is True
    assert tuneup.bites_wanted("never-tuned") is True


def test_levels_only_when_the_difference_is_after_the_newest_message():
    from burrow import coder, db, modes, reuse, tuneup  # noqa: F401
    q = "What is the capital of France?"
    head = "<s>system\nHi</s>user\n" + q + "</s>assistant\n"
    assert tuneup.safe_levels(head + "<think low>", head + "<think high>", q)
    assert not tuneup.safe_levels(head, head, q)  # the level changes nothing
    assert not tuneup.safe_levels("effort: low\n" + head, "effort: high\n" + head, q)  # changes the start
    assert not tuneup.safe_levels("a", "b", q)


def test_levels_ok_reads_the_saved_check():
    from burrow import coder, db, modes, reuse, tuneup  # noqa: F401
    db.set_setting(tuneup.LEVELS, {"m1": {"ok": True}, "m2": {"ok": False}})
    assert tuneup.levels_ok("m1") and not tuneup.levels_ok("m2") and not tuneup.levels_ok(None)


def test_think_level():
    from burrow import coder, db, modes, reuse, tuneup  # noqa: F401
    assert modes.think_level("why is the sky blue?", False) == "low"
    assert modes.think_level("debug this step by step", False) == "high"
    assert modes.think_level("x" * 800, False) == "high"
    assert modes.think_level("what is 12 * 7?", False) == "high"
    assert modes.think_level("plan the next scene", True) == "low"
    assert modes.think_level("check the timeline and continuity", True) == "high"


def test_reading_ahead_switches_itself_off_when_it_does_not_help():
    from burrow import coder, db, modes, reuse, tuneup  # noqa: F401
    db.set_setting(reuse.PREREAD, {})
    assert reuse.preread_ok("m1")
    for _ in range(reuse.PREREAD_MISSES):
        reuse.note_preread("c1", "m1", 9000)
        reuse.judge_preread("c1", "m1", fresh=9000, cached=100)
    assert not reuse.preread_ok("m1")
    reuse.note_preread("c2", "m2", 9000)
    reuse.judge_preread("c2", "m2", fresh=40, cached=9000)
    stats = db.get_setting(reuse.PREREAD, {})
    assert stats["m2"]["helped"] == 1 and reuse.preread_ok("m2")


def test_coder_has_the_side_worker_and_look_tools():
    from burrow import coder, db, modes, reuse, tuneup  # noqa: F401
    names = {x["function"]["name"] for x in coder.TOOLS}
    assert "look_into" in names and coder.LOOK_TOOLS <= names
    assert "look_into" in coder.TALK_TOOLS
