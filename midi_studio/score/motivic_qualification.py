"""Conservative musical qualification of four-note attack windows.

Counts refer to candidate appearances, not established themes or voices.
"""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from heapq import merge
from .motivic_recurrence import iter_motive_windows, MotiveAppearance
from .musical_terminology import note_value


@dataclass(frozen=True)
class QualifiedAppearance:
    anchor: MotiveAppearance
    intervals: tuple[int, ...]
    channels: tuple[int, ...]
    witnesses: tuple[MotiveAppearance, ...]
    rhythmic_value: str | None
    staccato: bool


@dataclass(frozen=True)
class Qualification:
    counts: tuple[tuple[str, int], ...]
    appearances: tuple[QualifiedAppearance, ...]
    variations: tuple[tuple[QualifiedAppearance, QualifiedAppearance], ...]


def _stream(channel, view, ppqn):
    for intervals, gaps, appearance in iter_motive_windows(channel, view, ppqn):
        yield appearance.ticks[0], intervals, gaps, appearance


def qualify_motives(attacks):
    """Fixed-anchor octave-equivalent grouping, then local variation matching.

    Variation requires exactly one changed nonzero interval of the same
    direction, differing by one semitone. All three gaps must match within
    12% (minimum two ticks). Compare disjoint onset spans only. Retain eight
    examples per observation class, count before truncation. Staccato is
    inferred from measured duration, not a score marking.
    """
    streams = [_stream(c, v, attacks.ppqn) for c in attacks.channels
               for v in ('single_attack', 'upper_outline', 'lower_outline')]
    counts = Counter()
    examples = defaultdict(list)
    variations = []
    pending = deque()
    recent = deque()
    tolerance = attacks.tolerance_ticks

    def finish(group):
        _, intervals, gaps, anchor = group[0]
        witnesses = tuple(item[3] for item in group)
        channels = tuple(sorted({a.channel for a in witnesses}))
        labels = {note_value(g, attacks.ppqn, relative_tolerance=.1) for g in gaps}
        value = next(iter(labels)) if len(labels) == 1 else None
        staccato = all(all(a.detached) for a in witnesses)
        observation = QualifiedAppearance(anchor, intervals, channels, witnesses, value, staccato)
        counts['candidate_appearances'] += 1
        for kind, condition in [('doubled_appearances', len(channels)>1), ('staccato_appearances', staccato)]:
            if condition:
                counts[kind] += 1
                if len(examples[kind]) < 8:
                    examples[kind].append(observation)
        while recent and anchor.ticks[0]-recent[0][0].anchor.ticks[0]>4*attacks.ppqn:
            recent.popleft()
        for earlier, old_gaps in recent:
            if anchor.ticks[0] <= max(a.ticks[-1] for a in earlier.witnesses):
                continue
            differences = [(a,b) for a,b in zip(earlier.intervals,intervals) if a!=b]
            if len(differences)!=1:
                continue
            a,b = differences[0]
            if a*b<=0 or abs(a-b)!=1:
                continue
            if any(25*abs(a-b)>max(50,3*b) for a,b in zip(gaps,old_gaps)):
                continue
            counts['intervallic_variation_pairs'] += 1
            if len(variations)<8:
                variations.append((earlier,observation))
        recent.append((observation,gaps))

    for item in merge(*streams,key=lambda x:x[0]):
        start, intervals, gaps, appearance = item
        while pending and start-pending[0][0][0]>tolerance:
            finish(pending.popleft())
        for group in pending:
            _, old_intervals, _, anchor = group[0]
            if intervals != old_intervals or (appearance.pitches[0]-anchor.pitches[0])%12:
                continue
            if not all(abs(a-b)<=tolerance for a,b in zip(appearance.ticks,anchor.ticks)):
                continue
            if not any(appearance.source_indices==x[3].source_indices for x in group):
                group.append(item)
            break
        else:
            pending.append([item])
    while pending:
        finish(pending.popleft())
    return Qualification(tuple(sorted(counts.items())),tuple(dict.fromkeys(o for k in sorted(examples) for o in examples[k])),tuple(variations))
