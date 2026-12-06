"""Qualify retained continuous bass evidence without claiming functional harmony."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class PedalObservation:
    channel: int
    pitch: int
    start_tick: int
    end_tick: int
    bass_note_ids: tuple[int, ...]
    continuous_octave_pitches: tuple[int, ...]
    octave_note_ids: tuple[int, ...]
    upper_collections: tuple[tuple[int, ...], ...]
    classification: str
    tonal_source: str
    tonic_pc: int | None
    mode: str | None


def _coverage(intervals, start, end):
    cursor = start
    for a,b in sorted(intervals):
        if b <= cursor:
            continue
        if a > cursor:
            return False
        cursor = b
        if cursor >= end:
            return True
    return False


def _leading(interpretation):
    if interpretation is None or interpretation.status != 'interpreted':
        return None
    c = interpretation.leading
    margin = interpretation.margin
    if (c is None or c.mode not in ('major','minor') or not 0 <= c.tonic_pc < 12
            or margin is None or not isfinite(margin) or not isfinite(c.correlation)
            or c.correlation < .6 or margin < .05):
        return None
    return c.tonic_pc, c.mode


def _tonal_context(span, windows, overall):
    # All credible overlapping local estimates must agree. Require at least
    # half the bass span to be covered by their union before assigning function.
    local = []
    for window in windows:
        i = window.interpretation
        a = max(span.start_tick, i.evidence.start_tick)
        b = min(span.end_tick, i.evidence.end_tick)
        if a < b and (key := _leading(i)) is not None:
            local.append((a,b,key))
    if local:
        keys = {key for _,_,key in local}
        if len(keys) != 1:
            return None, 'conflicting_local'
        covered = 0
        cursor = span.start_tick
        for a,b,_ in sorted(local):
            covered += max(0,b-max(a,cursor))
            cursor = max(cursor,b)
        if 2*covered >= span.end_tick-span.start_tick:
            return next(iter(keys)), 'local'
        return None, 'insufficient_local_coverage'
    key = _leading(overall)
    if key is not None and (overall.evidence.start_tick <= span.start_tick
                            and overall.evidence.end_tick >= span.end_tick):
        return key, 'overall'
    return None, 'unqualified'


def qualify_pedals(rep, bass, *, windows=(), overall=None, max_examples=12):
    """Project retained bass examples only. Counts are not whole-piece counts.

    Distinct upper collections indicate pitch activity, not proven harmony.
    A pedal candidate requires at least two distinct nonempty collections and
    three distinct upper pitch classes. Octave coverage must be gap-free over
    the entire span, within the same channel. No sustain inference.
    """
    if max_examples < 0:
        raise ValueError('negative retention limit')
    windows = tuple(windows)
    index = defaultdict(list)
    for c in rep.channels:
        for g in c.exact:
            for n in g.notes:
                index[c.channel,n.pitch].append(n)
    counts = Counter()
    examples = []
    for span in bass['examples']:
        octaves = []; ids = []
        for pitch in range(span.pitch+12,128,12):
            notes = [n for n in index[span.channel,pitch]
                     if n.start_tick < span.end_tick and n.end_tick > span.start_tick]
            if _coverage(((n.start_tick,n.end_tick) for n in notes),span.start_tick,span.end_tick):
                octaves.append(pitch)
                ids.extend(n.source_index for n in notes)
        collections = tuple(sorted(set(c for c in span.upper_collections if c)))
        key, source = _tonal_context(span,windows,overall)
        kind = 'sustained_bass'
        if len(collections)>=2 and len({p for c in collections for p in c})>=3:
            kind = 'pedal_candidate'
            if key is not None:
                degree = (span.pitch-key[0])%12
                if degree == 0:
                    kind = 'tonic_pedal_candidate'
                elif degree == 7:
                    kind = 'dominant_pedal_candidate'
        counts[kind] += 1
        examples.append(PedalObservation(span.channel,span.pitch,span.start_tick,span.end_tick,
            span.note_ids,tuple(octaves),tuple(sorted(ids)),collections,kind,source,
            key[0] if key else None,key[1] if key else None))
    examples.sort(key=lambda s:(s.classification=='sustained_bass',-(s.end_tick-s.start_tick),
                                -len(s.upper_collections),s.channel,s.start_tick,s.pitch))
    return {'bass_spans_total':bass['count'], 'examined_retained_spans':len(bass['examples']),
            'counts':dict(counts),'examples':tuple(examples[:max_examples])}
