from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class PresenceEvidence:
    source_sha256: str
    fragments: list[dict[str, Any]]
    note_membership: list[dict[str, Any]]
    doubling: list[dict[str, Any]]
    opening_probe: list[dict[str, Any]]
    part_summary: list[dict[str, Any]]
    excluded_drums: int

@dataclass(frozen=True)
class RecurrenceEvidence:
    source_sha256: str
    motives: list[dict[str, Any]]
    occurrences: list[dict[str, Any]]
    variants: list[dict[str, Any]]
    opening_probe: list[dict[str, Any]]

@dataclass(frozen=True)
class ConsolidationEvidence:
    source_sha256: str
    occurrence_review: list[dict[str, Any]]
    fragment_review: list[dict[str, Any]]
    note_evidence: list[dict[str, Any]]
    passages: list[dict[str, Any]]
    motive_priority: list[dict[str, Any]]
    opening_probe: list[dict[str, Any]]
