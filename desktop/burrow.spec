# PyInstaller recipe for the Burrow desktop app (v0.33.0). Built on GitHub's Windows machines by
# .github/workflows/desktop.yml: the frontend is built first and copied into backend/burrow/static.
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
datas = [(str(ROOT / "CHANGELOG.md"), "."), (str(ROOT / "desktop" / "burrow.ico"), ".")]
binaries = []
import sys
sys.path.insert(0, str(ROOT / "backend"))
hiddenimports = collect_submodules("burrow") + collect_submodules("uvicorn") + ["webview.platforms.winforms",
                                                                               "webview.platforms.edgechromium"]
# Burrow's own files that aren't code: the web page, fonts, recipes, word lists (listed by hand: the burrow package
# isn't importable while this recipe runs, so PyInstaller's own collector would miss them).
PKG = ROOT / "backend" / "burrow"
for f in PKG.rglob("*"):
    if f.is_file() and f.suffix not in (".py", ".pyc") and "__pycache__" not in f.parts:
        datas.append((str(f), str(Path("burrow") / f.parent.relative_to(PKG))))
# v0.88: picture-engine add-ons bundled with Burrow (run by ComfyUI's own Python, so kept as plain files, .py included)
for f in (ROOT / "backend" / "comfy_nodes").rglob("*"):
    if f.is_file() and f.suffix != ".pyc" and "__pycache__" not in f.parts:
        datas.append((str(f), str(Path("comfy_nodes") / f.parent.relative_to(ROOT / "backend" / "comfy_nodes"))))
for pkg in ("kokoro_onnx", "faster_whisper", "onnxruntime", "webview", "py7zr", "docx", "pptx", "openpyxl", "fpdf",
            "certifi", "tokenizers", "espeakng_loader", "language_tags", "phonemizer", "soundfile", "_soundfile_data", "playwright",
            "av", "fontTools"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:  # a package that isn't installed is simply left out
        continue
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis([str(ROOT / "desktop" / "launcher.py")], pathex=[str(ROOT / "backend")], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, excludes=["tkinter", "matplotlib", "pytest"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Burrow", icon=str(ROOT / "desktop" / "burrow.ico"),
          console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Burrow", upx=False)
