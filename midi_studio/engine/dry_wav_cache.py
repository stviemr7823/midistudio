"""Content-addressed disk cache for dry (pre-FX) rendered WAV audio."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Callable, Iterable, Optional

from PySide6.QtCore import QStandardPaths


def default_dry_wav_cache_dir() -> Path:
    raw = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
    base = Path(raw) if raw else Path.home() / ".cache" / "midi_studio"
    return base / "dry_wav"


def _file_fingerprint(path: Path) -> dict[str, object]:
    resolved = path.resolve()
    try:
        st = resolved.stat()
        return {
            "path": str(resolved),
            "size": st.st_size,
            "mtime_ns": st.st_mtime_ns,
        }
    except OSError:
        return {
            "path": str(resolved),
            "missing": True,
        }


class DryWavCache:
    """Caches dry rendered WAV files keyed by MIDI, SoundFont stack, and synth settings."""

    def __init__(self, cache_dir: Optional[Path] = None) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir is not None else default_dry_wav_cache_dir()
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def make_key(
        self,
        midi_path: Path,
        soundfonts: Iterable[Path] = (),
        sample_rate: int = 44100,
        channels: int = 2,
        extra_params: Optional[dict[str, object]] = None,
    ) -> str:
        midi_resolved = Path(midi_path).resolve()
        midi_info: dict[str, object] = _file_fingerprint(midi_resolved)
        # Include file hash for small/medium MIDIs so content edits are always caught
        try:
            if midi_resolved.is_file() and midi_resolved.stat().st_size <= 32 * 1024 * 1024:
                midi_info["sha256"] = hashlib.sha256(midi_resolved.read_bytes()).hexdigest()
        except OSError:
            pass

        payload = {
            "version": 1,
            "midi": midi_info,
            "soundfonts": [_file_fingerprint(Path(sf)) for sf in soundfonts],
            "sample_rate": int(sample_rate),
            "channels": int(channels),
            "extra": extra_params or {},
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    def path_for_key(self, key: str) -> Path:
        return self.cache_dir / f"{key}.wav"

    def lookup(self, key: str) -> Optional[Path]:
        target = self.path_for_key(key)
        if target.is_file() and target.stat().st_size > 44:
            return target
        return None

    def get_or_render(
        self,
        midi_path: Path,
        render_fn: Callable[[Path], None],
        soundfonts: Iterable[Path] = (),
        sample_rate: int = 44100,
        channels: int = 2,
        extra_params: Optional[dict[str, object]] = None,
        force: bool = False,
    ) -> tuple[Path, bool]:
        """Return (wav_path, cache_hit). Calls render_fn(temp_wav_path) on miss."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        key = self.make_key(
            midi_path=midi_path,
            soundfonts=soundfonts,
            sample_rate=sample_rate,
            channels=channels,
            extra_params=extra_params,
        )
        final_path = self.path_for_key(key)

        if not force:
            existing = self.lookup(key)
            if existing is not None:
                return existing, True

        fd, tmp_name = tempfile.mkstemp(prefix=f".{key[:12]}_", suffix=".wav.tmp", dir=self.cache_dir)
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            render_fn(tmp_path)
            if not tmp_path.is_file() or tmp_path.stat().st_size <= 44:
                raise RuntimeError(f"Dry WAV render produced empty or missing file: {tmp_path}")
            shutil.move(str(tmp_path), str(final_path))
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

        return final_path, False

    def clear(self) -> int:
        """Delete cached dry WAV files and return how many were removed."""
        removed = 0
        if not self.cache_dir.is_dir():
            return 0
        for entry in self.cache_dir.glob("*.wav"):
            try:
                entry.unlink()
                removed += 1
            except OSError:
                pass
        return removed