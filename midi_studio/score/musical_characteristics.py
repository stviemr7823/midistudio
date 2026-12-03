"""Descriptive tempo, metrical attack and sectional relationship qualification."""
from fractions import Fraction as F
from collections import defaultdict, Counter
from .structural_boundaries import profile, distances as boundary_distances
from .metrical import grouping

def weighted_median(pairs):
    pairs=list(pairs)
    if not pairs or any(w<=0 for _,w in pairs): raise ValueError("Invalid weighted distribution")
    total=sum(w for _,w in pairs); s=0
    for v,w in sorted(pairs):
        s+=w
        if s*2>=total:return v
    raise ValueError('empty distribution')
def tempo(rows):
    """Score-tick-weighted tempo; pulse levels are candidates."""
    pairs=defaultdict(list)
    for r in rows:
        m=r['measure']; meter=f"{m['numerator']}/{m['denominator']}"
        seg=r['tempo_segments']; length=F(m['end_tick'])-F(m['start_tick'])
        if length <= 0 or sum(F(s['ticks']) for s in seg)!=length or any(F(s['tempo_us'])<=0 or F(s['ticks'])<=0 for s in seg):
            raise ValueError("Invalid tempo coverage")
        for s in seg:pairs[meter].append((F(s['tempo_us']),F(s['ticks'])))
    out={}
    for meter,p in pairs.items():
        n,d=map(int,meter.split('/')); q=60_000_000/weighted_median(p); gs=grouping(n,d); group=gs[0] if gs and len(set(gs))==1 else None
        out[meter]={'quarter_bpm':float(q),'grouped_bpm':float(q*d/(4*group)) if group else None,'measure_bpm':float(q*d/(4*n)),'min_quarter_bpm':float(60_000_000/max(v for v,w in p)),'max_quarter_bpm':float(60_000_000/min(v for v,w in p)),'distinct_tempos':len(set(v for v,w in p)),'ticks':str(sum(w for v,w in p))}
    return out
def activity(g):
    """Beat-cell attack distributions, not inferred accompaniment voices."""
    rows=defaultdict(list)
    for r in g['rows']:
        if r['channel']!=9:rows[r['cell']].append(r)
    groups=defaultdict(list); bybar=defaultdict(list)
    for i,c in enumerate(g['cells']):
        if c['partial']:continue
        rr=rows[i]; n=sum(r['onsets'] for r in rr); bass=sum(r['bass_attacks'] for r in rr); phases=Counter()
        for r in rr:phases.update(r['phases'])
        item={'bar':c['bar_1'],'beat':c['position'],'meter':c['meter'],'attacks':n,'bass_attacks':bass,'velocity_sum':sum(r['velocity_sum'] for r in rr),'distinct_phases':len(phases),'nonbass_attacks':n-bass}
        if not 0<=bass<=n: raise ValueError("Invalid bass attack count")
        groups[(c['meter'],c['position'])].append(item);bybar[c['bar_1']].append(item)
    out={}
    for (m,b),v in groups.items():
        out.setdefault(m,{})[str(b)]={'cells':len(v),'mean_attacks':sum(x['attacks'] for x in v)/len(v),'mean_bass_attacks':sum(x['bass_attacks'] for x in v)/len(v),'mean_nonbass_attacks':sum(x['nonbass_attacks'] for x in v)/len(v),'bass_presence':sum(x['bass_attacks']>0 for x in v)/len(v)}
    # Proxy only: all three beats active; bass attacks in beat one only, nonbass attacks in both remaining beats.
    triple=[v for v in bybar.values() if len(v)==3 and v[0]['meter']=='3/4']
    qualifying=[v[0]['bar'] for v in triple if v[0]['bass_attacks']>0 and all(x['bass_attacks']==0 and x['nonbass_attacks']>0 for x in v[1:])]
    return {'by_meter_beat':out,'triple_proxy':{'eligible':len(triple),'bars':qualifying},'cells':list(x for v in bybar.values() for x in v)}
def merge(xs):
 out=[]
 for a,b in sorted(xs):
  if out and a<=out[-1][1]:out[-1]=(out[-1][0],max(b,out[-1][1]))
  else:out.append((a,b))
 return out
def sectional_relationships(rows, regions):
 if not rows: return []
 groups=defaultdict(list); end=F(rows[-1]['measure']['end_tick']); start=F(rows[0]['measure']['start_tick'])
 for r in regions:
  a,b,c,d=map(F,[r[k] for k in ('source_start','source_end','target_start','target_end')]);
  if not (start<=a<b<=end and start<=c<d<=end and a<c and b-a==d-c): raise ValueError("Invalid recurrence interval")
  if b>c:continue
  groups[(c-a,r['shift'])].append((a,b,r))
 out=[]
 for (delta,shift),rs in groups.items():
  for a,b in merge([(a,b) for a,b,_ in rs]):
   c,d=a+delta,b+delta
   if b>c:continue
   def full(x,y):return [r for r in rows if x<=F(r['measure']['start_tick']) and F(r['measure']['end_tick'])<=y and not r['measure']['partial']]
   A,B,C=full(a,b),full(b,c),full(c,d)
   if min(len(A),len(C))<8:continue
   # gap smaller than two complete bars: near adjacent, not return through contrast
   kind='near_adjacent' if len(B)<2 else 'separated'
   distances=None
   if len(B)>=4:
    _,distances=boundary_distances(profile(A),profile(B))
   out.append(dict(source=[str(a),str(b)],target=[str(c),str(d)],delta=str(delta),shift=shift,source_bars=[A[0]['measure']['bar_1'],A[-1]['measure']['bar_1']],target_bars=[C[0]['measure']['bar_1'],C[-1]['measure']['bar_1']],full_bars=[len(A),len(B),len(C)],gap_ticks=str(c-b),kind=kind,gap_distances=distances,references=[r for x,y,r in rs if a<=x and y<=b]))
 return sorted(out,key=lambda r:-F(r['source'][1])+F(r['source'][0]))

