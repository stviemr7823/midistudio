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


@dataclass(frozen=True, slots=True)
class _HistoryEntry:
    label: str
    content: bytes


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
        history_limit: int = 64,
        history_bytes: int = 32 * 1024 * 1024,
    ):
        if type(history_limit) is not int or history_limit < 0:
            raise ValueError("Invalid transaction history limit")

        if type(history_bytes) is not int or history_bytes < 0:
            raise ValueError("Invalid transaction history budget")

        self._history_limit = history_limit
        self._history_budget = history_bytes

        self._undo_history: list[_HistoryEntry] = []
        self._redo_history: list[_HistoryEntry] = []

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

    @property
    def can_undo(self) -> bool:
        return not self._closed and bool(self._undo_history)

    @property
    def can_redo(self) -> bool:
        return not self._closed and bool(self._redo_history)

    @property
    def undo_label(self) -> str | None:
        if not self.can_undo:
            return None

        return self._undo_history[-1].label

    @property
    def redo_label(self) -> str | None:
        if not self.can_redo:
            return None

        return self._redo_history[-1].label

    @property
    def undo_depth(self) -> int:
        return len(self._undo_history)

    @property
    def redo_depth(self) -> int:
        return len(self._redo_history)

    @property
    def history_bytes(self) -> int:
        return sum(
            len(entry.content)
            for entry in (
                self._undo_history + self._redo_history
            )
        )

    def _bounded_history(self, undo, redo):
        """Prepare bounded histories without changing live state.

        Oldest undo entries are discarded first. Redo entries
        furthest from the current revision are discarded next.
        """

        undo = list(undo)
        redo = list(redo)

        retained = sum(
            len(entry.content)
            for entry in undo + redo
        )

        while (
            len(undo) + len(redo) > self._history_limit
            or retained > self._history_budget
        ):
            if undo:
                removed = undo.pop(0)
            elif redo:
                removed = redo.pop(0)
            else:
                break

            retained -= len(removed.content)

        return undo, redo

    def _clear_history(self) -> None:
        self._undo_history.clear()
        self._redo_history.clear()

    def _validate_history_content(
        self,
        content: bytes,
        validate: Callable[[Path], None] | None,
    ) -> None:
        """Validate retained content before exact-byte restoration."""

        with tempfile.TemporaryDirectory(
            prefix="history-candidate-",
            dir=self._working_path.parent,
        ) as temporary:
            candidate = Path(temporary) / "candidate.mid"

            candidate.write_bytes(content)

            mido.MidiFile(str(candidate))

            if validate is not None:
                validate(candidate)

            if candidate.read_bytes() != content:
                raise RuntimeError(
                    "History validator modified candidate"
                )

    def _restore_history(
        self,
        *,
        undo: bool,
        validate: Callable[[Path], None] | None,
    ) -> bool:
        self._require_open()

        origin = (
            self._undo_history
            if undo
            else self._redo_history
        )

        if not origin:
            return False

        entry = origin[-1]

        current = self._working_path.read_bytes()

        opposite = _HistoryEntry(
            entry.label,
            current,
        )

        if undo:
            next_undo = self._undo_history[:-1]

            next_redo = (
                self._redo_history + [opposite]
            )
        else:
            next_undo = (
                self._undo_history + [opposite]
            )

            next_redo = self._redo_history[:-1]

        next_undo, next_redo = self._bounded_history(
            next_undo,
            next_redo,
        )

        self._validate_history_content(
            entry.content,
            validate,
        )

        # Publication is the commit point.
        # No live history changes precede it.
        _atomic_write(
            self._working_path,
            entry.content,
        )

        self._undo_history = next_undo
        self._redo_history = next_redo

        self._revision += 1

        return True

    def undo(
        self,
        *,
        validate: Callable[[Path], None] | None = None,
    ) -> bool:
        """Restore the previous retained musical state."""

        return self._restore_history(
            undo=True,
            validate=validate,
        )

    def redo(
        self,
        *,
        validate: Callable[[Path], None] | None = None,
    ) -> bool:
        """Restore the next retained musical state."""

        return self._restore_history(
            undo=False,
            validate=validate,
        )

    def edit(
        self,
        transform: Callable[[mido.MidiFile], None],
        *,
        validate: Callable[[Path], None] | None = None,
        label: str = "MIDI Edit",
    ) -> bool:
        """Commit a validated transformation.

        Return True when working content changes.
        Failed and byte-identical operations do not advance revision.
        The optional validator may reject a candidate by raising.
        """
        self._require_open()

        if not isinstance(label, str):
            raise ValueError("History label must be text")

        label = label.strip() or "MIDI Edit"

        previous_content = self._working_path.read_bytes()

        midi = mido.MidiFile(str(self._working_path))
        transform(midi)

        with tempfile.TemporaryDirectory(
            prefix="candidate-",
            dir=self._working_path.parent,
        ) as temporary:
            candidate = Path(temporary) / "candidate.mid"

            midi.save(str(candidate))

            content = candidate.read_bytes()

            mido.MidiFile(str(candidate))

            if validate is not None:
                validate(candidate)

            if candidate.read_bytes() != content:
                raise RuntimeError(
                    "Edit validator modified candidate"
                )

            if content == previous_content:
                return False

            next_undo, next_redo = self._bounded_history(
                self._undo_history + [
                    _HistoryEntry(
                        label,
                        previous_content,
                    )
                ],
                [],
            )

            _atomic_write(self._working_path, content)

        self._undo_history = next_undo
        self._redo_history = next_redo

        self._revision += 1
        return True

    def revert(self, *, validate: Callable[[Path], None] | None = None) -> bool:
        """Restore the exact most recently saved MIDI content."""
        self._require_open()

        original = self._saved_content

        if original == self._working_path.read_bytes():
            self._clear_history()
            return False

        self._validate_history_content(
            original,
            validate,
        )

        _atomic_write(self._working_path, original)

        self._clear_history()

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

            self._clear_history()

            self._closed = True

    def __enter__(self) -> WorkingMidi:
        self._require_open()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()
