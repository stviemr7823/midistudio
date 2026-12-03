"""Content-addressed disk cache for dry (pre-FX) rendered WAV audio."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Callable, Iterable, Optional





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

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = Path(cache_dir)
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

# Canonical analytical entries are separate from legacy
# pre-FX/export cache entries.

import wave
import fcntl

from contextlib import contextmanager
from dataclasses import dataclass, asdict

from midi_studio.audio.render_identity import (
    DryRenderIdentity,
    fingerprint_file,
)


@dataclass(frozen=True, slots=True)
class CachedAudioEvidence:
    sample_rate: int
    channels: int
    sample_width: int
    frames: int
    pcm_bytes: int
    file_bytes: int
    file_sha256: str

    @property
    def duration_seconds(self):
        return self.frames / self.sample_rate


def inspect_analytical_wav(
    path: Path,
    expected_rate: int,
) -> CachedAudioEvidence:
    """Validate canonical audio using bounded memory."""

    path = Path(path)

    with wave.open(str(path), "rb") as wf:

        rate = wf.getframerate()
        channels = wf.getnchannels()
        width = wf.getsampwidth()
        frames = wf.getnframes()

        if rate != expected_rate:
            raise ValueError("Unexpected sample rate")

        if channels != 2:
            raise ValueError("Stereo audio required")

        if width != 2:
            raise ValueError("PCM16 audio required")

        if wf.getcomptype() != "NONE":
            raise ValueError("Uncompressed PCM required")

        if frames <= 0:
            raise ValueError("Empty analytical audio")

        expected_bytes = frames * channels * width
        actual_bytes = 0

        while True:
            block = wf.readframes(65536)

            if not block:
                break

            if len(block) % (channels * width):
                raise ValueError("Incomplete PCM frame")

            actual_bytes += len(block)

        if actual_bytes != expected_bytes:
            raise ValueError("Truncated PCM payload")

    fingerprint = fingerprint_file(path)

    return CachedAudioEvidence(
        rate,
        channels,
        width,
        frames,
        actual_bytes,
        fingerprint.size,
        fingerprint.sha256,
    )


@dataclass(frozen=True, slots=True)
class AnalyticalCacheResult:
    key: str
    audio_path: Path
    metadata_path: Path
    evidence: CachedAudioEvidence
    cache_hit: bool


class AnalyticalRenderCache:
    """Validated canonical renders.

    Entries are immutable after publication during normal use.
    Invalid entries may be replaced after a successful render.

    Advisory locks serialize cooperating processes on Linux.
    """

    STORAGE_VERSION = 1

    def __init__(self, cache_dir: Path):
        self.cache_dir = (
            Path(cache_dir) / "analytical-v1"
        )
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        self.lock_dir = self.cache_dir / ".locks"
        self.lock_dir.mkdir(exist_ok=True)

    def entry_path(self, identity: DryRenderIdentity):
        return self.cache_dir / identity.key

    @contextmanager
    def _locked(self, identity):
        path = self.lock_dir / (identity.key + ".lock")

        with path.open("a+b") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)

            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def _lookup(self, identity):
        entry = self.entry_path(identity)
        audio = entry / "audio.wav"
        manifest = entry / "metadata.json"

        try:
            metadata = json.loads(
                manifest.read_text(encoding="utf-8")
            )

            if not isinstance(metadata, dict):
                return None

            if (
                metadata.get("storage_version")
                != self.STORAGE_VERSION
            ):
                return None

            if metadata.get("key") != identity.key:
                return None

            if metadata.get("identity") != identity.payload():
                return None

            evidence = inspect_analytical_wav(
                audio,
                identity.settings.sample_rate,
            )

            if metadata.get("audio") != asdict(evidence):
                return None

        except (
            OSError,
            EOFError,
            ValueError,
            TypeError,
            wave.Error,
            RuntimeError,
        ):
            return None

        return AnalyticalCacheResult(
            identity.key,
            audio,
            manifest,
            evidence,
            True,
        )

    def lookup(self, identity: DryRenderIdentity):
        """Return a validated entry, or None."""

        with self._locked(identity):
            identity.verify_inputs()
            return self._lookup(identity)

    def get_or_render(
        self,
        identity: DryRenderIdentity,
        render_fn: Callable[[Path], None],
    ) -> AnalyticalCacheResult:
        """Reuse a validated render or publish a new one.

        render_fn must finish writing the requested WAV
        before returning. Rendering failures propagate.
        """

        with self._locked(identity):

            identity.verify_inputs()

            existing = self._lookup(identity)

            if existing is not None:
                return existing

            final = self.entry_path(identity)

            with tempfile.TemporaryDirectory(
                prefix="." + identity.key[:12] + "_",
                dir=self.cache_dir,
            ) as tmp:

                stage = Path(tmp) / "entry"
                stage.mkdir()

                audio = stage / "audio.wav"
                manifest = stage / "metadata.json"

                render_fn(audio)

                evidence = inspect_analytical_wav(
                    audio,
                    identity.settings.sample_rate,
                )

                # Do not publish audio under stale source identity.
                identity.verify_inputs()

                metadata = identity.metadata()
                metadata.update({
                    "storage_version": self.STORAGE_VERSION,
                    "audio": asdict(evidence),
                })

                manifest.write_text(
                    json.dumps(
                        metadata,
                        sort_keys=True,
                        indent=2,
                        allow_nan=False,
                    ),
                    encoding="utf-8",
                )

                # Flush both completed files before publication.
                for file in (audio, manifest):
                    with file.open("rb") as f:
                        os.fsync(f.fileno())

                # Remove an invalid previous entry only after
                # the replacement has passed all validation.
                if final.is_symlink() or final.is_file():
                    final.unlink()
                elif final.exists():
                    shutil.rmtree(final)

                # Same-filesystem directory rename publishes
                # the audio and manifest together.
                os.replace(stage, final)

            return AnalyticalCacheResult(
                identity.key,
                final / "audio.wav",
                final / "metadata.json",
                evidence,
                False,
            )
