def test_no_mmap_switch_matches_engine():
    from burrow import llm
    assert llm.no_mmap_args("  -lm, --load-mode MODE  model loading mode") == ["--load-mode", "none"]
    assert llm.no_mmap_args("  --mmap, --no-mmap  whether to memory-map") == ["--no-mmap"]
    assert llm.no_mmap_args("") == []
