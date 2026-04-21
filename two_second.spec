# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path


ROOT = Path.cwd()
version_ns: dict[str, str] = {}
exec((ROOT / "src" / "two_second" / "__init__.py").read_text(encoding="utf-8"), version_ns)


a = Analysis(
    [str(ROOT / "scripts" / "packaged_entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=[],
    hiddenimports=["tkinter", "tkinter.ttk", "psutil"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="two_second",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
)
