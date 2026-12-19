import json
import os
import struct
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent


def write_gguf(path: Path, size_pad: int = 0) -> None:
    """Write a tiny but valid GGUF header that looks like an 8B llama model."""
    def s(x: str) -> bytes:
        b = x.encode()
        return struct.pack("<Q", len(b)) + b

    kvs = [
        (s("general.architecture") + struct.pack("<I", 8) + s("llama")),
        (s("general.name") + struct.pack("<I", 8) + s("Test Llama")),
        (s("llama.block_count") + struct.pack("<I", 4) + struct.pack("<I", 32)),
        (s("llama.context_length") + struct.pack("<I", 4) + struct.pack("<I", 131072)),
        (s("llama.embedding_length") + struct.pack("<I", 4) + struct.pack("<I", 4096)),
        (s("llama.attention.head_count") + struct.pack("<I", 4) + struct.pack("<I", 32)),
        (s("llama.attention.head_count_kv") + struct.pack("<I", 4) + struct.pack("<I", 8)),
        # a big string array, like a vocabulary, that the reader must skip
        (s("tokenizer.ggml.tokens") + struct.pack("<I", 9) + struct.pack("<I", 8) + struct.pack("<Q", 5000)
         + b"".join(s(f"tok{i}") for i in range(5000))),
        (s("tokenizer.chat_template") + struct.pack("<I", 8) + s("{{ messages }}")),
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 0) + struct.pack("<Q", len(kvs)))
        for kv in kvs:
            f.write(kv)
        f.write(b"\0" * size_pad)


@pytest.fixture(scope="session", autouse=True)
def _env(tmp_path_factory):
    root = tmp_path_factory.mktemp("burrow")
    os.environ["BURROW_DATA_DIR"] = str(root / "data")
    os.environ["BURROW_MODELS_DIR"] = str(root / "models")
    # v1.2.0: the tests run on several workers at once (pytest-xdist, "-n 4"). Each worker gets its own engine
    # ports, 100 apart, so two workers' fake engines never answer each other.
    worker = os.environ.get("PYTEST_XDIST_WORKER", "gw0")
    offset = 100 * int(worker[2:] or 0) if worker.startswith("gw") else 0
    os.environ["BURROW_LLAMA_PORT"] = str(18081 + offset)
    os.environ["BURROW_CARD_KIND"] = "nvidia"  # v0.75.2: tests don't ask Windows which graphics card the test PC has
    if os.name == "nt":  # the Windows test machine (v0.32.0): a .cmd file stands in for llama-server.exe
        wrapper = root / "llama-server.cmd"
        wrapper.write_text(f'@"{sys.executable}" "{HERE / 'fake_llama_server.py'}" %*\r\n')
    else:
        wrapper = root / "llama-server"
        wrapper.write_text(f"#!/bin/sh\nexec {sys.executable} {HERE / 'fake_llama_server.py'} \"$@\"\n")
        wrapper.chmod(0o755)
    os.environ["LLAMA_SERVER_BIN"] = str(wrapper)
    os.environ["BURROW_COMFY_MAIN"] = str(HERE / "fake_comfyui.py")
    os.environ["BURROW_COMFY_PYTHON"] = sys.executable
    os.environ["BURROW_COMFY_PORT"] = str(18188 + offset)
    os.environ["BURROW_WEB_AUTO"] = "0"  # automatic web search off by default in tests (no network)
    os.environ["BURROW_AUTO_LOAD"] = "0"  # no chat model loading by itself at start (tests load what they need)
    os.environ["BURROW_NICE_TITLES"] = "0"  # no extra title request after replies (tests read the last request)
    os.environ["BURROW_FACE_FINDER"] = "off"  # no downloads in tests
    os.environ["BURROW_LIGHT_HELPER"] = "off"  # v0.98.0 no lighter text reader downloads in tests
    os.environ["BURROW_MEASURE_MEDIA"] = "off"  # fake engines' memory use must not change other tests' fit checks
    os.environ["BURROW_POSE_FINDER"] = "off"
    os.environ["BURROW_TAGGER_AUTO"] = "off"
    os.environ["BURROW_CUTOUT_V2"] = "off"
    os.environ["BURROW_MODEL_ALERTS"] = "off"
    os.environ["BURROW_TRAINER_PYTHON"] = sys.executable
    os.environ["BURROW_TRAINER_SCRIPT"] = str(HERE / "fake_trainer.py")
    os.environ["BURROW_TRAINER_DIR"] = str(root / "sd-scripts")
    os.environ["FAKE_TRAIN_SEEN"] = str(root / "train-seen.json")
    yield root


def write_safetensors(path: Path, keys: dict, pad: int = 0, metadata: dict | None = None) -> None:
    """A tiny .safetensors file whose header lists the given tensor names (and optional shapes)."""
    header = {k: {"dtype": "F16", "shape": shape or [1], "data_offsets": [0, 0]} for k, shape in keys.items()}
    if metadata:
        header["__metadata__"] = metadata
    raw = json.dumps(header).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(struct.pack("<Q", len(raw)) + raw + b"\0" * pad)


# v0.32.0: a few tests check the Docker version's own Linux helpers (the updater script, the backup-folder probe, file
# modes, container caches). The Windows test machine skips just those.
docker_only = pytest.mark.skipif(os.name == "nt", reason="tests the Docker version's Linux-only helper")


def pytest_collection_modifyitems(config, items):
    """v1.2.0: with several workers (pytest -n 4 --dist loadgroup), cut the test files, in their usual A-Z order, into
    one run of neighbouring files per worker. Each worker then runs its files in the same order as a one-worker run,
    with only earlier files' leftovers around them, so the split is the same on every run (no flaky order).
    durations.json (seconds per file, files over 1 s) evens out the parts; refresh it when a slow file is added:
    pytest -n 4 --dist loadgroup backend/tests --durations=0, then sum the seconds per file."""
    count = int(getattr(config, "workerinput", {}).get("workercount", 1) or 1)
    if count < 2 or not items:
        return
    try:
        weights = json.loads((HERE / "durations.json").read_text())
    except (OSError, ValueError):
        weights = {}
    files: list[str] = []
    per_file: dict[str, float] = {}
    for it in items:
        f = it.nodeid.split("::", 1)[0]
        if f not in per_file:
            files.append(f)
            per_file[f] = float(weights.get(Path(f).name, 0.5))
    total = sum(per_file.values())
    chunk: dict[str, int] = {}
    done = 0
    for f in files:
        chunk[f] = min(count - 1, int((done + per_file[f] / 2) * count // total))
        done += per_file[f]
    for it in items:
        it.add_marker(pytest.mark.xdist_group(f"part{chunk[it.nodeid.split('::', 1)[0]]}"))
