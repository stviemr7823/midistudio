"""Cross-channel four-note relationships, not inferred independent voices."""
from collections import defaultdict, deque, Counter
from dataclasses import dataclass
from heapq import merge
from .motivic_recurrence import iter_motive_windows, MotiveAppearance


@dataclass(frozen=True, slots=True)
class Relationship:
    kind: str
    first: MotiveAppearance
    second: MotiveAppearance
    first_view: str
    second_view: str


@dataclass(frozen=True, slots=True)
class RelationshipEvidence:
    counts: tuple[tuple[str, int], ...]
    examples: tuple[Relationship, ...]
    examined_windows: int


def _stream(channel, view, ppqn):
    # Windows are ordered by onset because successive approximate groups
    # are disjoint in time. Original source indices remain available.
    for intervals, gaps, appearance in iter_motive_windows(channel, view, ppqn):
        yield appearance.ticks[0], intervals, gaps, appearance, view


def analyze_motivic_relationships(attacks):
    """Compare all eligible windows, before recurrence example truncation.

    Exact interval signatures; fixed 12% rhythm tolerance (minimum 2 ticks).
    Count cross-channel pairs, not independent thematic statements. Only
    compare starts within four quarter notes; retain eight examples per kind.
    Overlap refers to onset span, not sustained sounding duration.
    """
    streams = [_stream(c, v, attacks.ppqn) for c in attacks.channels
               for v in ('single_attack', 'upper_outline', 'lower_outline')]
    active = defaultdict(deque)
    expiry = deque()
    counts = Counter()
    examples = defaultdict(list)
    examined = 0
    # Same source window cannot appear twice across views except duplicate
    # pitch extremes with distinct note IDs, which remain separate witnesses.
    for item in merge(*streams, key=lambda x:x[0]):
        start, intervals, gaps, current, view = item
        examined += 1
        while expiry and start-expiry[0][0]>4*attacks.ppqn:
            old = expiry.popleft()
            bucket = active[old[1]]
            bucket.popleft()
            if not bucket:
                del active[old[1]]
        for _, _, prev_gaps, prev, prev_view in active[intervals]:
            if prev.channel == current.channel:
                continue
            if any(25*abs(a-b)>max(50,3*b) for a,b in zip(gaps,prev_gaps)):
                continue
            shift = current.pitches[0]-prev.pitches[0]
            simultaneous = all(abs(a-b)<=attacks.tolerance_ticks for a,b in zip(current.ticks,prev.ticks))
            if simultaneous:
                if shift%12:
                    continue
                kind = 'unison_doubling' if shift==0 else 'octave_doubling'
            elif start-prev.ticks[0]<=attacks.tolerance_ticks:
                continue
            elif start<=prev.ticks[-1]:
                kind = 'overlapping_related_entry'
            else:
                kind = 'successive_related_entry'
            counts[kind]+=1
            if len(examples[kind])<8:
                examples[kind].append(Relationship(kind,prev,current,prev_view,view))
        active[intervals].append(item)
        expiry.append(item)
    return RelationshipEvidence(tuple(sorted(counts.items())),
        tuple(e for k in sorted(examples) for e in examples[k]), examined)
