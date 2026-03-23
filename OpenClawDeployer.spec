# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['deploy.py'],
    pathex=[],
    binaries=[],
    datas=[('microclaw.ico', '.'), ('uninstall_microclaw.ico', '.'), ('microclaw.png', '.'), ('dist/microclaw-portable.zip', '.'), ('dist/permissions-manager-portable.zip', '.'), ('scripts/generate-skill-snapshot.js', 'scripts'), ('skills', 'skills'), ('Sandbox/Sandboxie-Plus-x64-v1.17.2.exe', '.'), ('plugins/openclaw-weixin', 'plugins/openclaw-weixin')],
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
    a.binaries,
    a.datas,
    [],
    name='MicroClawInstaller',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['microclaw.ico'],
)
