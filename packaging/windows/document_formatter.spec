# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]

datas = [
    (str(ROOT / "templates"), "templates"),
    (str(ROOT / "app" / "storage" / "graphs" / "gost_7_32_2017.json"), "bundled_storage/graphs"),
    (str(ROOT / "app" / "storage" / "standards" / "gost_7_32_2017"), "bundled_storage/standards/gost_7_32_2017"),
]
binaries = []
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "multipart",
    "python_multipart",
]

for pkg in ("chromadb", "fastembed", "onnxruntime", "tokenizers", "pymupdf"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

for pkg in ("docx", "certifi", "jinja2"):
    datas += collect_data_files(pkg)

hiddenimports += collect_submodules("app", filter=lambda name: name != "app.legacy" and not name.startswith("app.legacy."))

a = Analysis(
    [str(ROOT / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "scipy",
        "torch",
        "pytest",
        "IPython",
        "notebook",
        "app.legacy",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DocumentFormatter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="DocumentFormatter",
)
