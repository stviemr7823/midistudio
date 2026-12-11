"""Selectable exact and invariant sequence indexing. No thematic inference."""
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from math import gcd, lcm
from collections import defaultdict
from midi_studio.score.sequences import SequenceAnalysis, SequenceKind, MusicalSequence

class Representation(StrEnum):
    MELODIC_PITCH = 'melodic_pitch'
    MELODIC_RHYTHM = 'melodic_rhythm'
    MELODIC_COMBINED = 'melodic_combined'
    VERTICAL_COLLECTION = 'vertical_collection'
    VERTICAL_COLLECTION_TIMED = 'vertical_collection_timed'
    COLLECTION_RUN = 'collection_run'
    COLLECTION_RUN_TIMED = 'collection_run_timed'
    BASS_PITCH = 'bass_pitch'
    BASS_PITCH_TIMED = 'bass_pitch_timed'
    RELATIVE_MELODIC_PITCH = 'relative_melodic_pitch'
    RELATIVE_MELODIC_COMBINED = 'relative_melodic_combined'
    RELATIVE_VERTICAL_COLLECTION = 'relative_vertical_collection'
    RELATIVE_VERTICAL_COLLECTION_TIMED = 'relative_vertical_collection_timed'
    RELATIVE_COLLECTION_RUN = 'relative_collection_run'
    RELATIVE_COLLECTION_RUN_TIMED = 'relative_collection_run_timed'
    RELATIVE_BASS_PITCH = 'relative_bass_pitch'
    RELATIVE_BASS_PITCH_TIMED = 'relative_bass_pitch_timed'
    MELODIC_ONSETS = 'melodic_onsets'
    RELATIVE_MELODIC_ONSETS = 'relative_melodic_onsets'
    MELODIC_PROPORTIONAL_ONSETS = 'melodic_proportional_onsets'
    RELATIVE_MELODIC_PROPORTIONAL_ONSETS = 'relative_melodic_proportional_onsets'

EXACT_REPRESENTATIONS = tuple(Representation)[:9]

@dataclass(frozen=True, slots=True)
class Occurrence:
    sequence: str
    channel: int | None
    offset: int
    length: int
    start_tick: int | Fraction
    end_tick: int | Fraction
    first_source_index: int
    last_source_index: int
    pitch_anchor: int | None = None
    canonical_shifts: tuple[int, ...] = ()
    rhythm_scale: Fraction | None = None

@dataclass(frozen=True, slots=True)
class RepetitionGroup:
    signature: tuple
    occurrences: tuple[Occurrence, ...]
    independent_count: int
    low_information: bool

@dataclass(frozen=True, slots=True)
class RepetitionIndex:
    representation: Representation
    length: int
    sequences: tuple[MusicalSequence, ...]
    positions: int
    distinct_signatures: int
    singleton_signatures: int
    groups: tuple[RepetitionGroup, ...]


def _scale(offsets):
    values = tuple(map(Fraction, offsets))
    denominator = lcm(*(v.denominator for v in values))
    divisor = gcd(*(int(v * denominator) for v in values))
    return Fraction(divisor, denominator) if divisor else Fraction(1)


def _collection_encodings(pitch_classes, bass_class, runs, relative):
    variants = []
    for shift in range(12 if relative else 1):
        pc = tuple(sorted((p + shift) % 12 for p in pitch_classes))
        bass = -1 if bass_class is None else (bass_class + shift) % 12
        variants.append((pc, bass) if runs else pc)
    return tuple(variants)


