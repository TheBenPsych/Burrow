# PyInstaller recipe for the Burrow desktop app (v0.33.0). Built on GitHub's Windows machines by
# .github/workflows/desktop.yml: the frontend is built first and copied into backend/burrow/static.
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
datas = [(str(ROOT / "CHANGELOG.md"), "."), (str(ROOT / "desktop" / "burrow.ico"), ".")]
binaries = []
hiddenimports = collect_submodules("burrow") + collect_submodules("uvicorn") + ["webview.platforms.winforms",
                                                                               "webview.platforms.edgechromium"]
datas += collect_data_files("burrow", include_py_files=False)  # the web page, fonts, recipes, word lists
for pkg in ("kokoro_onnx", "faster_whisper", "onnxruntime", "webview", "py7zr", "docx", "pptx", "openpyxl", "fpdf",
            "certifi", "tokenizers", "espeakng_loader", "language_tags", "phonemizer"):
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
