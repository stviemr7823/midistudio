"""Provisional structural organization; preserves recurrence regions and unselected evidence."""
from collections import defaultdict
from bisect import bisect_right
import json, hashlib
from fractions import Fraction as F
from pathlib import Path
from collections import Counter
import sys

def align_regions(inv, scales):
    out={}
    for scale, data in scales.items():
        w=int(scale); records={F(r['tick']):r for r in data['records']}
        pairs={}
        endpoints=[]
        for rel in inv['converging_intervals']:
            a,b,c,d=map(F,(rel['source_start'],rel['source_end'],rel['target_start'],rel['target_end']))
            assert b-a==d-c and c>a
            for t,r in records.items():
                u=t+c-a
                if not (a<t<b and u in records): continue
                # Both comparison windows must be contained in the repeated interval.
                key=(t,u); s=records[u]
                p=pairs.setdefault(key,dict(source_bar=r['bar_1'],target_bar=s['bar_1'],source_tick=str(t),target_tick=str(u),source_families=r['qualifying_families'],target_families=s['qualifying_families'],shared_families=sorted(set(r['qualifying_families'])&set(s['qualifying_families'])),references=[]))
                # Window containment evaluated using exact measure boundaries via bar lookup below.
                p['references'].append(dict(mode=rel['mode'],index=rel['index'],source_start=str(a),source_end=str(b),target_start=str(c),target_end=str(d)))
        out[scale]=list(pairs.values())
    return out


def build_hierarchy(rows, scales, pairs, inv):
    n=len(rows); ticks={r['measure']['bar_1']:F(r['measure']['start_tick']) for r in rows}; ticks[n+1]=F(rows[-1]['measure']['end_tick'])
    assert list(ticks)==list(range(1,n+2))
    evidence=defaultdict(lambda:dict(scales={},recurrence=[],meter_change=False))
    for w,data in scales.items():
        for r in data['records']:
            b=r['bar_1']; assert ticks[b]==F(r['tick'])
            if r['qualifying_families']: evidence[b]['scales'][w]=r['qualifying_families']
    for w,ps in pairs.items():
        for p in ps:
            if not(p['contained_references'] and p['both_convergent'] and p['shared_families']): continue
            a,b=p['source_bar'],p['target_bar']; assert ticks[a]==F(p['source_tick']) and ticks[b]==F(p['target_tick'])
            for x,y in [(a,b),(b,a)]: evidence[x]['recurrence'].append(dict(scale=int(w),partner=y,shared=p['shared_families']))
    for m in inv['meter_boundaries']: evidence[m['bar']]['meter_change']=True
    # Rank within each level by breadth and persistence, not a probability.
    def stats(b):
        e=evidence[b]; conv=[int(w) for w,f in e['scales'].items() if len(f)>=3]; return conv
    levels=[]; cuts={1,n+1}
    for label,spacing,allowed in [('coarse',16,{16}),('middle',8,{8,16}),('fine',4,{2,4,8,16})]:
        candidates=[b for b,e in evidence.items() if b not in cuts and (set(stats(b))&allowed or any(r['scale'] in allowed for r in e['recurrence']) or e['meter_change'])]
        def rank(b):
            e=evidence[b]; return (e['meter_change'],len({r['scale'] for r in e['recurrence'] if r['scale'] in allowed}),len(set(stats(b))&allowed),max((len(f) for w,f in e['scales'].items() if int(w) in allowed),default=0),-b)
        selected=[]; suppressed=[]
        for b in sorted(candidates,key=rank,reverse=True):
            if min(abs(b-x) for x in cuts)>=spacing: cuts.add(b);selected.append(b)
            else: suppressed.append(b)
        ordered=sorted(cuts); sections=[dict(start_bar=a,end_bar_exclusive=b,start_tick=str(ticks[a]),end_tick=str(ticks[b])) for a,b in zip(ordered,ordered[1:])]
        assert sum(F(s['end_tick'])-F(s['start_tick']) for s in sections)==ticks[n+1]-ticks[1]
        if levels: assert set(levels[-1]['cuts'])<=cuts
        levels.append(dict(level=label,spacing=spacing,cuts=ordered,added=sorted(selected),suppressed=sorted(suppressed),sections=sections))
    # Link exact selected boundary pairs, without forcing symmetry.
    for level in levels:
        c=set(level['cuts']); level['paired_boundaries']=sorted({(b,r['partner']) for b in c if b in evidence for r in evidence[b]['recurrence'] if r['partner'] in c and b<r['partner']})
    return dict(levels=levels,evidence=dict(sorted(evidence.items())),unselected_meter_changes=[b for b,e in evidence.items() if e['meter_change'] and b not in cuts],single_family_only=[b for b,e in sorted(evidence.items()) if e['scales'] and all(len(f)==1 for f in e['scales'].values())])