def signature(representation, events, *, _encoding_cache=None):
    """Return signature, anchor, all canonical shifts, scale, constant flag."""
    r = Representation(representation).value
    relative = r.startswith('relative_')
    if relative:
        r = r.removeprefix('relative_')
    anchor = None
    shifts = ()
    scale = None
    durations = tuple(e.duration_ticks for e in events)
    if r.startswith('melodic'):
        pitches = tuple(e.pitch for e in events)
        offsets = tuple(e.start_tick - events[0].start_tick for e in events)
        if relative:
            anchor = pitches[0]
            pitches = tuple(p - anchor for p in pitches)
        low = len(set(pitches)) == 1
        if r == 'melodic_pitch':
            sig = pitches
        elif r == 'melodic_rhythm':
            sig = tuple(zip(offsets, durations))
            low = len(set(durations)) == 1 and len({b-a for a,b in zip(offsets,offsets[1:])}) <= 1
        elif r == 'melodic_combined':
            sig = tuple(zip(pitches, offsets, durations))
        else:
            if r == 'melodic_proportional_onsets':
                scale = _scale(offsets)
                offsets = tuple(Fraction(o) / scale for o in offsets)
            sig = tuple(zip(pitches, offsets))
    elif r.startswith('bass_pitch'):
        pitches = tuple(e.pitch for e in events)
        if relative:
            anchor = next((p for p in pitches if p is not None), None)
            pitches = tuple(None if p is None else p-anchor for p in pitches)
        low = len(set(pitches)) == 1
        sig = tuple(zip(pitches,durations)) if r.endswith('_timed') else pitches
    else:
        runs = r.startswith('collection_run')
        # Encode each distinct event configuration once per repetition index.
        cache = {} if _encoding_cache is None else _encoding_cache
        rows = []
        for e in events:
            key = (e.pitch_classes, e.bass_class, runs, relative)
            if key not in cache:
                cache[key] = _collection_encodings(*key)
            rows.append(cache[key])
        variants = tuple(zip(*rows))
        # Preserve the standalone empty-window behavior as well.
        if not variants:
            variants = ((),) * (12 if relative else 1)
        raw = variants[0]
        low = len(set(raw)) == 1
        if relative:
            canonical = min(variants)
            shifts = tuple(s for s,v in enumerate(variants) if v == canonical)
        else:
            canonical = raw
        # Exact run signatures retain None for silence, as in the trial.
        if runs:
            canonical = tuple((pc,None if b == -1 else b) for pc,b in canonical)
        if r.endswith('_timed'):
            sig = tuple((*v,d) if runs else (v,d) for v,d in zip(canonical,durations))
        else:
            sig = canonical
    return sig, anchor, shifts, scale, low


def independent_occurrences(occurrences):
    chosen = []
    for o in sorted(occurrences,key=lambda o:(o.end_tick,o.start_tick,o.sequence,o.offset)):
        if not chosen or o.start_tick >= chosen[-1].end_tick:
            chosen.append(o)
    return tuple(chosen)


def index_repetition(analysis: SequenceAnalysis, representation: Representation, length: int):
    representation = Representation(representation)
    if type(length) is not int or length < 2:
        raise ValueError('length must be an integer >= 2')
    name = representation.value.removeprefix('relative_')
    sequences = (analysis.monophonic.sequences if name.startswith('melodic') else
                 (analysis.collection_runs,) if name.startswith('collection_run') else (analysis.vertical,))
    buckets = defaultdict(list)
    positions = 0
    encoding_cache = {}
    for sequence in sequences:
        for offset in range(max(0,len(sequence.events)-length+1)):
            part = sequence.events[offset:offset+length]
            sig,anchor,shifts,scale,low = signature(representation,part,_encoding_cache=encoding_cache)
            o = Occurrence(sequence.identity,sequence.channel,offset,length,part[0].start_tick,part[-1].end_tick,
                           part[0].source_index,part[-1].source_index,anchor,shifts,scale)
            buckets[sig].append((o,low))
            positions += 1
    groups = []
    singletons = 0
    for sig, entries in buckets.items():
        if len(entries)==1:
            singletons += 1
            continue
        occurrences = tuple(o for o,_ in entries)
        groups.append(RepetitionGroup(sig,occurrences,len(independent_occurrences(occurrences)),all(low for _,low in entries)))
    return RepetitionIndex(representation,length,tuple(sequences),positions,len(buckets),singletons,tuple(groups))


def pitch_displacements(left: Occurrence, right: Occurrence):
    """Signed semitones for pitch anchors; possible modulo-12 shifts for sets."""
    if left.pitch_anchor is not None and right.pitch_anchor is not None:
        return (right.pitch_anchor-left.pitch_anchor,)
    if left.canonical_shifts and right.canonical_shifts:
        return tuple(sorted({(a-b)%12 for a in left.canonical_shifts for b in right.canonical_shifts}))
    return ()
