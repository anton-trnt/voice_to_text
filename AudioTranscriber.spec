# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[('main_window.ui', '.')],
    hiddenimports=[
        'whisper',
        'torch',
        'torchaudio',
        'numpy',
        'vlc',
        'gc',
        'json',
        'threading',
        'os',
        'sys',
        'warnings',
        'pyqt6',
        'PyQt6.QtCore',
        'PyQt6.QtWidgets',
        'PyQt6.QtGui',
        'PyQt6.uic',
        'ctypes',
        'tempfile',
        'subprocess',
        're',
        'math',
        'time',
        'itertools',
        'collections',
        'dataclasses',
        'typing',
        'enum',
        'struct',
        'hashlib',
        'base64',
        'glob',
        'shutil',
        'pathlib'
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='AudioTranscriber',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,           # True = показать консоль, False = скрыть
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,              # Укажите путь к иконке, например 'icon.ico'
    copyright='Copyright (c) 2024',
    version='1.0.0'
)

# Для сборки одного файла с консолью (как вы просили)
# Если нужен без консоли, замените console=True на console=False