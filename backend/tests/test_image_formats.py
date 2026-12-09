"""v0.86: GGUF picture models (bundled ComfyUI-GGUF loader), repos Burrow can't run marked in the Hugging Face list,
fit labels from this computer's own graphics card, and the full (non-Turbo) Z-Image."""

import json
import struct
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import write_safetensors

QWEN = {"model.layers.0.mlp.down_proj.weight": None}
AE = {"encoder.down.0.block.0.conv1.weight": None, "decoder.up.0.block.0.conv1.weight": None}


def write_image_gguf(path: Path, arch: str = "lumina2", tensors: dict[str, list[int]] | None = None,
                     full_data: bool = False) -> None:
    """A tiny GGUF picture model the way ComfyUI-GGUF's converter writes one (tensor names kept, shapes reversed)."""
    def s(x: str) -> bytes:
        b = x.encode()
        return struct.pack("<Q", len(b)) + b
    tensors = tensors if tensors is not None else {"cap_embedder.1.weight": [3840, 2560],
                                                   "noise_refiner.0.attention.k_norm.weight": [128]}
    kvs = [s("general.architecture") + struct.pack("<I", 8) + s(arch)]
    infos, offset = b"", 0
    for name, shape in tensors.items():
        infos += s(name) + struct.pack("<I", len(shape)) + b"".join(struct.pack("<Q", d) for d in reversed(shape))
        infos += struct.pack("<I", 0) + struct.pack("<Q", offset)  # F32, offset
        n = 4
        for d in shape:
            n *= d
        offset += -(-n // 32) * 32
    head = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", len(tensors)) + struct.pack("<Q", len(kvs))
    head += b"".join(kvs) + infos
    head += b"\0" * (-len(head) % 32)  # the weights start on a 32-byte boundary
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(head)
        f.write(b"\0" * (offset if full_data else 64))  # Burrow only reads the header


@pytest.fixture(scope="module")
def client():
    from burrow import config, main
    img = config.IMAGE_DIR
    made = [img / "checkpoints" / "z-image-turbo-Q4_K_M.gguf", img / "diffusion_models" / "z-image-turbo-Q4_K_M.gguf",
            img / "diffusion_models" / "z-image-Q8_0.gguf", img / "diffusion_models" / "z_image_bf16.safetensors",
            img / "text_encoders" / "qwen_3_4b.safetensors", img / "vae" / "ae.safetensors"]
    had = {p for p in made if p.exists()}
    write_image_gguf(made[0])  # wrong folder on purpose
    write_image_gguf(made[2])
    write_safetensors(made[3], {"cap_embedder.1.weight": [3840, 2560], "noise_refiner.0.attention.k_norm.weight": None})
    write_safetensors(made[4], QWEN)
    write_safetensors(made[5], AE)
    with TestClient(main.app) as c:
        yield c
        c.post("/api/images/stop-engine")
        for p in made:  # the model folders are shared with the other test files: leave them as they were
            if p not in had:
                p.unlink(missing_ok=True)
        c.post("/api/image-models/scan")


def _model(client, file):
    return next(m for m in client.get("/api/image-models").json() if m["files"][0] == file)


def _wait(client, jid, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        j = next(x for x in client.get("/api/images/jobs").json() if x["id"] == jid)
        if j["state"] in ("done", "error", "cancelled"):
            return j
        time.sleep(0.1)
    raise AssertionError("job stuck")


def _prompt():
    from burrow import config
    return json.loads((config.COMFY_WORK_DIR / "last_prompt.json").read_text())


def test_gguf_picture_model_is_found_and_drawn_with_the_gguf_loader(client):
    from burrow import config
    client.post("/api/image-models/scan")
    turbo = _model(client, "z-image-turbo-Q4_K_M.gguf")
    assert turbo["kind"] == "diffusion_model" and turbo["family"] == "zimage"
    assert (config.IMAGE_DIR / "diffusion_models" / "z-image-turbo-Q4_K_M.gguf").exists()  # moved to the right folder
    assert turbo["defaults"]["steps"] == 8 and not turbo["negative"]  # Turbo: 8 steps, no "things to avoid"
    j = _wait(client, client.post("/api/images/jobs", json={"model_id": turbo["id"], "prompt": "a lighthouse"}).json()["id"])
    assert j["state"] == "done", j
    p = _prompt()
    loader = next(n for n in p.values() if n["class_type"] == "UnetLoaderGGUF")
    assert loader["inputs"] == {"unet_name": "z-image-turbo-Q4_K_M.gguf"}
    assert "UNETLoader" not in [n["class_type"] for n in p.values()]


def test_full_zimage_gets_its_own_settings_and_a_negative_prompt(client):
    client.post("/api/image-models/scan")
    for file in ("z_image_bf16.safetensors", "z-image-Q8_0.gguf"):
        z = _model(client, file)
        assert z["defaults"]["steps"] == 30 and z["defaults"]["cfg"] == 4.0, file
        assert z["negative"] is True
    z = _model(client, "z_image_bf16.safetensors")
    j = _wait(client, client.post("/api/images/jobs", json={"model_id": z["id"], "prompt": "a cat",
                                                            "negative": "blurry"}).json()["id"])
    assert j["state"] == "done", j
    texts = [n["inputs"]["text"] for n in _prompt().values() if n["class_type"] == "CLIPTextEncode"]
    assert any("blurry" in t for t in texts)


def test_zimage_base_is_only_the_official_files():
    from burrow import families
    def base(**k):
        return families.zimage_base({"meta": {"family": "zimage", **k.pop("meta", {})}, **k})
    assert base(files=["z_image_bf16.safetensors"]) and base(files=["z_image_int8_convrot.safetensors"])
    assert base(files=["z-image-Q4_K_M.gguf"]) and base(repo="Comfy-Org/z_image", files=["x.safetensors"])
    assert base(files=["mix.safetensors"], meta={"base_model": "ZImageBase"})
    # fine-tunes (mostly made on Turbo) and Turbo itself keep Turbo's quick settings
    assert not base(files=["z_image_turbo_bf16.safetensors"]) and not base(files=["zimage-test.safetensors"])
    assert not base(files=["zenith.safetensors"]) and not base(files=["mix.safetensors"], meta={"base_model": "ZImageTurbo"})


def test_engine_loads_only_the_bundled_gguf_addon():
    import yaml
    from burrow import comfy, config
    assert comfy.gguf_ready()
    got = yaml.safe_load(comfy.paths_yaml())
    assert Path(got["burrow_addons"]["custom_nodes"]) == config.COMFY_NODES_DIR
    assert config.COMFY_NODES == ("ComfyUI-GGUF",)
    node = config.COMFY_NODES_DIR / "ComfyUI-GGUF"
    for f in ("__init__.py", "nodes.py", "loader.py", "ops.py", "dequant.py", "tools/convert.py", "LICENSE",
              "vendor/gguf/__init__.py", "vendor/gguf/LICENSE"):
        assert (node / f).is_file(), f


def test_bundled_gguf_reader_reads_a_picture_model(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    pytest.importorskip("yaml")
    from burrow import config
    monkeypatch.syspath_prepend(str(config.COMFY_NODES_DIR / "ComfyUI-GGUF" / "vendor"))
    for k in [k for k in sys.modules if k == "gguf" or k.startswith("gguf.")]:
        monkeypatch.delitem(sys.modules, k)
    import gguf
    assert Path(gguf.__file__).is_relative_to(config.COMFY_NODES_DIR)
    write_image_gguf(tmp_path / "m.gguf", tensors={"cap_embedder.1.weight": [8, 4], "x_embedder.weight": [4]},
                     full_data=True)
    r = gguf.GGUFReader(str(tmp_path / "m.gguf"))
    assert [t.name for t in r.tensors] == ["cap_embedder.1.weight", "x_embedder.weight"]
    assert str(r.fields["general.architecture"].contents()) == "lumina2"
    from burrow import gguf as own  # Burrow's own header reader agrees
    meta, shapes = own.tensor_shapes(tmp_path / "m.gguf")
    assert meta["general.architecture"] == "lumina2" and shapes["cap_embedder.1.weight"] == [8, 4]


# ---------------- the Hugging Face list ----------------

TREES = {
    "unsloth/Z-Image-Turbo-GGUF": ["README.md", "assets/a.png", "z-image-turbo-Q2_K.gguf", "z-image-turbo-Q4_K_M.gguf",
                                   "z-image-turbo-Q8_0.gguf", "z-image-turbo-BF16.gguf"],
    "unsloth/Z-Image-GGUF": ["model_index.json", "text_encoder/model-00001-of-00003.safetensors",
                             "transformer/diffusion_pytorch_model-00001-of-00002.safetensors",
                             "vae/diffusion_pytorch_model.safetensors", "z-image-Q4_K_M.gguf", "z-image-Q8_0.gguf"],
    "Tongyi-MAI/Z-Image-Turbo": ["model_index.json", "transformer/diffusion_pytorch_model-00001-of-00003.safetensors",
                                 "vae/diffusion_pytorch_model.safetensors", "text_encoder/model-00001-of-00003.safetensors"],
    "Qwen/Qwen-Image": ["model_index.json", "transformer/diffusion_pytorch_model-00001-of-00009.safetensors"],
    "someone/old-ckpt": ["model.ckpt", "README.md"],
    "Comfy-Org/z_image_turbo": ["split_files/diffusion_models/z_image_turbo_bf16.safetensors",
                                "split_files/text_encoders/qwen_3_4b.safetensors", "split_files/vae/ae.safetensors"],
}
SIZES = {"Q2_K": 2.3, "Q4_K_M": 3.9, "Q8_0": 7.2, "BF16": 12.3}
TAGS = {"Qwen/Qwen-Image": ["qwen-image", "text-to-image"]}


def _size(path):
    for q, gb in SIZES.items():
        if q in path:
            return int(gb * 1024 ** 3)
    return int(12.3 * 1024 ** 3) if "z_image_turbo_bf16" in path else 4 * 1024 ** 3


@pytest.fixture()
def hub(monkeypatch):
    from burrow import hf

    async def get_json(path, params=None):
        if path == "/api/models":
            return [{"id": r, "downloads": 1000 - i, "tags": TAGS.get(r, ["text-to-image"]),
                     "siblings": [{"rfilename": f} for f in TREES[r]]} for i, r in enumerate(TREES)]
        repo = path.removeprefix("/api/models/")
        return {"id": repo, "tags": TAGS.get(repo, ["text-to-image", "license:apache-2.0"])}

    async def tree(repo):
        return [{"type": "file", "path": f, "size": _size(f), "lfs": {"size": _size(f), "oid": "x" + f}} for f in TREES[repo]]
    monkeypatch.setattr(hf, "_get_json", get_json)
    monkeypatch.setattr(hf, "repo_tree", tree)


def test_search_marks_repos_burrow_cant_run_and_puts_them_last(client, hub):
    rows = client.get("/api/image-hub/hf?q=z-image").json()
    by = {r["repo"]: r for r in rows}
    assert by["unsloth/Z-Image-Turbo-GGUF"]["format"] == "gguf" and not by["unsloth/Z-Image-Turbo-GGUF"]["unsupported"]
    assert not by["unsloth/Z-Image-GGUF"]["unsupported"]  # its GGUF files run; the diffusers folders are ignored
    t = by["Tongyi-MAI/Z-Image-Turbo"]
    assert t["unsupported"] and "diffusers" in t["unsupported_text"]
    assert t["ready_copy"] == {"repo": "Comfy-Org/z_image_turbo", "label": "Z-Image Turbo"}
    assert by["Qwen/Qwen-Image"]["unsupported"] and "Qwen-Image" in by["Qwen/Qwen-Image"]["unsupported_text"]
    assert by["someone/old-ckpt"]["unsupported"]
    flags = [r["unsupported"] for r in rows]
    assert flags == sorted(flags)  # every one that runs comes before every one that doesn't


def _gpu(monkeypatch, total_mb):
    from burrow import gpu
    monkeypatch.setattr(gpu, "status", lambda max_age=0: {"available": True, "name": "Test card", "total_mb": total_mb,
                                                          "used_mb": 500, "free_mb": total_mb - 500})


def test_gguf_files_get_fit_labels_from_this_computers_card(client, hub, monkeypatch):
    _gpu(monkeypatch, 24576)
    big = client.get("/api/image-hub/hf/repo?repo=unsloth/Z-Image-Turbo-GGUF").json()
    assert not big["unsupported"]
    assert [f["quant"] for f in big["files"]] == ["BF16", "Q8_0", "Q4_K_M", "Q2_K"]  # best quality first
    assert all(f["kind"] == "diffusion_model" and f["family"] == "zimage" and f["fit"] == "fits" for f in big["files"])
    assert next(f for f in big["files"] if f.get("best"))["quant"] == "BF16"

    _gpu(monkeypatch, 8192)  # a friend's smaller card: the full one is too big to fit, a small one is picked
    small = client.get("/api/image-hub/hf/repo?repo=unsloth/Z-Image-Turbo-GGUF").json()
    fits = {f["quant"]: f["fit"] for f in small["files"]}
    assert fits["BF16"] in ("slow", "too_big") and fits["BF16"] != "fits"
    best = next(f for f in small["files"] if f.get("best"))
    assert best["quant"] in ("Q4_K_M", "Q2_K")


def test_diffusers_repo_explains_and_points_at_a_one_file_copy(client, hub, monkeypatch):
    _gpu(monkeypatch, 24576)
    d = client.get("/api/image-hub/hf/repo?repo=Tongyi-MAI/Z-Image-Turbo").json()
    assert d["unsupported"] and not d["files"] and d["diffusers_only"]
    assert d["ready_copy"]["repo"] == "Comfy-Org/z_image_turbo"
    mixed = client.get("/api/image-hub/hf/repo?repo=unsloth/Z-Image-GGUF").json()
    assert [f["path"] for f in mixed["files"]] == ["z-image-Q8_0.gguf", "z-image-Q4_K_M.gguf"]


def test_gguf_download_is_accepted_but_other_formats_are_not(client, monkeypatch):
    from burrow import downloads
    seen = {}
    monkeypatch.setattr(downloads.manager, "start_image", lambda **k: seen.update(k) or {"id": "x"})
    r = client.post("/api/image-downloads", json={"source": "hf", "repo": "unsloth/Z-Image-Turbo-GGUF",
                                                  "path": "z-image-turbo-Q4_K_M.gguf", "size_bytes": 10, "family": "zimage"})
    assert r.status_code == 200, r.text
    assert seen["kind_hint"] == "diffusion_model" and seen["items"][0]["dest"] == "z-image-turbo-Q4_K_M.gguf"
    assert seen["name"].endswith("z-image-turbo-Q4_K_M")
    bad = client.post("/api/image-downloads", json={"source": "hf", "repo": "someone/old-ckpt", "path": "model.ckpt"})
    assert bad.status_code == 400


def test_recommended_setups_offer_the_full_zimage_next_to_turbo():
    from burrow import recommend
    data = json.loads((Path(recommend.__file__).with_name("recommendations.json")).read_text(encoding="utf-8"))
    assert data["models"]["zimage-base"]["path"].endswith("z_image_bf16.safetensors")
    assert data["models"]["zimage-base-int8"]["repo"] == "Comfy-Org/z_image"
    for s in data["setups"]:
        keys = [p["model"] for p in s["picks"]] + s.get("alternatives", [])
        if "zimage-turbo" in keys:
            assert "zimage-base" in keys, s["project"]
        if "zimage-turbo-int8" in keys:
            assert "zimage-base-int8" in keys, s["project"]


def test_addon_check_runs_the_engine_with_real_folders(tmp_path, monkeypatch):
    """The desktop build's self-test (comfy.addon_check): the engine refuses folders that don't exist yet."""
    from burrow import comfy, config
    fake = tmp_path / "main.py"
    fake.write_text(
        "import os, sys\n"
        "a = sys.argv\n"
        "for flag in ('--user-directory', '--temp-directory', '--output-directory', '--input-directory'):\n"
        "    p = a[a.index(flag) + 1]\n"
        "    if not os.path.isdir(p):\n"
        "        sys.exit(f'main.py: error: argument {flag}: The path {p!r} does not exist.')\n"
        "assert '--quick-test-for-ci' in a and 'ComfyUI-GGUF' in a\n"
        "print('   0.1 seconds: /x/ComfyUI-GGUF')\n")
    monkeypatch.setattr(config, "COMFY_MAIN", str(fake))
    monkeypatch.setattr(config, "COMFY_PYTHON", sys.executable)
    assert comfy.addon_check(60) == ""
    fake.write_text("print('   0.0 seconds (IMPORT FAILED): /x/ComfyUI-GGUF')\n")
    assert "failed to load" in comfy.addon_check(60)
