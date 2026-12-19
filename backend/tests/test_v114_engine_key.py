"""v1.1.4: both chat engines ask every caller for a key that only this run of Burrow knows."""
import inspect


def test_engine_env_carries_the_key():
    from burrow import config
    env = config.engine_env({"CUDA_VISIBLE_DEVICES": ""})
    assert env["LLAMA_API_KEY"] == config.ENGINE_KEY and len(config.ENGINE_KEY) >= 32
    assert env["CUDA_VISIBLE_DEVICES"] == ""
    assert config.ENGINE_AUTH == {"Authorization": "Bearer " + config.ENGINE_KEY}


def test_key_is_never_on_the_command_line():
    from burrow import helper, llm
    for mod in (llm, helper):
        src = inspect.getsource(mod)
        assert "--api-key" not in src and "engine_env(" in src


def test_every_engine_call_sends_the_key():
    from burrow import faster, helper, llm, openai_api, reuse, tuneup
    for mod in (llm, helper, faster, reuse, tuneup, openai_api):
        src = inspect.getsource(mod)
        assert src.count("httpx.AsyncClient(") == src.count("httpx.AsyncClient(headers=config.ENGINE_AUTH"), mod.__name__
