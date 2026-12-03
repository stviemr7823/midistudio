"""Exact harmonic continuity and duration-sensitive recurrence.

Harmonic roots are provisional interpretations. Pitch-class
collections remain independent of those interpretations.

No functional harmony or tonal center is inferred here.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction as F

from midi_studio.score.harmony import HarmonicAnalysis
from midi_studio.midi.measure_map import MeasureMap


@dataclass(frozen=True, slots=True)
class HarmonicRun:
    start_tick: F
    end_tick: F
    state: str
    root_pc: int | None
    structure: tuple[int, ...]
    pitch_classes: tuple[int, ...]
    observation_indices: tuple[int, ...]
    interpreted_indices: tuple[int, ...] = ()

    @property
    def duration(self):
        return self.end_tick - self.start_tick


@dataclass(frozen=True, slots=True)
class HarmonicTimelines:
    interpreted: tuple[HarmonicRun, ...]
    collections: tuple[HarmonicRun, ...]


def build_timelines(
    analysis: HarmonicAnalysis,
) -> HarmonicTimelines:
    """Preserve complete coverage and original observation indices."""

    rows = []
    previous_end = None

    for i, observation in enumerate(analysis.observations):
        v = observation.vertical
        a, b = F(v.start_tick), F(v.end_tick)

        if b <= a:
            raise ValueError("Nonpositive observation duration")

        if previous_end is not None and a != previous_end:
            raise ValueError("Noncontiguous harmonic evidence")

        previous_end = b
        pcs = tuple(sorted(set(v.pitch_classes)))
        h = observation.interpretation
        root = h.root_pc if h is not None else None

        state = (
            "classified" if root is not None
            else "unclassified" if pcs
            else "silence"
        )
        structure = (
            tuple(sorted((p-root) % 12 for p in pcs))
            if root is not None else ()
        )

        key = (state, root, structure, pcs)

        if rows and rows[-1]["key"] == key:
            rows[-1]["end"] = b
            rows[-1]["refs"].append(i)
        else:
            rows.append(dict(
                start=a, end=b, key=key, refs=[i]
            ))

    interpreted = tuple(
        HarmonicRun(
            r["start"], r["end"],
            *r["key"], tuple(r["refs"])
        )
        for r in rows
    )

    merged = []

    for i, r in enumerate(interpreted):
        key = (r.state, r.pitch_classes)

        if merged and merged[-1]["key"] == key:
            m = merged[-1]
            m["end"] = r.end_tick
            m["refs"].extend(r.observation_indices)
            m["runs"].append(i)
        else:
            merged.append(dict(
                start=r.start_tick,
                end=r.end_tick,
                key=key,
                refs=list(r.observation_indices),
                runs=[i],
            ))

    collections = tuple(
        HarmonicRun(
            r["start"], r["end"], r["key"][0],
            None, (), r["key"][1],
            tuple(r["refs"]), tuple(r["runs"])
        )
        for r in merged
    )

    return HarmonicTimelines(interpreted, collections)


@dataclass(frozen=True, slots=True)
class ProgressionOccurrence:
    run_index: int
    start_tick: F
    end_tick: F
    bar_1: int
    denominator_position: F
    duration_quarters: F
    root_pc: int | None
    overlaps_another: bool


@dataclass(frozen=True, slots=True)
class ProgressionGroup:
    signature: tuple
    occurrences: tuple[ProgressionOccurrence, ...]
    root_diverse: bool

    @property
    def duration_quarters(self):
        return self.occurrences[0].duration_quarters


@dataclass(frozen=True, slots=True)
class ProgressionScan:
    mode: str
    length: int
    eligible_windows: int
    groups: tuple[ProgressionGroup, ...]

    def select(
        self,
        minimum_quarters=0,
        *,
        require_root_diversity=False,
    ):
        """Select groups without changing underlying evidence."""

        minimum = F(minimum_quarters)

        if minimum < 0:
            raise ValueError("Negative minimum duration")

        return tuple(
            g for g in self.groups
            if g.duration_quarters >= minimum
            and (
                not require_root_diversity
                or g.root_diverse
            )
        )


def analyze_progressions(
    timelines: HarmonicTimelines,
    mapping: MeasureMap,
    *,
    lengths=(4, 8),
    modes=("absolute", "relative", "collection"),
):
    """Group exact recurrence signatures without expanding pairs.

    All individual occurrences are retained when at least two
    occurrences are nonoverlapping.

    Denominator position is zero-based within a one-based bar.
    """

    ppqn = mapping.ticks_per_beat

    if ppqn <= 0:
        raise ValueError("Positive PPQN required")

    lengths = tuple(dict.fromkeys(lengths))
    modes = tuple(dict.fromkeys(modes))

    if any(type(n) is not int or n < 2 for n in lengths):
        raise ValueError("Invalid progression length")

    if any(
        m not in ("absolute", "relative", "collection")
        for m in modes
    ):
        raise ValueError("Invalid progression mode")

    output = {}

    for mode in modes:
        runs = (
            timelines.collections if mode == "collection"
            else timelines.interpreted
        )

        for n in lengths:
            groups = defaultdict(list)
            eligible = 0

            for i in range(len(runs)-n+1):
                w = runs[i:i+n]

                if any(r.state != "classified" for r in w):
                    continue

                roots = tuple(r.root_pc for r in w)
                diverse = len(set(roots)) > 1

                if mode == "collection":
                    keys = tuple(r.pitch_classes for r in w)
                elif mode == "relative":
                    keys = tuple(
                        ((r.root_pc-roots[0]) % 12, r.structure)
                        for r in w
                    )
                else:
                    keys = tuple(
                        (r.root_pc, r.structure) for r in w
                    )

                if len(set(keys)) < 2:
                    continue

                eligible += 1

                signature = tuple(
                    (key, r.duration / ppqn)
                    for key, r in zip(keys, w)
                )

                groups[signature].append((i, diverse))

            result = []

            for signature, entries in groups.items():
                first = entries[0][0]
                last = entries[-1][0]

                if runs[last].start_tick < runs[first+n-1].end_tick:
                    continue

                occurrences = []

                for j, (i, diverse) in enumerate(entries):
                    a = runs[i].start_tick
                    b = runs[i+n-1].end_tick

                    bar = mapping.tick_to_bar(a)
                    measure = mapping.measures[bar]

                    if not measure.start_tick <= a < measure.end_tick:
                        raise ValueError("Occurrence outside measure map")

                    position = (
                        (a-measure.start_tick)
                        / F(ppqn*4, measure.denominator)
                    )

                    overlaps = (
                        j > 0
                        and runs[entries[j-1][0]+n-1].end_tick > a
                    ) or (
                        j+1 < len(entries)
                        and runs[entries[j+1][0]].start_tick < b
                    )

                    occurrences.append(ProgressionOccurrence(
                        i, a, b, bar+1, position,
                        (b-a)/ppqn, runs[i].root_pc,
                        bool(overlaps),
                    ))

                result.append(ProgressionGroup(
                    signature, tuple(occurrences),
                    entries[0][1],
                ))

            result.sort(key=lambda g: (
                -g.duration_quarters,
                -len(g.occurrences),
                g.signature,
            ))

            output[(mode, n)] = ProgressionScan(
                mode, n, eligible, tuple(result)
            )

    return output


# Conditional tonal qualification consumes existing tonal
# windows. It does not calculate or revise tonal candidates.

from midi_studio.score.tonality import TonalWindow


@dataclass(frozen=True, slots=True)
class TonalQualificationPolicy:
    minimum_correlation: float = 0.50
    candidate_margin: float = 0.10

    def __post_init__(self):
        if not -1 <= self.minimum_correlation <= 1:
            raise ValueError("Invalid correlation threshold")
        if not 0 <= self.candidate_margin <= 2:
            raise ValueError("Invalid candidate margin")


@dataclass(frozen=True, slots=True)
class ConditionalTonalDescription:
    tonic: str
    tonic_pc: int
    mode: str
    correlation: float
    degrees: tuple[int, ...]
    structures: tuple[tuple[int, ...], ...]


@dataclass(frozen=True, slots=True)
class QualifiedOccurrence:
    occurrence: ProgressionOccurrence
    window_index: int | None
    status: str
    descriptions: tuple[ConditionalTonalDescription, ...]


@dataclass(frozen=True, slots=True)
class QualifiedProgression:
    group_index: int
    signature: tuple
    occurrences: tuple[QualifiedOccurrence, ...]
    first_last_comparison: str


@dataclass(frozen=True, slots=True)
class ProgressionQualification:
    mode: str
    length: int
    policy: TonalQualificationPolicy
    groups: tuple[QualifiedProgression, ...]


def select_tonal_window(
    windows: tuple[TonalWindow, ...],
    start_tick: F,
    end_tick: F,
):
    """Select a complete covering window with candidates.

    Midpoint distance is evaluated exactly. Earlier start
    and original window index resolve ties.
    """
    best = None

    for i, window in enumerate(windows):
        interpretation = window.interpretation
        evidence = interpretation.evidence
        a = evidence.start_tick
        b = evidence.end_tick

        if not (
            a <= start_tick < end_tick <= b
            and interpretation.candidates
        ):
            continue

        key = (
            abs(a+b-start_tick-end_tick),
            a, i,
        )

        if best is None or key < best[0]:
            best = (key, i, window)

    return None if best is None else (best[1], best[2])


def describe_tonally(
    runs: tuple[HarmonicRun, ...],
    candidates,
    policy=TonalQualificationPolicy(),
):
    """Chromatic degrees, not established harmonic functions."""

    if any(
        r.state != "classified" or r.root_pc is None
        for r in runs
    ):
        raise ValueError("Interpreted classified runs required")

    if not candidates:
        return ()

    leading = candidates[0].correlation

    if leading < policy.minimum_correlation:
        return ()

    structures = tuple(r.structure for r in runs)

    return tuple(
        ConditionalTonalDescription(
            c.tonic,
            c.tonic_pc,
            c.mode,
            c.correlation,
            tuple((r.root_pc-c.tonic_pc)%12 for r in runs),
            structures,
        )
        for c in candidates
        if c.correlation >= policy.minimum_correlation
        and leading-c.correlation <= policy.candidate_margin
    )


def _first_last_comparison(occurrences):
    a, b = occurrences[0], occurrences[-1]

    if a.occurrence.end_tick > b.occurrence.start_tick:
        return "overlapping"

    def identities(o):
        return {
            (d.degrees, d.structures, d.mode)
            for d in o.descriptions
        }

    x, y = identities(a), identities(b)

    if not x or not y:
        return "unavailable"

    if len(x) == len(y) == 1 and x == y:
        return "identical_single"

    return "shared_candidate" if x & y else "different_candidates"


def qualify_progressions(
    timelines: HarmonicTimelines,
    scan: ProgressionScan,
    windows,
    *,
    minimum_quarters=4,
    require_root_diversity=False,
    policy=TonalQualificationPolicy(),
) -> ProgressionQualification:
    """Qualify existing recurrence evidence independently.

    Collection scans do not have an interpreted root sequence
    and must not receive invented chromatic root degrees.
    """

    if scan.mode not in ("absolute", "relative"):
        raise ValueError("Interpreted progression scan required")

    minimum = F(minimum_quarters)

    if minimum < 0:
        raise ValueError("Negative minimum duration")

    windows = tuple(windows)
    result = []

    # Reuse identical occurrence qualifications across groups.
    cache = {}

    for gi, group in enumerate(scan.groups):

        if group.duration_quarters < minimum:
            continue

        if require_root_diversity and not group.root_diverse:
            continue

        occurrences = []

        for o in group.occurrences:
            key = (o.run_index, o.start_tick, o.end_tick)

            if key in cache:
                occurrences.append(cache[key])
                continue

            runs = timelines.interpreted[
                o.run_index:o.run_index+scan.length
            ]

            if (
                len(runs) != scan.length
                or runs[0].start_tick != o.start_tick
                or runs[-1].end_tick != o.end_tick
            ):
                raise ValueError("Occurrence timeline mismatch")

            selected = select_tonal_window(
                windows, o.start_tick, o.end_tick
            )

            if selected is None:
                q = QualifiedOccurrence(
                    o, None, "no_covering_window", ()
                )
            else:
                wi, window = selected

                descriptions = describe_tonally(
                    runs,
                    window.interpretation.candidates,
                    policy,
                )

                status = (
                    "below_threshold" if not descriptions
                    else "single" if len(descriptions) == 1
                    else "multiple"
                )

                q = QualifiedOccurrence(
                    o, wi, status, descriptions
                )

            cache[key] = q
            occurrences.append(q)

        result.append(QualifiedProgression(
            gi,
            group.signature,
            tuple(occurrences),
            _first_last_comparison(occurrences),
        ))

    return ProgressionQualification(
        scan.mode, scan.length, policy, tuple(result)
    )


@dataclass(frozen=True, slots=True)
class TonalCandidateRelationship:
    earlier_candidate_index: int
    later_candidate_index: int
    tonic_displacement: int
    mode_changed: bool
    corresponding_degrees: bool
    state: str


@dataclass(frozen=True, slots=True)
class TranspositionRelationship:
    group_index: int
    earlier_occurrence_index: int
    later_occurrence_index: int
    shift: int
    duration_quarters: F
    states: tuple[str, ...]
    candidate_relationships: tuple[TonalCandidateRelationship, ...]


@dataclass(frozen=True, slots=True)
class TranspositionComparison:
    eligible_groups: int
    examined_groups: int
    transposed_groups: int
    pair_budget: int
    pairs_examined: int
    pairs_skipped: int
    skipped_group_indices: tuple[int, ...]
    relationships: tuple[TranspositionRelationship, ...]


def compare_tonal_candidates(earlier, later, shift):
    """Preserve candidate-level evidence and experimental states."""

    if not 1 <= shift <= 11:
        raise ValueError("Nonzero mod-12 displacement required")

    if not earlier or not later:
        return ("unavailable",), ()

    relations = []

    for i, a in enumerate(earlier):
        for j, b in enumerate(later):

            delta = (b.tonic_pc-a.tonic_pc)%12
            mode_changed = a.mode != b.mode

            # Preserve the experimental 3j category.
            # Also retain displacement independently of mode.
            if mode_changed:
                state = "mode_change"
            elif delta == shift:
                state = "corresponding_tonic"
            elif delta == 0:
                state = "unchanged_tonic"
            else:
                state = "other_tonic_change"

            relations.append(TonalCandidateRelationship(
                i, j, delta, mode_changed,
                a.degrees == b.degrees,
                state,
            ))

    states = tuple(sorted({r.state for r in relations}))

    return states, tuple(relations)


def compare_transpositions(
    qualification: ProgressionQualification,
    *,
    pair_budget=1_000_000,
) -> TranspositionComparison:
    """Bound pair expansion, retaining all qualifying pairs.

    A group exceeding the remaining budget is skipped whole,
    avoiding a misleading partially examined group.
    """

    if qualification.mode != "relative":
        raise ValueError("Relative progression qualification required")

    if type(pair_budget) is not int or pair_budget < 0:
        raise ValueError("Invalid pair budget")

    examined = 0
    skipped = 0
    examined_groups = 0
    transposed_groups = 0
    skipped_groups = []
    relationships = []

    for group in qualification.groups:

        occ = group.occurrences
        n = len(occ)
        cost = n*(n-1)//2

        if cost > pair_budget-examined:
            skipped += cost
            skipped_groups.append(group.group_index)
            continue

        examined += cost
        examined_groups += 1
        found = False

        for i, a in enumerate(occ):
            x = a.occurrence

            for j in range(i+1,n):
                b = occ[j]
                y = b.occurrence

                if x.end_tick > y.start_tick:
                    continue

                shift = (y.root_pc-x.root_pc)%12

                if not shift:
                    continue

                states, relations = compare_tonal_candidates(
                    a.descriptions, b.descriptions, shift
                )

                found = True

                relationships.append(TranspositionRelationship(
                    group.group_index, i, j, shift,
                    x.duration_quarters,
                    states, relations,
                ))

        transposed_groups += int(found)

    return TranspositionComparison(
        len(qualification.groups),
        examined_groups,
        transposed_groups,
        pair_budget,
        examined,
        skipped,
        tuple(skipped_groups),
        tuple(relationships),
    )
