"""Chronological organization of normalized theory evidence.

This module performs no musical inference.

Native evidence fields and source references are retained.
Storage subdivisions do not imply musical phrase boundaries.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from fractions import Fraction

from midi_studio.engine.evidence_store import EvidenceRecord


ORGANIZATION_VERSION = "theory-organization-v1"
SEQUENCE_BLOCK = 64
INDEX_BLOCK = 256
NOTE_BLOCK = 128


def tick(value):

    if type(value) is int:
        return Fraction(value)

    if isinstance(value, dict):
        if set(value) == {"$fraction"}:
            return Fraction(*value["$fraction"])

    raise ValueError(f"Invalid tick representation: {value!r}")


class MusicalLocations:

    def __init__(self, measures):

        if not measures:
            raise ValueError("Missing measure map")

        self.starts = [
            tick(row["start_tick"])
            for row in measures
        ]

        self.ends = [
            tick(row["end_tick"])
            for row in measures
        ]

        for i, (start, end) in enumerate(
            zip(self.starts, self.ends, strict=True)
        ):

            if end <= start:
                raise ValueError("Empty measure")

            if measures[i]["index"] != i:
                raise ValueError("Invalid measure index")

            if i and start != self.ends[i-1]:
                raise ValueError("Discontinuous measure map")

    def point(self, value):

        value = tick(value)

        if not self.starts[0] <= value <= self.ends[-1]:
            raise ValueError("Point outside composition")

        # A terminal event belongs to the final measure.
        return min(
            len(self.starts),
            bisect_right(self.starts, value),
        )

    def extent(self, start, end):

        a, b = tick(start), tick(end)

        if b < a:
            raise ValueError("Reversed musical extent")

        first = self.point(start)

        if b == a:
            return first, first

        if b > self.ends[-1]:
            raise ValueError("Extent outside composition")

        last = bisect_left(self.starts, b)

        return first, max(first, last)


def blocks(values, size):

    for offset in range(0, len(values), size):
        yield offset, values[offset:offset+size]


def without(mapping, *keys):

    return {
        key: value
        for key, value in mapping.items()
        if key not in keys
    }


def located(record_id, category, payload,
            location, start, end, channel=None):

    first, last = location.extent(start, end)

    return EvidenceRecord(
        record_id, category, payload,
        first, last, channel,
    )


def pattern_id(category, index):

    return f"{category}:pattern:{index:06d}"


def occurrence_id(parent, index):

    return f"{parent}:occurrence:{index:06d}"


def recurrence_records(category, data, location):

    groups = data["groups"]

    yield EvidenceRecord(
        category,
        "recurrence-index",
        {
            "native": without(data, "groups"),
            "group_count": len(groups),
        },
    )

    for index, group in enumerate(groups):

        parent = pattern_id(category, index)

        occurrences = group["occurrences"]

        yield EvidenceRecord(
            parent,
            "recurrence-pattern",
            {
                "index_id": category,
                "group_index": index,
                "native": without(group, "occurrences"),
                "occurrence_count": len(occurrences),
                "channels": sorted({
                    row["channel"]
                    for row in occurrences
                }),
            },
        )

        for j, row in enumerate(occurrences):

            yield located(
                occurrence_id(parent, j),
                "recurrence-occurrence",
                {
                    "pattern_id": parent,
                    "occurrence_index": j,
                    "native": row,
                },
                location,
                row["start_tick"],
                row["end_tick"],
                row["channel"],
            )


def continuity_records(data, location, verticals):

    runs = data["runs"]

    yield EvidenceRecord(
        "continuity",
        "continuity-index",
        {
            "native": without(
                data, "runs", "transitions", "recurrences"
            ),
            "run_count": len(runs),
            "transition_count": len(data["transitions"]),
            "recurrence_count": len(data["recurrences"]),
        },
    )

    for index, row in enumerate(runs):

        yield located(
            f"continuity:run:{index}",
            "collection-run",
            row,
            location,
            row["start_tick"],
            row["end_tick"],
        )

    for index, row in enumerate(data["transitions"]):

        measure = location.point(row["boundary_tick"])

        yield EvidenceRecord(
            f"continuity:transition:{index}",
            "collection-transition",
            row,
            measure, measure,
        )

    for index, row in enumerate(data["recurrences"]):

        left = runs[row["left_run_index"]]
        right = runs[row["right_run_index"]]

        yield located(
            f"continuity:recurrence:{index}",
            "collection-recurrence",
            row,
            location,
            left["start_tick"],
            right["end_tick"],
        )


def sequence_records(data, location):

    sequences = data["sequences"]

    exclusions = (
        "excluded_percussion_indices",
        "excluded_zero_duration_indices",
        "excluded_overlapping_indices",
    )

    yield EvidenceRecord(
        "monophonic-extraction",
        "melodic-extraction",
        {
            "native": without(
                data, "sequences", *exclusions
            ),
            "sequence_count": len(sequences),
            "exclusion_counts": {
                key: len(data[key])
                for key in exclusions
            },
        },
    )

    for key in exclusions:

        for offset, values in blocks(
            data[key], INDEX_BLOCK
        ):

            yield EvidenceRecord(
                f"monophonic-extraction:{key}:{offset}",
                "melodic-exclusion",
                {
                    "kind": key,
                    "offset": offset,
                    "source_indices": values,
                },
            )

    for sequence_index, sequence in enumerate(sequences):

        parent = f"melodic-sequence:{sequence_index}"

        events = sequence["events"]

        if not events:
            raise ValueError("Empty melodic sequence")

        channel = sequence["channel"]

        yield located(
            parent,
            "melodic-sequence",
            {
                "native": without(sequence, "events"),
                "event_count": len(events),
                "block_size": SEQUENCE_BLOCK,
            },
            location,
            events[0]["start_tick"],
            max(row["end_tick"] for row in events),
            channel,
        )

        for offset, values in blocks(
            events, SEQUENCE_BLOCK
        ):

            yield located(
                f"{parent}:events:{offset}",
                "melodic-events",
                {
                    "sequence_id": parent,
                    "offset": offset,
                    "events": values,
                },
                location,
                values[0]["start_tick"],
                max(row["end_tick"] for row in values),
                channel,
            )


def note_records(data, location):

    names = data["fields"]
    rows = data["rows"]

    channel_index = names.index("channel")
    start_index = names.index("start_tick")
    bar_index = names.index("bar")

    grouped = defaultdict(list)

    yield EvidenceRecord(
        "source-notes",
        "source-note-index",
        {
            "fields": names,
            "note_count": len(rows),
            "block_size": NOTE_BLOCK,
        },
    )

    for index, row in enumerate(rows):

        channel = row[channel_index]
        measure = location.point(row[start_index])

        if row[bar_index] + 1 != measure:
            raise ValueError(
                f"Note measure mismatch: {index}"
            )

        grouped[measure, channel].append({
            "source_index": index,
            "native": row,
        })

    for (measure, channel), values in sorted(
        grouped.items()
    ):

        for offset, portion in blocks(values, NOTE_BLOCK):

            yield EvidenceRecord(
                f"source-notes:{measure}:{channel}:{offset}",
                "source-note-onsets",
                {
                    "offset": offset,
                    "notes": portion,
                },
                measure, measure, channel,
            )


def organize_theory(load, categories, brief=None):

    """Organize normalized exports from an existing analysis.

    `load(category)` returns a normalized native payload.
    No dependency on the experimental filesystem is required.
    """

    measures = load("measures")
    location = MusicalLocations(measures)

    for category in sorted(categories):

        data = (
            measures if category == "measures"
            else load(category)
        )

        if category == "source-notes":

            yield from note_records(data, location)

        elif category in (
            "measures", "melodic-chronology"
        ):

            for index, row in enumerate(data, 1):

                yield EvidenceRecord(
                    f"{category}:{index}",
                    category, row,
                    index, index,
                )

        elif category == "verticals":

            for index, row in enumerate(data):

                yield located(
                    f"vertical:{index}",
                    "vertical",
                    row,
                    location,
                    row["start_tick"],
                    row["end_tick"],
                )

        elif category == "continuity":

            yield from continuity_records(
                data, location, None
            )

        elif category == "tonal-windows":

            for index, row in enumerate(data):

                yield EvidenceRecord(
                    f"tonal-window:{index}",
                    "tonal-window",
                    row,
                    row["start_bar_1"],
                    row["end_bar_1"],
                )

        elif category == "monophonic-extraction":

            yield from sequence_records(
                data, location
            )

        elif (
            category.startswith("recurrence-")
            and isinstance(data, dict)
            and "groups" in data
        ):

            yield from recurrence_records(
                category, data, location
            )

        elif category == "recurrence-review-examples":

            for index, row in enumerate(data):

                yield EvidenceRecord(
                    f"recurrence-review-example:{index}",
                    "recurrence-review-example",
                    row,
                )

        else:

            # Preserve composition-wide records without
            # introducing interpretations or dropping fields.
            yield EvidenceRecord(
                category, category, data
            )

    if brief is not None:

        yield EvidenceRecord(
            "existing-brief",
            "brief",
            {"text": brief},
        )


def pattern_occurrences(
    store, analysis_id, parent, *,
    offset=0,
    limit=100,
    max_payload_bytes=65536,
):

    """Bounded retrieval of occurrences in native group order."""

    if type(offset) is not int or offset < 0:
        raise ValueError("Invalid occurrence offset")

    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid occurrence limit")

    if (
        type(max_payload_bytes) is not int
        or max_payload_bytes < 1
    ):
        raise ValueError("Invalid payload budget")

    header = store.record(analysis_id, parent)

    if header is None:
        return None

    if header.category != "recurrence-pattern":
        raise ValueError("Not a recurrence pattern")

    from midi_studio.engine.evidence_store import canonical_json

    count = header.payload["occurrence_count"]
    records = []
    used = 0
    blocked = None

    for index in range(offset, min(count, offset+limit)):

        rid = occurrence_id(parent, index)

        try:

            record = store.record(
                analysis_id, rid,
                max_payload_bytes=max_payload_bytes-used,
            )

        except ValueError:

            blocked = rid
            break

        if record is None:
            raise RuntimeError("Missing pattern occurrence")

        if record.payload["pattern_id"] != parent:
            raise RuntimeError("Pattern reference mismatch")

        size = len(
            canonical_json(record.payload).encode("utf-8")
        )

        used += size
        records.append(record)

        if used == max_payload_bytes:
            break

    following = offset + len(records)

    return {
        "pattern_id": parent,
        "occurrence_count": count,
        "records": records,
        "payload_bytes": used,
        "blocked_record_id": blocked,
        "next_offset": (
            following if following < count else None
        ),
    }
