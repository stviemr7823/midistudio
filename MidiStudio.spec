# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

block_cipher = None

# Locate Homebrew prefix (Apple Silicon vs. Intel)
brew_prefix = Path("/opt/homebrew") if Path("/opt/homebrew/bin/fluidsynth").exists() else Path("/usr/local")

binaries = []
for rel in (
    "bin/fluidsynth",
    "bin/ffmpeg",
    "lib/libfluidsynth.dylib",
):
    candidate = brew_prefix / rel
    if candidate.exists():
        # Preserve bin/ and lib/ structure inside Contents/Resources or bundle root
        dest = "bin" if rel.startswith("bin/") else "lib"
        binaries.append((str(candidate), dest))

# Include any dynamic libraries PySide6 / PyOpenGL need
binaries += collect_dynamic_libs("PySide6")
binaries += collect_dynamic_libs("OpenGL")

datas = [
    (str(Path(SPECPATH) / "midi_studio/data/fonts/NotoMusic-Regular.ttf"), "midi_studio/data/fonts"),
    (str(Path(SPECPATH) / "midi_studio/data/fonts/OFL.txt"), "midi_studio/data/fonts"),
]
datas += collect_data_files("PySide6", include_py_files=False)

hiddenimports = [
    "mido.backends.rtmidi",
    "OpenGL.platform.darwin",
]

a = Analysis(
    ["midi_studio/main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MIDI Studio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="MIDI Studio",
)

app = BUNDLE(
    coll,
    name="MIDI Studio.app",
    icon=None,  # Optional: path to a .icns file
    bundle_identifier="com.midistudio.app",
    info_plist={
        "NSHighResolutionCapable": True,
    },
)
