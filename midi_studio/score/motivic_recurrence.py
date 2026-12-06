"""Bounded timing-tolerant four-note recurrence over shared attack evidence.

Pitch outlines are not reconstructed voices or identified themes. Exact
structural recurrence remains the responsibility of score.repetition.
"""
from dataclasses import dataclass
from collections import defaultdict
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class MotiveAppearance:
    channel: int
    ticks: tuple[int, ...]
    measures: tuple[int, ...]
    pitches: tuple[int, ...]
    source_indices: tuple[int, ...]
    detached: tuple[bool, ...]


@dataclass(frozen=True, slots=True)
class MotivePattern:
    channel: int
    view: str
    intervals: tuple[int, ...]
    reference_spacing: tuple[int, ...]
    independent_count: int
    examples: tuple[MotiveAppearance, ...]


@dataclass(frozen=True, slots=True)
class MotiveRecurrence:
    patterns: tuple[MotivePattern, ...]
    qualified_count: int
    dropped_windows: int
    examined_windows: int


def iter_motive_windows(channel, view, ppqn):
    groups = channel.approximate
    for i in range(len(groups)-3):
        window = groups[i:i+4]
        if view == 'single_attack' and any(len(g.notes)!=1 for g in window):
            continue
        # Do not duplicate an entirely single-attack window in outlines.
        if view != 'single_attack' and all(len(g.notes)==1 for g in window):
            continue
        choose = min if view == 'lower_outline' else max
        notes = tuple(choose(g.notes, key=lambda n:(n.pitch,-n.source_index)) for g in window)
        ticks = tuple(n.start_tick for n in notes)
        gaps = tuple(b-a for a,b in zip(ticks,ticks[1:]))
        if min(gaps)<=0 or max(gaps)>2*ppqn:
            continue
        if view == 'single_attack' and any(a.end_tick>b.start_tick for a,b in zip(notes,notes[1:])):
            continue
        pitches = tuple(n.pitch for n in notes)
        intervals = tuple(b-a for a,b in zip(pitches,pitches[1:]))
        if not any(intervals):
            continue
        yield intervals, gaps, MotiveAppearance(channel.channel,ticks,tuple(n.measure for n in notes),pitches,tuple(n.source_index for n in notes),tuple(2*n.duration_ticks<=g for n,g in zip(notes,gaps)))


def analyze_motivic_recurrence(attacks):
    """Three disjoint appearances qualify; retain 12 patterns per channel/view.

    Fixed-reference spacing tolerance 12%, with no tempo scaling. Limit
    each interval signature to 32 timing clusters; report discarded windows.
    Only the first three notes have a following onset within a window.
    Detached flags are measured duration/spacing, not score articulations.
    """
    ppqn = attacks.ppqn
    patterns = []
    qualified = dropped = examined = 0
    for channel in attacks.channels:
        for view in ('single_attack', 'upper_outline', 'lower_outline'):
            buckets = defaultdict(list)
            for intervals, gaps, appearance in iter_motive_windows(channel, view, ppqn):
                ticks = appearance.ticks
                examined += 1
                clusters = buckets[intervals]
                cluster = next((c for c in clusters if all(abs(a-b)<=max(Fraction(2),Fraction(3,25)*b) for a,b in zip(gaps,c[0]))),None)
                if cluster is None:
                    if len(clusters)>=32:
                        dropped += 1
                        continue
                    cluster = [gaps,-1,0,[]]
                    clusters.append(cluster)
                if ticks[0]<=cluster[1]:
                    continue
                cluster[1]=ticks[-1]
                cluster[2]+=1
                if len(cluster[3])<8:
                    cluster[3].append(appearance)
            found = [MotivePattern(channel.channel,view,k,c[0],c[2],tuple(c[3])) for k,cs in buckets.items() for c in cs if c[2]>=3]
            qualified += len(found)
            found.sort(key=lambda p:(-p.independent_count,p.intervals,p.reference_spacing))
            patterns.extend(found[:12])
    return MotiveRecurrence(tuple(patterns),qualified,dropped,examined)
