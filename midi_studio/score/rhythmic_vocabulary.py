"""Rhythmic vocabulary of conservative monophonic portions, without motif inference."""
from dataclasses import dataclass
from collections import Counter, defaultdict
from fractions import Fraction as F
from math import gcd, lcm, log2
from midi_studio.score.repetition import signature, Representation, Occurrence, independent_occurrences
from midi_studio.score.sequences import SequenceKind
from midi_studio.score.metrical import grouping

@dataclass(frozen=True, slots=True)
class CellOccurrence:
    occurrence: Occurrence
    source_indices: tuple
    durations: tuple
    bar_1: int
    denominator_position: F
    grouped_beat_1: int | None
    grouped_phase: F | None
    meter: tuple
    rhythm_scale: F

@dataclass(frozen=True, slots=True)
class CellGroup:
    signature: tuple
    occurrences: tuple[CellOccurrence, ...]
    independent_count: int
    distinct_starts: int
    channels: tuple
    bars: tuple
    phases: tuple

@dataclass(frozen=True, slots=True)
class Vocabulary:
    mode: str
    length: int
    windows: int
    groups: tuple[CellGroup, ...]
    entropy_bits: float
    top_n: int
    concentration: float


def analyze_vocabulary(monophonic, measure_map, *, length=4, modes=('onset','articulated'), top_n=10):
    """All cells, including singletons. No quantization or rest-based splitting.

    Source portions and measure map must belong to the same extraction.
    Proportional mode normalizes inter-onset intervals, not durations.
    Denominator position is zero-based within the measure; grouped phase
    is fractional within the conventional beat, or None if unsupported.
    """
    if type(length) is not int or length < 2 or type(top_n) is not int or top_n < 1:
        raise ValueError('Invalid length or top_n')
    modes=tuple(modes)
    if len(set(modes))!=len(modes) or any(m not in ('onset','articulated','proportional') for m in modes):
        raise ValueError('Invalid vocabulary modes')
    buckets={m:defaultdict(list) for m in modes}
    total=0
    for seq in monophonic.sequences:
        if seq.kind != SequenceKind.MONOPHONIC: raise ValueError('Expected monophonic sequence')
        for i in range(max(0,len(seq.events)-length+1)):
            part=seq.events[i:i+length]
            timed,*_=signature(Representation.MELODIC_RHYTHM,part)
            offsets,durations=zip(*timed)
            gaps=tuple(b-a for a,b in zip(offsets,offsets[1:]))
            if any(g<=0 for g in gaps): raise ValueError('Nonincreasing onsets')
            start,end=part[0].start_tick,part[-1].end_tick
            if not measure_map.measures or start<0 or end>measure_map.total_ticks:
                raise ValueError('Cell outside measure map')
            j=measure_map.tick_to_bar(start); m=measure_map.measures[j]
            if not m.start_tick<=start<m.end_tick: raise ValueError('Onset outside measure')
            phase=F(start-m.start_tick)/F(4*measure_map.ticks_per_beat,m.denominator)
            gs=grouping(m.numerator,m.denominator)
            beat=None; gp=None
            if gs is not None:
                a=0
                for k,g in enumerate(gs,1):
                    if a<=phase<a+g:
                        beat=k; gp=(phase-a)/g; break
                    a+=g
            fractions=tuple(map(F,gaps)); den=lcm(*(x.denominator for x in fractions))
            scale=F(gcd(*(int(x*den) for x in fractions)),den)
            o=Occurrence(seq.identity,seq.channel,i,length,start,end,part[0].source_index,part[-1].source_index)
            r=CellOccurrence(o,tuple(e.source_index for e in part),durations,j+1,phase,beat,gp,(m.numerator,m.denominator),scale)
            keys={'onset':gaps,'articulated':(gaps,durations),'proportional':tuple(F(g)/scale for g in gaps)}
            for mode in modes: buckets[mode][keys[mode]].append(r)
            total+=1
    result={}
    for mode,bucket in buckets.items():
        groups=[]
        for sig,rows in sorted(bucket.items(),key=lambda kv:(-len(kv[1]),kv[0])):
            groups.append(CellGroup(sig,tuple(rows),len(independent_occurrences(tuple(r.occurrence for r in rows))),len({r.occurrence.start_tick for r in rows}),tuple(sorted({r.occurrence.channel for r in rows})),tuple(sorted({r.bar_1 for r in rows})),tuple(sorted(Counter((r.meter,r.denominator_position) for r in rows).items()))))
        counts=[len(g.occurrences) for g in groups]
        assert sum(counts)==total
        result[mode]=Vocabulary(mode,length,total,tuple(groups),-sum(c/total*log2(c/total) for c in counts) if total else 0.,top_n,sum(counts[:top_n])/total if total else 0.)
    return result
