def test_no_mmap_switch_matches_engine():
    from burrow import llm
    assert llm.no_mmap_args("  -lm, --load-mode MODE  model loading mode") == ["--load-mode", "none"]
    assert llm.no_mmap_args("  --mmap, --no-mmap  whether to memory-map") == ["--no-mmap"]
    assert llm.no_mmap_args("") == []


def test_fit_off_only_when_engine_has_it():
    from burrow import llm
    assert llm.fit_off_args("  -fit,   --fit [on|off]   whether to adjust unset arguments") == ["--fit", "off"]
    assert llm.fit_off_args("  -fitp,  --fit-print [on|off]  print memory") == []
    assert llm.fit_off_args("") == []
