"""Cross-platform binary, library, and default path resolution (macOS & Linux)."""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import shutil
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QStandardPaths

IS_MACOS = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

_MACOS_BIN_DIRS = (
    Path("/opt/homebrew/bin"),
    Path("/usr/local/bin"),
)

_MACOS_LIB_CANDIDATES = (
    "/opt/homebrew/lib/libfluidsynth.dylib",
    "/usr/local/lib/libfluidsynth.dylib",
    "/opt/homebrew/opt/fluid-synth/lib/libfluidsynth.dylib",
    "/usr/local/opt/fluid-synth/lib/libfluidsynth.dylib",
)

_LINUX_LIB_CANDIDATES = (
    "libfluidsynth.so.3",
    "libfluidsynth.so.2",
    "libfluidsynth.so",
)

_LINUX_SF_CANDIDATES = (
    Path("/usr/share/sounds/sf2/FluidR3_GM.sf2"),
    Path("/usr/share/soundfonts/FluidR3_GM.sf2"),
    Path("/usr/share/soundfonts/default.sf2"),
    Path("/usr/share/sounds/sf2/TimGM6mb.sf2"),
)

_MACOS_SF_CANDIDATES = (
    Path("/System/Library/Components/CoreAudio.component/Contents/Resources/gs_instruments.dls"),
    Path("/opt/homebrew/share/soundfonts/default.sf2"),
    Path("/usr/local/share/soundfonts/default.sf2"),
)


def _frozen_bundle_dir() -> Optional[Path]:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return None


def find_executable(name: str) -> Optional[str]:
    """Locate a CLI executable in a frozen bundle, on PATH, or in Homebrew dirs."""
    bundle_dir = _frozen_bundle_dir()
    if bundle_dir is not None:
        bundled_bin = bundle_dir / "bin" / name
        if bundled_bin.is_file() and os.access(bundled_bin, os.X_OK):
            return str(bundled_bin)

    found = shutil.which(name)
    if found:
        return found

    if IS_MACOS:
        for directory in _MACOS_BIN_DIRS:
            candidate = directory / name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
    return None


def find_libfluidsynth() -> Optional[str]:
    """Locate the libfluidsynth shared library for live playback."""
    bundle_dir = _frozen_bundle_dir()
    if bundle_dir is not None and IS_MACOS:
        bundled_lib = bundle_dir / "lib" / "libfluidsynth.dylib"
        if bundled_lib.is_file():
            return str(bundled_lib)

    if IS_MACOS:
        for path in _MACOS_LIB_CANDIDATES:
            if Path(path).is_file():
                return path
        return ctypes.util.find_library("fluidsynth")

    found = ctypes.util.find_library("fluidsynth")
    if found:
        return found
    for candidate in _LINUX_LIB_CANDIDATES:
        try:
            ctypes.CDLL(candidate)
        except OSError:
            continue
        return candidate
    return None



def find_fluidsynth_cli() -> Optional[str]:
    return find_executable("fluidsynth")

def find_mp3_encoder() -> tuple[Optional[str], str]:
    ffmpeg = find_executable("ffmpeg")
    if ffmpeg:
        return ffmpeg, "ffmpeg"
    lame = find_executable("lame")
    if lame:
        return lame, "lame"
    return None, ""

def install_hint(tool: str) -> str:
    if tool == "fluidsynth":
        return "brew install fluid-synth" if IS_MACOS else "sudo apt install fluidsynth"
    if tool == "mp3":
        return "brew install ffmpeg" if IS_MACOS else "sudo apt install ffmpeg"
    return ""

def default_audio_driver() -> Optional[str]:
    """Return the preferred FluidSynth audio driver for the current OS."""
    if IS_MACOS:
        return "coreaudio"
    return None


def bundled_soundfont() -> Optional[str]:
    """Return a SoundFont/DLS file from soundfonts/ or the legacy soundfont/ directory."""
    project_root = Path(__file__).resolve().parent.parent
    for directory in ("soundfonts", "soundfont"):
        sf_dir = project_root / directory
        for pattern in ("*.sf2", "*.sf3", "*.dls"):
            matches = sorted(path for path in sf_dir.glob(pattern) if path.is_file())
            if matches:
                return str(matches[0])
    return None


def default_soundfont() -> Optional[str]:
    """Return the bundled SoundFont first, then system defaults."""
    bundled = bundled_soundfont()
    if bundled:
        return bundled
    candidates = _MACOS_SF_CANDIDATES if IS_MACOS else _LINUX_SF_CANDIDATES
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def app_cache_dir() -> Path:
    """Return a writable cache directory via QStandardPaths."""
    raw = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
    path = Path(raw) if raw else Path.home() / ".cache" / "midi_studio"
    path.mkdir(parents=True, exist_ok=True)
    return path


def user_profiles_path() -> Path:
    raw = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
    base = Path(raw) if raw else Path.home() / ".config" / "midi_studio"
    return base / "instruments_user.json"


def default_dry_wav_cache_dir() -> Path:
    raw = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
    base = Path(raw) if raw else Path.home() / ".cache" / "midi_studio"
    return base / "dry_wav"
