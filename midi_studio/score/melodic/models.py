"""Source-stage records. Window fields retain frozen serialization for parity."""
from dataclasses import dataclass
from typing import TypedDict, Any

class SourceNote(TypedDict):
    id: str
    part: str
    track: int
    channel: int
    program: int
    pitch: int
    velocity: int
    start: int
    end: int
    duration: int
    off_event: int

@dataclass(frozen=True)
class SourceEvidence:
    notes: list[SourceNote]
    beats: list[dict[str, Any]]
    beat_parts: list[dict[str, Any]]
    measures: list[dict[str, Any]]
    measure_parts: list[dict[str, Any]]
    opening_probe: list[SourceNote]
    parts: dict[str, dict[str, Any]]
    program_changes: list[dict[str, Any]]
    pairing_diagnostics: dict[str, Any]
    summary: dict[str, Any]
