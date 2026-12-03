"""Selective publication of native structural recurrence evidence."""

from bisect import bisect_left, bisect_right
from fractions import Fraction

from midi_studio.score.repetition import (
    Representation,
    index_repetition,
)

from midi_studio.score.consolidation import consolidate

from midi_studio.score.structural_organization import (
    recurrence_regions,
    analyze_organization,
)


MINIMUM_QUARTERS = 8
RELATIONSHIP_LIMIT = 24
REPORT_LIMIT = 8
BOUNDARY_LIMIT = 4
PAIR_BUDGET = 1_000_000


def interval_overlap(a, b, c, d):
    return max(Fraction(0), min(b, d) - max(a, c))


def select_regions(
    regions,
    ppqn,
    minimum_quarters=MINIMUM_QUARTERS,
    limit=RELATIONSHIP_LIMIT,
):
    """Select substantial disjoint passage pairs.

    Deduplicate equivalent evidence without asserting
    formal or thematic identity.
    """

    if ppqn <= 0:
        raise ValueError("Invalid PPQN")

    if limit < 0 or minimum_quarters < 0:
        raise ValueError("Invalid selection policy")

    candidates = []
    seen = set()
    rejected_short = 0
    rejected_overlap = 0
    duplicates = 0

    for region in regions:
        a, b, c, d = map(Fraction, (
            region["source_start"],
            region["source_end"],
            region["target_start"],
            region["target_end"],
        ))

        if not (a < b and c < d and b-a == d-c and c>a):
            raise ValueError("Invalid recurrence interval")

        if b-a < minimum_quarters * ppqn:
            rejected_short += 1
            continue

        if b > c:
            rejected_overlap += 1
            continue

        key = (a, b, c, d, region["shift"])

        if key in seen:
            duplicates += 1
            continue

        seen.add(key)
        candidates.append(region)

    candidates.sort(key=lambda r: (
        -Fraction(r["duration_ticks"]),
        Fraction(r["source_start"]),
        Fraction(r["target_start"]),
        -1 if r["shift"] is None else r["shift"],
    ))

    selected = []
    redundant = 0

    for region in candidates:
        a, b, c, d = map(Fraction, (
            region["source_start"],
            region["source_end"],
            region["target_start"],
            region["target_end"],
        ))

        # Suppress strongly overlapping variants of an
        # already selected relationship with the same
        # displacement and pitch-class shift.
        duplicate = False

        for previous in selected:
            x, y, u, v = map(Fraction, (
                previous["source_start"],
                previous["source_end"],
                previous["target_start"],
                previous["target_end"],
            ))

            if region["shift"] != previous["shift"]:
                continue

            if c-a != u-x:
                continue

            if (
                interval_overlap(a, b, x, y) * 5
                >= (b-a) * 4
                and
                interval_overlap(c, d, u, v) * 5
                >= (d-c) * 4
            ):
                duplicate = True
                break

        if duplicate:
            redundant += 1
            continue

        selected.append(dict(region))

        if len(selected) >= limit:
            break

    if limit == 0:
        selected = []

    return {
        "discovered": len(regions),
        "rejected_short": rejected_short,
        "rejected_overlap": rejected_overlap,
        "duplicate_intervals": duplicates,
        "eligible": len(candidates),
        "redundant_examined": redundant,
        "selected": selected,
    }


def measure_interval(rows, start, end):
    """Inclusive display bounds for a half-open tick interval."""

    starts = [
        Fraction(row["measure"]["start_tick"])
        for row in rows
    ]

    finish = Fraction(rows[-1]["measure"]["end_tick"])
    start, end = Fraction(start), Fraction(end)

    if not starts[0] <= start < end <= finish:
        raise ValueError("Interval outside chronology")

    first = bisect_right(starts, start)
    last = bisect_left(starts, end)

    return first, last


