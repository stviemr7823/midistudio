"""Bounded rhythmic-device evidence, not inferred musical function."""
from fractions import Fraction as F
from collections import Counter, defaultdict
from bisect import bisect_right

def strength(phase, meter):
    if phase == 0: return 3
    if phase.denominator != 1: return 0
    return 2 if meter in ('4/4','12/8') and phase == 2 else 1

def sync_event(s,e,cells,starts):
    j=bisect_right(starts,s)-1
    if j<0 or not cells[j]['a']<=s<cells[j]['b']: return []
    c=cells[j]; phase=F(c['pos']-1)+(s-c['a'])/c['nom']
    rank=strength(phase,c['meter']); out=[]
    previous=c
    for k in range(j+1,len(cells)):
        x=cells[k]
        if x['a']!=previous['b'] or x['a']>=e or x['meter']!=c['meter'] or x['partial'] or c['partial']: break
        previous=x
        if strength(F(x['pos']-1),x['meter'])>rank: out.append(x['a'])
    return out

def grid_pair(rows):
    binary=[]; ternary=[]; mixed=[]
    for r in rows:
        g=r['grid']; b=g.get('binary_grid',0); t=g.get('thirds_grid',0); m=g.get('mixed_binary_ternary_grid',0) or g.get('other_grid',0)
        if m or (b and t): mixed.append(r['channel'])
        elif b: binary.append(r['channel'])
        elif t: ternary.append(r['channel'])
    return binary,ternary,mixed

def hemiola(pos):
    return {0,2,4}<=pos and 3 not in pos

def _analyze(seq,data,measures):
    cells=[dict(a=F(c['start']),b=F(c['end']),nom=F(c['nominal_ticks']),pos=c['position'],meter=c['meter'],partial=c['partial'],bar=c['bar_1']) for c in data['cells']]
    starts=[c['a'] for c in cells]; sync=[]; counts=Counter(); eligible=Counter(); onset=defaultdict(set); excluded=Counter()
    for q in seq:
        ch=q['channel']
        for ev in q['events']:
            s,e=F(ev['start']),F(ev['end']); j=bisect_right(starts,s)-1
            if j<0 or not cells[j]['a']<=s<cells[j]['b']:
                excluded['unsupported']+=1; continue
            c=cells[j]; onset[ch,c['bar']].add(s)
            if c['partial']:
                excluded['partial']+=1; continue
            eligible[c['meter']]+=1
            crosses=sync_event(s,e,cells,starts)
            if crosses:
                counts[c['meter']]+=1; sync.append(dict(channel=ch,source_index=ev['source_index'],bar=c['bar'],meter=c['meter'],start=s,end=e,stronger_boundaries=crosses))
    hemi=[]; examined=0; channels=sorted({q['channel'] for q in seq})
    for m,n in zip(measures,measures[1:]):
        if any(x['numerator']!=3 or x['denominator']!=4 or x['partial'] for x in (m,n)): continue
        a=F(m['start_tick']); b=F(n['start_tick']); end=F(n['end_tick']); unit=(b-a)/3
        if end-b!=b-a or F(m['end_tick'])!=b: continue
        for ch in channels:
            attacks=onset[ch,m['bar_1']]|onset[ch,n['bar_1']]
            if not attacks: continue
            examined+=1; pos={(t-a)/unit for t in attacks}
            if hemiola(pos): hemi.append(dict(channel=ch,bar=m['bar_1'],positions=sorted(pos)))
    rows=defaultdict(list)
    for r in data['rows']:
        if r['channel']!=9: rows[r['cell']].append(r)
    contrast=[]; mixed=0; simple=0
    for j,c in enumerate(cells):
        if c['partial'] or c['meter'] not in ('2/4','3/4','4/4','2/2'): continue
        simple+=1; b,t,m=grid_pair(rows[j]); mixed+=bool(m)
        if b and t: contrast.append(dict(bar=c['bar'],beat=c['pos'],meter=c['meter'],binary_channels=b,thirds_channels=t,mixed_channels=m))
    return dict(eligible=dict(eligible),sync_counts=dict(counts),sync_unique_starts=len({r['start'] for r in sync}),sync_bars=len({r['bar'] for r in sync}),sync=sync,hemiola_examined=examined,hemiola=hemi,simple_cells=simple,mixed_cells=mixed,contrast=contrast,excluded=dict(excluded))


def analyze_devices(monophonic, mp, grouped):
    """Consume MS22 monophonic extraction and MS25 grouped perspective.

    Syncopation and alternative grouping use conservative melodic portions;
    contrasting subdivisions use all pitched channel activity. No mutation.
    Conventional hierarchy and supported meters reproduce II.4d.4.
    """
    seq=[dict(channel=q.channel,events=[dict(start=e.start_tick,end=e.end_tick,source_index=e.source_index) for e in q.events]) for q in monophonic.sequences if q.channel!=9]
    measures=[dict(bar_1=m.index+1,start_tick=m.start_tick,end_tick=m.end_tick,numerator=m.numerator,denominator=m.denominator,partial=m.partial) for m in mp.measures]
    return _analyze(seq,grouped,measures)
