"""Composition-specific SoundFont assignment persistence."""

import json
import os
import tempfile

from pathlib import Path

from midi_studio.audio.patch_assignments import (
    PatchAssignments,
)


def patch_path(midi_path):
    """Use the original MIDI filename, including its suffix."""
    path = Path(midi_path)
    return path.with_name(path.name + ".patches.json")


def load_assignments(midi_path):
    path = patch_path(midi_path)

    try:
        with path.open("r", encoding="utf-8") as source:
            data = json.load(source)
    except FileNotFoundError:
        return PatchAssignments()
    except (ValueError, OSError) as exc:
        raise ValueError(
            f"Could not read patch configuration: {path}: {exc}"
        ) from exc

    try:
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")

        if not isinstance(data.get("assignments"), list):
            raise ValueError("Expected an assignment list")

        for entry in data["assignments"]:
            if not isinstance(entry, dict):
                raise ValueError("Invalid assignment entry")

            font = entry.get("soundfont")

            if not isinstance(font, str) or not font.strip():
                raise ValueError("Invalid SoundFont path")

        return PatchAssignments.from_dict(data)

    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError(
            f"Invalid patch configuration: {path}: {exc}"
        ) from exc


def save_assignments(midi_path, assignments):
    """Replace the sidecar atomically.

    An empty registry requires no configuration file.
    Existing overrides are removed when explicitly saved empty.
    """
    if not isinstance(assignments, PatchAssignments):
        raise TypeError("Expected PatchAssignments")

    path = patch_path(midi_path)

    if not assignments.entries:
        path.unlink(missing_ok=True)
        return

    payload = json.dumps(
        assignments.to_dict(),
        indent=2,
        ensure_ascii=False,
        sort_keys=True,
    ) + "\n"

    temporary = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as output:
            temporary = Path(output.name)
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())

        os.replace(temporary, path)

    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def missing_soundfonts(assignments):
    """Report unavailable libraries without discarding assignments."""
    return tuple(
        path for path in assignments.required_soundfonts()
        if not Path(path).is_file()
    )
