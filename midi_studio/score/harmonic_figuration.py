"""Conservative cyclic triad and continuously sounding bass evidence.
Consumes shared attacks; does not infer written rhythm, pedal use or voices.
"""
from collections import defaultdict, Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class BassSpan:
    channel: int
    pitch: int
    start_tick: int
    end_tick: int
    note_ids: tuple[int, ...]
    upper_collections: tuple[tuple[int, ...], ...]


@dataclass(frozen=True)
class Figuration:
    channel: int
    start_tick: int
    end_tick: int
    start_measure: int
    end_attack_measure: int
    pitches: tuple[int, ...]
    root_pc: int
    quality: str
    cycles: int
    note_ids: tuple[int, ...]


def _triad(pitches):
    pcs = {p % 12 for p in pitches}
    for root in sorted(pcs):
        for quality, intervals in [('major',(0,4,7)),('minor',(0,3,7)),('diminished',(0,3,6))]:
            if pcs == {(root+i)%12 for i in intervals}:
                return root, quality
    return None


def analyze_figuration(rep, *, max_examples=24):
    """Disjoint repeated three-pitch upper attack outlines, at least two cycles.
    Upper outline is not an established independent voice. No rhythmic notation
    is inferred. Retain counts separately from bounded examples.
    """
    if max_examples < 0:
        raise ValueError('negative retention limit')
    count = 0
    qualities = Counter()
    examples = []
    for channel in rep.channels:
        groups = channel.approximate
        top = [max(g.notes, key=lambda n:(n.pitch,-n.source_index)) for g in groups]
        i = 0
        while i+5 < len(top):
            pitches = tuple(n.pitch for n in top[i:i+3])
            triad = _triad(pitches)
            spacing = top[i+1].start_tick-top[i].start_tick
            if not triad or not 0 < spacing <= rep.ppqn:
                i += 1; continue
            j = i+1
            while j < len(top):
                delta = top[j].start_tick-top[j-1].start_tick
                if top[j].pitch != pitches[(j-i)%3] or abs(delta-spacing)*4 > spacing:
                    break
                j += 1
            cycles = (j-i)//3
            if cycles < 2:
                i += 1; continue
            end = i+cycles*3
            rows = top[i:end]
            count += 1; qualities[triad[1]] += 1
            if len(examples)<max_examples:
                examples.append(Figuration(channel.channel,rows[0].start_tick,rows[-1].end_tick,
                    rows[0].measure,rows[-1].measure,pitches,*triad,cycles,
                    tuple(n.source_index for n in rows)))
            i=end
    return {'count':count,'qualities':dict(qualities),'examples':tuple(examples)}


def analyze_bass(rep, *, max_examples=24):
    """Continuous lowest sounding pitch per channel, with no gap bridging.
    Reattacks at identical boundaries are continuous, not necessarily tied.
    Count changing upper pitch-class collections; no tonal interpretation.
    """
    if max_examples < 0:
        raise ValueError('negative retention limit')
    count=0; examples=[]
    for channel in rep.channels:
        events=defaultdict(lambda:[[],[]])
        for group in channel.exact:
            for n in group.notes:
                events[n.start_tick][1].append(n)
                events[n.end_tick][0].append(n)
        active={}; pitch=None; start=0; ids=set(); upper=set()
        def close(t):
            nonlocal count
            if pitch is not None and t-start>=2*rep.ppqn:
                count+=1
                span=BassSpan(channel.channel,pitch,start,t,tuple(sorted(ids)),tuple(sorted(upper)))
                examples.append(span)
                examples.sort(key=lambda s:(-(s.end_tick-s.start_tick),s.channel,s.start_tick,s.pitch))
                del examples[max_examples:]
        for tick,(ends,starts) in sorted(events.items()):
            for n in ends: active.pop(n.source_index,None)
            for n in starts: active[n.source_index]=n
            low=min((n.pitch for n in active.values()),default=None)
            if low!=pitch:
                close(tick); pitch=low; start=tick; ids=set(); upper=set()
            if low is not None:
                ids.update(n.source_index for n in active.values() if n.pitch==low)
                pcs=tuple(sorted({n.pitch%12 for n in active.values() if n.pitch>low and n.pitch%12!=low%12}))
                if pcs: upper.add(pcs)
    return {'count':count,'examples':tuple(examples)}
