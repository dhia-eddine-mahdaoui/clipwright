# PyInstaller spec: one folder with a `clipwright` executable that needs no Python install.
#   pyinstaller packaging/clipwright.spec --noconfirm
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
datas, binaries, hidden = [], [], []
for pkg in ("clipwright", "faster_whisper", "ctranslate2", "imageio_ffmpeg", "yt_dlp", "mcp", "onnxruntime",
            "tokenizers"):
    # mcp.cli is the optional `mcp` dev command (needs typer); we only use the server side.
    d, b, h = collect_all(pkg, filter_submodules=lambda name: not name.startswith("mcp.cli"))
    datas += d
    binaries += b
    hidden += h
hidden += collect_submodules("uvicorn") + ["multipart", "python_multipart"]

icon = str(ROOT / "src/clipwright/web/clipwright.ico") if sys.platform == "win32" else None

a = Analysis(
    [str(ROOT / "packaging/launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    binaries=binaries,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "torch", "tensorflow"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="clipwright",
    console=True,  # the studio runs in a small terminal window; closing it stops Clipwright. Also needed for MCP stdio.
    icon=icon,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="clipwright", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Clipwright.app",
        icon=None,
        bundle_identifier="dev.clipwright.app",
        info_plist={"CFBundleShortVersionString": "1.0.0", "LSMinimumSystemVersion": "12.0",
                    "NSHighResolutionCapable": True},
    )
