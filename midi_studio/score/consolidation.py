"""Chronological consolidation of MS23 evidence; no thematic inference."""
from dataclasses import dataclass
from fractions import Fraction
from collections import defaultdict
from itertools import combinations
from midi_studio.score.repetition import pitch_displacements

TIMED = frozenset(('melodic_combined','melodic_rhythm','vertical_collection_timed',
                   'collection_run_timed','bass_pitch_timed'))
ONSETS = frozenset(('melodic_onsets',))

@dataclass(frozen=True, slots=True)
class MatchReference:
    index: int
    group: int
    left: int
    right: int
    start: Fraction
    end: Fraction
    signed_shift: int | None
    representation: str
    # A single source pitch-class shift can have multiple witnesses.
    ambiguous_shift: bool

@dataclass(frozen=True, slots=True)
class Relationship:
    displacement_ticks: Fraction
    pitch_class_shift: int | None
    support_kind: str
    source_coverage: tuple
    target_coverage: tuple
    melodic_coverage: tuple
    vertical_coverage: tuple
    converging_coverage: tuple
    matches: tuple[MatchReference, ...]

@dataclass(frozen=True, slots=True)
class Consolidation:
    indexes: tuple
    relationships: tuple[Relationship, ...]
    pairs_examined: int
    skipped_groups: tuple
    unsupported_indexes: tuple
    low_information_groups: int
    overlapping_pairs: int
    @property
    def complete(self):
        return not self.skipped_groups


def union(intervals):
    merged = []
    for a,b in sorted(intervals):
        if b <= a:
            continue
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b,merged[-1][1]))
        else:
            merged.append((a,b))
    return tuple(merged)


def intersection(a,b):
    a,b = union(a),union(b)
    i=j=0
    result=[]
    while i<len(a) and j<len(b):
        lo=max(a[i][0],b[j][0]); hi=min(a[i][1],b[j][1])
        if lo<hi: result.append((lo,hi))
        if a[i][1]<b[j][1]: i+=1
        else: j+=1
    return tuple(result)


def consolidate(indexes, *, pair_budget=1_000_000, include_low_information=False):
    """Group equal-time translations, separately from onset-span evidence.

    Untimed and proportional indexes remain accessible but are not translated
    into coverage. A melodic span includes rests; it is not sounding duration.
    Rhythm-only matches have unknown pitch shift, never zero by assumption.
    Whole groups exceeding the remaining pair budget are explicitly skipped.
    Convergence means melody plus collection evidence, not independent proof.
    """
    if type(pair_budget) is not int or pair_budget < 0:
        raise ValueError('pair_budget must be a nonnegative integer')
    indexes=tuple(indexes)
    buckets=defaultdict(list)
    skipped=[]; unsupported=[]; examined=low=overlaps=0
    for ii,index in enumerate(indexes):
        name=index.representation.value
        base=name.removeprefix('relative_')
        relative=name!=base
        if base not in TIMED and base not in ONSETS:
            unsupported.append(ii); continue
        kind='onset_span' if base in ONSETS else 'timed_span'
        for gi,group in enumerate(index.groups):
            if group.low_information and not include_low_information:
                low+=1; continue
            if group.independent_count<2:
                continue
            n=len(group.occurrences); cost=n*(n-1)//2
            if cost>pair_budget-examined:
                skipped.append((ii,gi,cost)); continue
            for ai,bi in combinations(range(n),2):
                examined+=1
                a,b=group.occurrences[ai],group.occurrences[bi]
                if b.start_tick<a.start_tick:
                    a,b=b,a; ai,bi=bi,ai
                if a.end_tick>b.start_tick or a.start_tick==b.start_tick:
                    overlaps+=1; continue
                start=Fraction(a.start_tick); delta=Fraction(b.start_tick)-start
                if kind=='onset_span':
                    # MS23 onset signatures consist of (pitch, offset) pairs.
                    end=start+Fraction(group.signature[-1][1])
                else:
                    end=Fraction(a.end_tick)
                    if end-start != Fraction(b.end_tick)-Fraction(b.start_tick):
                        raise ValueError('timed signature has unequal spans')
                if end<=start: continue
                shifts=pitch_displacements(a,b) if relative else (None,) if base=='melodic_rhythm' else (0,)
                for shift in shifts:
                    signed=shift if base.startswith(('melodic','bass')) and base!='melodic_rhythm' else None
                    pc=None if shift is None else shift%12
                    buckets[(delta,pc,kind)].append(MatchReference(ii,gi,ai,bi,start,end,signed,name,len(shifts)>1))
    relationships=[]
    for (delta,pc,kind),matches in sorted(buckets.items(),key=lambda x:(x[0][0],-1 if x[0][1] is None else x[0][1],x[0][2])):
        coverage=union((m.start,m.end) for m in matches)
        melodic=union((m.start,m.end) for m in matches if m.representation.removeprefix('relative_') in ('melodic_combined','melodic_onsets'))
        vertical=union((m.start,m.end) for m in matches if m.representation.removeprefix('relative_').startswith(('vertical_collection','collection_run')))
        relationships.append(Relationship(delta,pc,kind,coverage,tuple((a+delta,b+delta) for a,b in coverage),melodic,vertical,intersection(melodic,vertical),tuple(matches)))
    return Consolidation(indexes,tuple(relationships),examined,tuple(skipped),tuple(unsupported),low,overlaps)