def compact_relationships(
    rows,
    scales,
    regions,
    ppqn,
    minimum_quarters=MINIMUM_QUARTERS,
    limit=RELATIONSHIP_LIMIT,
):
    selection = select_regions(
        regions,
        ppqn,
        minimum_quarters=minimum_quarters,
        limit=limit,
    )

    selected = selection.pop("selected")

    if not selected:
        return {
            **selection,
            "relationships": [],
        }

    organization = analyze_organization(
        rows, scales, selected
    )

    relationships = []

    for index, region in enumerate(selected):
        a, b, c, d = map(Fraction, (
            region["source_start"],
            region["source_end"],
            region["target_start"],
            region["target_end"],
        ))

        first, last = measure_interval(rows, a, b)
        target_first, target_last = measure_interval(
            rows, c, d
        )

        # Aggregate corresponding internal boundaries
        # across analytical scales.
        boundaries = {}

        for scale, pairs in organization[
            "recurrence"
        ]["pairs"].items():

            for pair in pairs:

                if not (
                    pair["both_convergent"]
                    and pair["shared_families"]
                ):
                    continue

                matches = [
                    ref for ref in
                    pair["contained_references"]
                    if (
                        Fraction(ref["source_start"]) == a
                        and Fraction(ref["source_end"]) == b
                        and Fraction(ref["target_start"]) == c
                        and Fraction(ref["target_end"]) == d
                        and ref["mode"] == region["mode"]
                        and ref["index"] == region["index"]
                    )
                ]

                if not matches:
                    continue

                key = (
                    pair["source_bar"],
                    pair["target_bar"],
                )

                item = boundaries.setdefault(key, {
                    "source_measure": key[0],
                    "target_measure": key[1],
                    "scales": set(),
                    "families": set(),
                })

                item["scales"].add(int(scale))
                item["families"].update(
                    pair["shared_families"]
                )

        ranked = sorted(
            boundaries.values(),
            key=lambda r: (
                -len(r["scales"]),
                -len(r["families"]),
                r["source_measure"],
            ),
        )

        examples = []

        for item in ranked[:BOUNDARY_LIMIT]:
            examples.append({
                **item,
                "scales": sorted(item["scales"]),
                "families": sorted(item["families"]),
            })

        relationships.append({
            "relationship_id": f"passage:{index}",
            "source_start_measure": first,
            "source_end_measure": last,
            "target_start_measure": target_first,
            "target_end_measure": target_last,
            "source_start_tick": str(a),
            "source_end_tick": str(b),
            "target_start_tick": str(c),
            "target_end_tick": str(d),
            "duration_quarters": str((b-a)/ppqn),
            "displacement_ticks": str(c-a),
            "start_measure_displacement": target_first-first,
            "pitch_class_shift": region["shift"],
            "evidence_mode": region["mode"],
            "native_relationship_index": region["index"],
            "boundary_count": len(boundaries),
            "boundary_examples": examples,
            "evidence_basis": [
                "timed melodic correspondence",
                "timed pitch-collection correspondence",
            ],
        })

    return {
        **selection,
        "relationships": relationships,
    }


def analyze_structural_recurrence(
    sequences,
    recurrence,
    rows,
    scales,
    ppqn,
):
    """Reuse native indexes and consolidation.

    Intermediate occurrences and matches are not published.
    """

    indexes = {
        "exact": [],
        "relative": [],
    }

    representations = {
        "exact": (
            Representation.MELODIC_COMBINED,
            Representation.VERTICAL_COLLECTION_TIMED,
            Representation.COLLECTION_RUN_TIMED,
        ),
        "relative": (
            Representation.RELATIVE_MELODIC_COMBINED,
            Representation.RELATIVE_VERTICAL_COLLECTION_TIMED,
            Representation.RELATIVE_COLLECTION_RUN_TIMED,
        ),
    }

    for mode, reps in representations.items():
        for length in (8, 16):
            for rep in reps:

                if (
                    recurrence.representation == rep
                    and recurrence.length == length
                ):
                    item = recurrence
                else:
                    item = index_repetition(
                        sequences, rep, length
                    )

                indexes[mode].append(item)

    consolidations = {
        mode: consolidate(items, pair_budget=PAIR_BUDGET)
        for mode, items in indexes.items()
    }

    accounting = {
        mode: {
            "pairs_examined": item.pairs_examined,
            "skipped_groups": len(item.skipped_groups),
            "complete": item.complete,
            "low_information_groups":
                item.low_information_groups,
            "overlapping_pairs": item.overlapping_pairs,
            "relationship_count": len(item.relationships),
        }
        for mode, item in consolidations.items()
    }

    regions = recurrence_regions(rows, consolidations)

    result = compact_relationships(
        rows, scales, regions, ppqn
    )

    result.update({
        "available": True,
        "accounting": accounting,
        "policy": {
            "lengths": [8, 16],
            "minimum_quarters": MINIMUM_QUARTERS,
            "relationship_limit": RELATIONSHIP_LIMIT,
            "report_limit": REPORT_LIMIT,
            "boundary_limit": BOUNDARY_LIMIT,
            "pair_budget_per_mode": PAIR_BUDGET,
        },
    })

    return result
