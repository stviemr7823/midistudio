"""Compact note-duration tonal regions, with no chord classification."""
from bisect import bisect_right
from fractions import Fraction as F
from dataclasses import dataclass
from midi_studio.score.tonality import TonalEvidence, TonalWeighting, interpret_evidence

NAMES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")

def build_profiles(notes, mapping):

    measures = mapping.measures
    starts = mapping.bar_starts

    profiles = [
        [F(0) for _ in range(12)]
        for _ in measures
    ]

    if not measures:
        return ()

    for row in notes:

        if int(row["channel"]) == 9:
            continue

        a = int(row["start_tick"])
        duration = int(row["duration_ticks"])

        if duration <= 0:
            continue

        b = a + duration
        pc = int(row["pitch"]) % 12

        index = max(
            0, bisect_right(starts, a) - 1
        )

        while index < len(measures):

            measure = measures[index]

            if measure.start_tick >= b:
                break

            overlap = (
                min(b, measure.end_tick)
                - max(a, measure.start_tick)
            )

            if overlap > 0:
                profiles[index][pc] += overlap

            index += 1

    return tuple(
        tuple(profile) for profile in profiles
    )


def build_prefix(profiles):

    prefix = [(F(0),) * 12]

    for profile in profiles:

        prefix.append(tuple(
            a + b
            for a, b in zip(prefix[-1], profile)
        ))

    return tuple(prefix)


def analyze_profiles(
    mapping, prefix, width, advance
):

    measures = mapping.measures

    if not measures:
        return ()

    width = min(width, len(measures))

    output = []

    starts = list(range(0, len(measures) - width + 1, advance))
    last = len(measures) - width
    if starts[-1] != last:
        starts.append(last)
    for left in starts:

        right = left + width

        weights = tuple(
            b - a
            for a, b in zip(
                prefix[left], prefix[right]
            )
        )

        evidence = TonalEvidence(
            start_tick=measures[left].start_tick,
            end_tick=measures[right - 1].end_tick,
            weighting=TonalWeighting.NOTE_DURATION,
            weights=weights,
        )

        result = interpret_evidence(evidence)

        output.append((left, right, result))

    return tuple(output)


def identity(result):

    candidate = result.leading

    if candidate is None:
        return None

    return candidate.tonic_pc, candidate.mode


def name(key):

    if key is None:
        return "Uncertain"

    return f"{NAMES[key[0]]} {key[1]}"


def strength(result):

    leading = result.leading
    margin = result.margin

    if leading is None or margin is None:
        return "unavailable"

    if leading.correlation >= .50 and margin >= .10:
        return "strong"

    if leading.correlation >= .40 and margin >= .03:
        return "tentative"

    return "weak"



@dataclass(frozen=True, slots=True)
class Region:
    start: int
    end: int
    key: tuple | None
    support: str

    @property
    def label(self):
        return name(self.key)


def consolidate(windows, count):
    """Partition by nearest window center; merge identical display states."""
    if not windows:
        return (Region(0, count, None, 'unavailable'),) if count else ()
    centers = [(a+b)/2 for a,b,_ in windows]
    boundaries = [0] + [int((a+b)/2) for a,b in zip(centers, centers[1:])] + [count]
    keys = [identity(r) if strength(r) in ('strong', 'tentative') else None for _,_,r in windows]
    regions = []
    for i, (_,_,r) in enumerate(windows):
        a,b = boundaries[i:i+2]
        if a >= b:
            continue
        key = keys[i]
        persists = key is not None and (
            (i > 0 and keys[i-1] == key) or
            (i+1 < len(keys) and keys[i+1] == key))
        support = 'strong' if persists and strength(r) == 'strong' else 'tentative' if key is not None else 'unavailable'
        if regions and (regions[-1].key, regions[-1].support) == (key,support):
            regions[-1] = Region(regions[-1].start,b,key,support)
        else:
            regions.append(Region(a,b,key,support))
    return tuple(regions)


class TonalLandscapeEvaluator:
    """One whole-score request; compatible with the existing polling worker."""
    def __init__(self, notes, mapping):
        self.notes, self.mapping = notes, mapping

    def evaluate(self, index):
        if index != 0:
            raise IndexError(index)
        profiles = build_profiles(self.notes, self.mapping)
        windows = analyze_profiles(self.mapping, build_prefix(profiles), 16, 8)
        return consolidate(windows, len(profiles))
