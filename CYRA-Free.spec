# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['main_free.py'],
    pathex=[],
    binaries=[],
    datas=[('build-resources/package-Free/assets', 'assets'), ('build-resources/package-Free/actions', 'actions'), ('build-resources/package-Free/agent', 'agent'), ('build-resources/package-Free/config', 'config'), ('build-resources/package-Free/core', 'core'), ('models/face_identity', 'models/face_identity'), ('build-resources/package-Free/memory', 'memory'), ('build-resources/package-Free/mobile', 'mobile'), ('build-resources/package-Free/ui', 'ui'), ('build-resources/package-Free/modules', 'modules'), ('build-resources/package-Free/sales_agent', 'sales_agent'), ('build-resources/package-Free/whatsapp_service', 'whatsapp_service')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['webrtcvad', 'torch', 'resemblyzer', 'transformers', 'scipy', 'sklearn', 'librosa', 'numba', 'llvmlite', 'sympy', 'mpmath', 'networkx', 'playwright', 'soundfile', 'onnxruntime', 'faster_whisper', 'ctranslate2'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='CYRA-Free',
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
    version='installer\\version_info_free.txt',
    icon=['assets\\img\\cyra-ico.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='CYRA-Free',
)
