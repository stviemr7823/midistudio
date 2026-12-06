"""Private, revisioned MIDI working documents.

The source file is never implicitly modified.
Editing operations validate a candidate before committing it.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import stat
from dataclasses import dataclass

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


@dataclass(frozen=True)
class SavePlan:
    """Destination observation for a single save confirmation."""

    target: Path
    observed: tuple[int, int, int, int, int, int, str] | None
    revision: int
    fingerprint: str
    source: Path
    externally_changed: bool

    @property
    def requires_overwrite(self) -> bool:
        return self.observed is not None


def _observe_target(path: Path):
    """Reject nonregular files, including symbolic links."""
    try:
        before = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(before.st_mode):
        raise ValueError("Save destination must be a regular file")
    digest = _digest(path)
    after = path.lstat()
    def identity(value):
        return (value.st_dev, value.st_ino, value.st_size,
                value.st_mtime_ns, value.st_ctime_ns, value.st_mode)
    if identity(before) != identity(after):
        raise RuntimeError("Save destination changed during inspection")
    return (*identity(after), digest)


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
            self._initial_source_path = self._source_path
            self._saved_content = content
            self._saved_digest = self._original_digest
            self._saved_target_state = _observe_target(self._source_path)
            if (self._saved_target_state is None or
                    self._saved_target_state[-1] != self._saved_digest):
                raise RuntimeError("MIDI source changed during opening")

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
    def initial_source_path(self) -> Path:
        return self._initial_source_path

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
        return _digest(self._working_path) != self._saved_digest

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

    def revert(self, *, validate: Callable[[Path], None] | None = None) -> bool:
        """Restore the exact most recently saved MIDI content."""
        self._require_open()

        original = self._saved_content

        if original == self._working_path.read_bytes():
            return False

        if validate is not None:
            with tempfile.TemporaryDirectory(dir=self._working_path.parent) as directory:
                candidate = Path(directory) / "candidate.mid"
                candidate.write_bytes(original)
                mido.MidiFile(str(candidate))
                validate(candidate)
        _atomic_write(self._working_path, original)
        self._revision += 1

        return True

    def plan_save(self, destination: str | Path | None = None) -> SavePlan:
        """Inspect a destination without writing or granting permission."""
        self._require_open()
        target = (self._source_path if destination is None else
                  Path(destination).expanduser().absolute())
        target = target.parent.resolve(strict=True) / target.name
        workspace = Path(self._workspace.name).resolve()
        if target == workspace or workspace in target.parents:
            raise ValueError("Cannot save inside document workspace")
        observed = _observe_target(target)
        return SavePlan(
            target, observed, self._revision, self.fingerprint,
            self._source_path,
            target == self._source_path and (observed is None or
                observed != self._saved_target_state),
        )

    def save(self, plan: SavePlan, *, overwrite: bool = False) -> bool:
        """Save exact working bytes; require explicit permission to replace.

        Return False for an unchanged current file. A stale plan must be
        inspected and confirmed again. Serialized application operations only;
        an external writer can still race the final replacement syscall.
        """
        self._require_open()
        if plan != self.plan_save(plan.target):
            raise RuntimeError("Save plan is stale; inspect destination again")
        if (plan.target == self._source_path and not self.dirty
                and not plan.externally_changed):
            return False
        if plan.requires_overwrite and not overwrite:
            raise FileExistsError("Explicit overwrite confirmation required")
        content = self._working_path.read_bytes()
        fd, name = tempfile.mkstemp(prefix=".midistudio-save-",
                                    suffix=".tmp", dir=plan.target.parent)
        candidate = Path(name)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                if plan.observed is not None:
                    os.fchmod(stream.fileno(), stat.S_IMODE(plan.observed[5]) & 0o777)
                os.fsync(stream.fileno())
            mido.MidiFile(str(candidate))
            if candidate.read_bytes() != content:
                raise RuntimeError("Save candidate content mismatch")
            if plan != self.plan_save(plan.target):
                raise RuntimeError("Save plan is stale; inspect destination again")
            if plan.observed is None:
                # Atomic no-clobber publication even if a new file appears.
                os.link(candidate, plan.target)
                candidate.unlink()
            else:
                os.replace(candidate, plan.target)
            # Publication is the commit point. Do not read the target again
            # to establish saved content: an external writer may alter it.
            self._source_path = plan.target
            self._saved_content = content
            self._saved_digest = hashlib.sha256(content).hexdigest()
            # Observe the published file for future external-change warnings.
            # If it cannot be observed, conservatively treat it as changed.
            try:
                observed = _observe_target(plan.target)
                self._saved_target_state = (observed if observed is not None
                    and observed[-1] == self._saved_digest else None)
            except (OSError, ValueError, RuntimeError):
                self._saved_target_state = None
        finally:
            candidate.unlink(missing_ok=True)
        return True

    def export(self, destination: str | Path) -> Path:
        """Write a separate MIDI file without overwriting existing files."""
        self._require_open()

        target = Path(destination).expanduser().absolute()

        if target.resolve() in (self._source_path, self._initial_source_path):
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
