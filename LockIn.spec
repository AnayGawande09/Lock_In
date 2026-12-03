# -*- mode: python ; coding: utf-8 -*-
#
# PyInstaller build spec for LockIn (one-folder build).
#
# Build:   .venv\Scripts\pyinstaller.exe LockIn.spec
# Output:  dist\LockIn\LockIn.exe (+ its _internal dependencies folder)
#
# After building, copy your .env file into dist\LockIn\ next to LockIn.exe
# so the AI Study Companion can read GEMINI_API_KEY. lockin.db is created
# there automatically on first run (see src/utils/helpers.get_app_base_dir).

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[('src/styles/dark.qss', 'src/styles'), ('src/styles/light.qss', 'src/styles'), ('assets/logo.png', 'assets'), ('assets/mascot.png', 'assets')],
    hiddenimports=[],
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
    [],
    exclude_binaries=True,
    name='LockIn',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='LockIn',
)
