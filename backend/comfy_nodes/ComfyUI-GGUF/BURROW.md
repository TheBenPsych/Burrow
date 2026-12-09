# Bundled picture-engine add-on

- **ComfyUI-GGUF** by City96, Apache-2.0 (see LICENSE): https://github.com/city96/ComfyUI-GGUF
  Copied from its `main` branch on 2026-12-09 (pyproject version 2.0.0). Only `__init__.py` was changed (it adds
  `vendor/` to Python's search path when `gguf` isn't installed).
- **gguf** 0.19.0 (the GGUF reader from llama.cpp), MIT (see vendor/gguf/LICENSE): https://pypi.org/project/gguf/
  The `scripts` folder and the `gguf.py` shim were left out.

Burrow points ComfyUI at this folder (extra_model_paths `custom_nodes`) and starts it with
`--disable-all-custom-nodes --whitelist-custom-nodes ComfyUI-GGUF`, so this is the only add-on that ever loads.
To update: copy the newer upstream files over these, keep the `__init__.py` block, and run the tests.
