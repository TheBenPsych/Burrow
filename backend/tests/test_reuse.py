"""v0.74.1 chat reuse: notes that stay put, the reuse meter, real token sizes, the second lane, RAM-sized cache."""


def test_notes_stay_with_their_message():
    from burrow import reuse
    reuse.remember_notes("c1", "m1", "[notes A]\n\n")
    hist = [{"id": "m1", "role": "user", "content": "hello"}, {"id": "m2", "role": "assistant", "content": "hi"},
            {"id": "m3", "role": "user", "content": "again"}]
    reuse.remember_notes("c1", "m3", "[notes B]\n\n")
    seen = reuse.with_sent_notes("c1", hist, "m3")
    assert seen[0]["content"] == "[notes A]\n\nhello"
    assert seen[2]["content"] == "again"  # the newest message gets this reply's fresh notes instead
    assert hist[0]["content"] == "hello"  # the saved chat is untouched
    assert reuse.notes_tokens("c1", hist)["m1"] > 0
    reuse.remember_notes("c1", "m1", "")
    assert "m1" not in reuse.notes_of("c1")
    reuse.remember_notes("c1", "m1", "x" * (reuse.STICKY_MAX + 1))  # too big to be worth keeping
    assert "m1" not in reuse.notes_of("c1")
    reuse.forget_chat("c1")
    assert reuse.notes_of("c1") == {}


def test_sticky_only_for_models_that_need_it():
    from burrow import db, reuse
    assert reuse.sticky_on(True) and not reuse.sticky_on(False)
    db.set_setting("sticky_notes", "off")
    assert not reuse.sticky_on(True)
    db.set_setting("sticky_notes", "on")
    assert reuse.sticky_on(False)
    db.set_setting("sticky_notes", "auto")


def test_reuse_meter_counts_rereads():
    from burrow import db, reuse
    reuse.forget_engine()
    db.set_setting(reuse.STATS, {})
    assert reuse.note_timings("c9", "mod", {"prompt_n": 9000, "cache_n": 0})["reread"] is False  # first read of a chat
    assert reuse.note_timings("c9", "mod", {"prompt_n": 60, "cache_n": 9300})["reread"] is False  # reused
    assert reuse.note_timings("c9", "mod", {"prompt_n": 9500, "cache_n": 20})["reread"] is True  # read it all again
    s = db.get_setting(reuse.STATS)["mod"]
    assert (s["replies"], s["followups"], s["rereads"]) == (3, 2, 1)
    assert reuse.note_timings("c9", "mod", {"prompt_n": 100}) is None  # an engine that doesn't report reuse


def test_hybrid_models_are_spotted():
    from burrow import gguf
    base = {"general.architecture": "q", "q.block_count": 8, "q.attention.head_count": 4, "q.embedding_length": 64}
    assert gguf.summarize(base)["hybrid"] is False
    assert gguf.summarize({**base, "q.full_attention_interval": 4})["hybrid"] is True


def test_token_ratio_is_used_once_measured():
    from burrow import context, reuse
    reuse.set_model(None)
    assert context.approx_tokens("x" * 300) == 104
    reuse._ratio["m-real"] = 4.0
    reuse.set_model("m-real")
    assert context.approx_tokens("x" * 300) == 79
    reuse.set_model(None)
    reuse._ratio.pop("m-real")


def test_second_lane_only_with_room_and_a_new_engine():
    from burrow import reuse
    assert reuse.lane_args("... --kv-unified ...", 32768, 262144) == ["--parallel", "2", "--kv-unified"]
    assert reuse.lane_args("old engine", 32768, 262144) == []
    assert reuse.lane_args("--kv-unified", 8192, 262144) == []  # small setups keep one lane
    assert reuse.lane_args("--kv-unified", 32768, 32768) == []  # the model has no memory to spare for it
    small = {"messages": [{"role": "user", "content": "x" * 3000}], "max_tokens": 900}
    big = {"messages": [{"role": "user", "content": "x" * 60000}]}
    assert reuse.slot_for(1, small) is None
    assert reuse.slot_for(2, small) == 1 and reuse.slot_for(2, big) == 0


def test_chat_cache_is_sized_to_the_ram():
    from burrow import llm
    assert llm.cache_ram_mb({"total_mb": 0, "available_mb": 0}) == 2048  # can't tell: the old size
    assert llm.cache_ram_mb({"total_mb": 16000, "available_mb": 9000}) == 1024
    assert llm.cache_ram_mb({"total_mb": 32000, "available_mb": 24000}) == 4096
    assert llm.cache_ram_mb({"total_mb": 64000, "available_mb": 50000}) == 8192
    assert llm.cache_ram_mb({"total_mb": 32000, "available_mb": 4000}) == 512  # RAM is nearly full: stay small
