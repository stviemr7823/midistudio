"""Explicit per-channel SoundFont assignments.

Channel numbers are zero-based.
SoundFont identifiers are resolved separately for
each native synthesizer instance.
"""

from dataclasses import dataclass
from pathlib import Path


def canonical_path(path):
    if not str(path).strip():
        raise ValueError("Empty SoundFont path")
    return str(Path(path).expanduser().resolve())


def validate_integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Invalid {label}: {value}")


@dataclass(frozen=True)
class PatchAssignment:
    channel: int
    soundfont: str
    bank: int
    program: int

    def __post_init__(self):
        validate_integer(self.channel, 0, 15, "channel")
        validate_integer(self.bank, 0, 16383, "bank")
        validate_integer(self.program, 0, 127, "program")

        object.__setattr__(
            self, "soundfont",
            canonical_path(self.soundfont)
        )


@dataclass(frozen=True)
class PatchAssignments:
    """Immutable collection of explicit overrides."""

    entries: tuple[PatchAssignment, ...] = ()

    def __post_init__(self):
        entries = tuple(self.entries)

        if any(not isinstance(a, PatchAssignment)
               for a in entries):
            raise ValueError("Invalid patch assignment")

        channels = [a.channel for a in entries]

        if len(channels) != len(set(channels)):
            raise ValueError("Duplicate channel assignment")

        object.__setattr__(
            self, "entries",
            tuple(sorted(entries, key=lambda a: a.channel))
        )

    def get(self, channel):
        validate_integer(channel, 0, 15, "channel")
        return next(
            (a for a in self.entries if a.channel == channel),
            None
        )

    def assign(self, assignment):
        return PatchAssignments(
            tuple(a for a in self.entries
                  if a.channel != assignment.channel)
            + (assignment,)
        )

    def clear(self, channel):
        validate_integer(channel, 0, 15, "channel")
        return PatchAssignments(
            tuple(a for a in self.entries
                  if a.channel != channel)
        )

    def required_soundfonts(self, defaults=()):
        paths = [canonical_path(p) for p in defaults]
        paths.extend(a.soundfont for a in self.entries)
        return tuple(dict.fromkeys(paths))

    def resolve(self, loaded_soundfonts):
        """Resolve paths to native IDs, without fallback."""

        ids = {
            canonical_path(path): sf_id
            for path, sf_id in loaded_soundfonts.items()
        }

        resolved = []

        for a in self.entries:
            if a.soundfont not in ids:
                raise ValueError(
                    f"SoundFont not loaded: {a.soundfont}"
                )

            sf_id = ids[a.soundfont]

            if type(sf_id) is not int or sf_id < 0:
                raise ValueError("Invalid native SoundFont ID")

            resolved.append(
                (a.channel, sf_id, a.bank, a.program)
            )

        return tuple(resolved)

    def to_dict(self):
        return {
            "version": 1,
            "assignments": [
                {
                    "channel": a.channel,
                    "soundfont": a.soundfont,
                    "bank": a.bank,
                    "program": a.program,
                }
                for a in self.entries
            ],
        }

    @classmethod
    def from_dict(cls, data):
        if type(data.get("version")) is not int \
                or data["version"] != 1:
            raise ValueError("Unsupported assignment version")

        return cls(tuple(
            PatchAssignment(**entry)
            for entry in data["assignments"]
        ))
