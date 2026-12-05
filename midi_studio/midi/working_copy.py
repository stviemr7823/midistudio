"""Private, revisioned MIDI working documents.

The source file is never implicitly modified.
Editing operations validate a candidate before committing it.
"""

from __future__ import annotations

import hashlib
import os
import tempfile

from pathlib import Path
from typing import Callable

import mido


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _atomic_write(path: Path, content: bytes) -> None:
    """Replace a file only after its complete content is written."""
    fd, name = tempfile.mkstemp(
        prefix=".midistudio-",
        suffix=".tmp",
        dir=path.parent,
    )
    candidate = Path(name)

    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(candidate, path)

    finally:
        candidate.unlink(missing_ok=True)


class WorkingMidi:
    """One independently owned, editable MIDI document.

    Intended for serialized operations by its owning application.
    Concurrent edits are not supported.
    """

    def __init__(
        self,
        source_path: str | Path,
        *,
        cache_root: str | Path | None = None,
    ):
        self._source_path = (
            Path(source_path).expanduser().resolve(strict=True)
        )

        if not self._source_path.is_file():
            raise ValueError("MIDI source must be a regular file")

        self._workspace = tempfile.TemporaryDirectory(
            prefix="midistudio-working-",
            dir=cache_root,
        )

        self._closed = False
        self._revision = 0

        root = Path(self._workspace.name)
        original_dir = root / "original"
        working_dir = root / "working"

        original_dir.mkdir()
        working_dir.mkdir()

        self._original_path = (
            original_dir / self._source_path.name
        )
        self._working_path = (
            working_dir / self._source_path.name
        )

        try:
            content = self._source_path.read_bytes()

            self._original_path.write_bytes(content)
            mido.MidiFile(str(self._original_path))

            self._working_path.write_bytes(content)
            self._original_digest = _digest(self._original_path)

        except BaseException:
            self.close()
            raise

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("Working MIDI document is closed")

    @property
    def source_path(self) -> Path:
        return self._source_path

    @property
    def working_path(self) -> Path:
        self._require_open()
        return self._working_path

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def dirty(self) -> bool:
        self._require_open()
        return _digest(self._working_path) != self._original_digest

    @property
    def fingerprint(self) -> str:
        self._require_open()
        return _digest(self._working_path)

    def edit(
        self,
        transform: Callable[[mido.MidiFile], None],
        *,
        validate: Callable[[Path], None] | None = None,
    ) -> bool:
        """Commit a validated transformation.

        Return True when working content changes.
        Failed and byte-identical operations do not advance revision.
        The optional validator may reject a candidate by raising.
        """
        self._require_open()

        midi = mido.MidiFile(str(self._working_path))
        transform(midi)

        with tempfile.TemporaryDirectory(
            prefix="candidate-",
            dir=self._working_path.parent,
        ) as temporary:
            candidate = Path(temporary) / "candidate.mid"

            midi.save(str(candidate))

            mido.MidiFile(str(candidate))

            if validate is not None:
                validate(candidate)

            content = candidate.read_bytes()

            if content == self._working_path.read_bytes():
                return False

            _atomic_write(self._working_path, content)

        self._revision += 1
        return True

    def revert(self) -> bool:
        """Restore the exact initially opened MIDI content."""
        self._require_open()

        original = self._original_path.read_bytes()

        if original == self._working_path.read_bytes():
            return False

        _atomic_write(self._working_path, original)
        self._revision += 1

        return True

    def export(self, destination: str | Path) -> Path:
        """Write a separate MIDI file without overwriting existing files."""
        self._require_open()

        target = Path(destination).expanduser().absolute()

        if target.resolve() == self._source_path:
            raise ValueError("Cannot overwrite original MIDI source")

        # Exclusive creation prevents accidental replacement of
        # another composition, including existing symlinks.
        content = self._working_path.read_bytes()

        with target.open("xb") as stream:
            try:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                stream.close()
                target.unlink(missing_ok=True)
                raise

        return target

    def snapshot(self, destination: str | Path) -> Path:
        """Capture this revision in an independently owned directory.

        The caller owns the destination directory and its lifetime.
        Existing files are never overwritten.
        Subsequent edits and document closure cannot change the snapshot.
        """
        self._require_open()

        directory = Path(destination).expanduser().resolve()

        if not directory.is_dir():
            raise ValueError("Snapshot directory does not exist")

        workspace = Path(self._workspace.name).resolve()

        if directory == workspace or workspace in directory.parents:
            raise ValueError(
                "Snapshot must be outside the document workspace"
            )

        target = directory / self._source_path.name

        return self.export(target)

    def close(self) -> None:
        if not self._closed:
            self._workspace.cleanup()
            self._closed = True

    def __enter__(self) -> WorkingMidi:
        self._require_open()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()
