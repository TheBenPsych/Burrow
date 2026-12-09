# Burrow: ComfyUI-GGUF by City96 (Apache-2.0), bundled so Burrow's picture engine can run GGUF image models without
# downloading add-ons or running pip. See BURROW.md. The only change from upstream is this block: it lets the node use
# the copy of the "gguf" reader bundled next to it (vendor/gguf, MIT, from llama.cpp) when the engine has none.
import os as _os
import sys as _sys

try:
    import gguf as _gguf  # noqa: F401
except ImportError:
    _sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "vendor"))

# only import if running as a custom node
try:
    import comfy.utils
except ImportError:
    pass
else:
    from .nodes import NODE_CLASS_MAPPINGS
    NODE_DISPLAY_NAME_MAPPINGS = {k:v.TITLE for k,v in NODE_CLASS_MAPPINGS.items()}
    __all__ = ['NODE_CLASS_MAPPINGS', 'NODE_DISPLAY_NAME_MAPPINGS']