def recurrence_regions(rows, consolidations):
    """Project native MS24 relationships into exact interval records."""
    starts=[F(r['measure']['start_tick']) for r in rows]
    end=F(rows[-1]['measure']['end_tick'])
    regions=[]
    for mode,result in consolidations.items():
        for i,r in enumerate(result.relationships):
            for a,b in r.converging_coverage:
                a,b,d=F(a),F(b),F(r.displacement_ticks)
                if not (d>0 and starts[0]<=a<b<=end and starts[0]<=a+d<b+d<=end):
                    raise ValueError('recurrence outside chronology')
                regions.append(dict(mode=mode,index=i,source_start=str(a),source_end=str(b),target_start=str(a+d),target_end=str(b+d),source_bar=bisect_right(starts,a),target_bar=bisect_right(starts,a+d),duration_ticks=str(b-a),shift=r.pitch_class_shift))
    return sorted(regions,key=lambda r:F(r['duration_ticks']),reverse=True)

def analyze_organization(rows, scales, regions):
    """Return complete recurrence evidence and a provisional nested view."""
    if not rows: raise ValueError('empty chronology')
    bounds={r['measure']['bar_1']:(F(r['measure']['start_tick']),F(r['measure']['end_tick'])) for r in rows}
    if list(bounds)!=list(range(1,len(rows)+1)) or any(a>=b for a,b in bounds.values()) or any(bounds[i][1]!=bounds[i+1][0] for i in range(1,len(rows))): raise ValueError('invalid chronology')
    for r in regions:
        a,b,c,d=map(F,(r['source_start'],r['source_end'],r['target_start'],r['target_end']))
        if not (bounds[1][0]<=a<b<=bounds[len(rows)][1] and bounds[1][0]<=c<d<=bounds[len(rows)][1] and c>a and b-a==d-c): raise ValueError('invalid recurrence')
    meters=[dict(bar=b['measure']['bar_1']) for a,b in zip(rows,rows[1:]) if (a['measure']['numerator'],a['measure']['denominator'])!=(b['measure']['numerator'],b['measure']['denominator'])]
    inv=dict(converging_intervals=regions,meter_boundaries=meters)
    pairs=align_regions(inv,scales)
    summary={}
    for scale,ps in pairs.items():
        w=int(scale); counts=Counter()
        for p in ps:
            i,j=p['source_bar'],p['target_bar']; left,right=bounds[i-w][0],bounds[i+w-1][1]; L,R=bounds[j-w][0],bounds[j+w-1][1]
            p['contained_references']=[r for r in p['references'] if F(r['source_start'])<=left and right<=F(r['source_end']) and F(r['target_start'])<=L and R<=F(r['target_end'])]
            p['both_convergent']=len(p['source_families'])>=3 and len(p['target_families'])>=3
            counts['aligned']+=1
            if p['contained_references']: counts['contained']+=1
            if p['shared_families']: counts['shared']+=1
            if p['both_convergent']:
                counts['both_convergent']+=1
                if p['contained_references']: counts['contained_convergent']+=1
        summary[scale]=dict(counts)
    return dict(regions=regions,recurrence=dict(summary=summary,pairs=pairs),hierarchy=build_hierarchy(rows,scales,pairs,inv))

