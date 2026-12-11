"""Multiscale musical change measurement; candidates are not formal boundaries."""
import math, statistics
from fractions import Fraction
from collections import Counter

SCALES=(2,4,8,16)
FAMILIES=('rhythm','texture','harmony','melody')

def relative(a,b):
    return abs(a-b)/(abs(a)+abs(b)) if a or b else 0.

def tv(a,b):
    sa,sb=sum(a.values()),sum(b.values())
    if not sa or not sb: return None
    return .5*sum(abs(a.get(k,0)/sa-b.get(k,0)/sb) for k in a.keys()|b.keys())

def mean(xs): return statistics.mean(xs) if xs else None

def profile(rows):
    q=[float(Fraction(r['measure']['end_tick'])-Fraction(r['measure']['start_tick'])) for r in rows]
    total=sum(q)
    assert total>0
    def weighted(fn): return sum(fn(r)*w for r,w in zip(rows,q))/total
    ch=Counter(); pc=Counter(); intervals=Counter()
    for r in rows:
        for k,v in r['channels'].items():
            if int(k)!=9: ch[k]+=float(Fraction(v['note_ticks']))
        for k,v in enumerate(r['pitch_class_ticks']): pc[k]+=float(Fraction(v))
        intervals.update(r['melodic_intervals'])
    rhythm=[r['rhythm'] for r in rows if r['rhythm_assessment_eligible'] and r['rhythm'] is not None]
    return dict(attacks=weighted(lambda r:r['derived']['pitched_attacks_per_quarter']),
      polyphony=weighted(lambda r:r['derived']['mean_pitched_polyphony']),
      positions=mean([r['distinct_positions_per_beat'] for r in rhythm]),
      offbeat=mean([r['offbeat_share'] for r in rhythm]),
      grid_entropy=mean([r['grid_entropy'] for r in rhythm]),
      runs=weighted(lambda r:r['derived']['collection_starts_per_quarter']),
      channels=ch,pc=pc,intervals=intervals,
      coverage=mean([r['derived']['monophonic_attack_coverage'] for r in rows if r['derived']['monophonic_attack_coverage'] is not None]),
      silence=sum(float(Fraction(r['silent_ticks'])) for r in rows)/total,
      tempo=weighted(lambda r:r['derived']['tempo_us_mean']),
      meters=sorted({(r['measure']['numerator'],r['measure']['denominator']) for r in rows}),
      rhythm_eligible=len(rhythm),interval_count=sum(intervals.values()))

def distances(a,b):
    same_meter=len(a['meters'])==1 and a['meters']==b['meters']
    enough_rhythm=a['rhythm_eligible'] and b['rhythm_eligible']
    def rr(k): return relative(a[k],b[k]) if a[k] is not None and b[k] is not None else None
    # Denominator/grouped beat statistics are comparable only within the same meter.
    rhythm={'attack_density':rr('attacks'),'onset_density':rr('positions') if same_meter and enough_rhythm else None,
            'offbeat_share':abs(a['offbeat']-b['offbeat']) if same_meter and enough_rhythm else None,
            'subdivision_entropy':rr('grid_entropy') if same_meter and enough_rhythm else None}
    texture={'polyphony':rr('polyphony'),'channel_duration_distribution':tv(a['channels'],b['channels']), 'silence_share':abs(a['silence']-b['silence'])}
    harmony={'collection_change_density':rr('runs'),'pitch_class_distribution':tv(a['pc'],b['pc'])}
    melody={'interval_distribution':tv(a['intervals'],b['intervals']) if min(a['interval_count'],b['interval_count'])>=4 else None}
    parts=dict(rhythm=rhythm,texture=texture,harmony=harmony,melody=melody)
    return parts,{k:mean([v for v in p.values() if v is not None]) for k,p in parts.items()}

def analyze_boundaries(rows, *, scales=SCALES, quantile=.90, minimum_distance=.20, minimum_families=3):
    scales=tuple(scales)
    if not scales or len(set(scales))!=len(scales) or any(not isinstance(w,int) or isinstance(w,bool) or w<1 for w in scales): raise ValueError("invalid scales")
    if not 0<quantile<=1 or not 0<=minimum_distance<=1 or not 1<=minimum_families<=4: raise ValueError("invalid selection policy")
    for i,r in enumerate(rows):
        m=r["measure"]
        if Fraction(m["end_tick"])<=Fraction(m["start_tick"]) or (i and (m["bar_1"]!=rows[i-1]["measure"]["bar_1"]+1 or Fraction(m["start_tick"])!=Fraction(rows[i-1]["measure"]["end_tick"]))): raise ValueError("noncontiguous measure evidence")
    out={}
    for w in scales:
        records=[]
        pending_profiles={}
        for i in range(w,len(rows)-w+1):
            left,right=rows[i-w:i],rows[i:i+w]
            a=pending_profiles.pop(i-w, None)
            if any(r['measure']['partial'] for r in left+right): continue
            if a is None:
                a=profile(left)
            b=profile(right)
            pending_profiles[i]=b
            parts,scores=distances(a,b)
            records.append(dict(bar_1=rows[i]['measure']['bar_1'],tick=rows[i]['measure']['start_tick'],left=[left[0]['measure']['bar_1'],left[-1]['measure']['bar_1']],right=[right[0]['measure']['bar_1'],right[-1]['measure']['bar_1']],components=parts,distances=scores,tempo_relative=relative(a['tempo'],b['tempo']),meter_transition= (left[-1]['measure']['numerator'],left[-1]['measure']['denominator'])!=(right[0]['measure']['numerator'],right[0]['measure']['denominator']),melodic_interval_counts=[a['interval_count'],b['interval_count']],rhythm_eligible_counts=[a['rhythm_eligible'],b['rhythm_eligible']]))
        thresholds={}
        for f in FAMILIES:
            xs=sorted(r['distances'][f] for r in records if r['distances'][f] is not None)
            thresholds[f]=max(minimum_distance,xs[math.ceil(quantile*len(xs))-1]) if xs else None
        for r in records:
            r['qualifying_families']=[f for f in FAMILIES if thresholds[f] is not None and r['distances'][f] is not None and r['distances'][f]>=thresholds[f]]
        candidates=[r for r in records if len(r['qualifying_families'])>=minimum_families]
        # Group nearby candidates for presentation; preserve every qualifying boundary.
        groups=[]
        for r in candidates:
            if groups and r['bar_1']-groups[-1][-1]['bar_1']<=max(1,w//2): groups[-1].append(r)
            else: groups.append([r])
        # Representative based on family count only, then earliest; not musical certainty.
        reps=[max(g,key=lambda r:(len(r['qualifying_families']),-r['bar_1']))['bar_1'] for g in groups]
        out[str(w)]=dict(thresholds=thresholds,records=records,candidate_bars=[r['bar_1'] for r in candidates],groups=[[r['bar_1'] for r in g] for g in groups],representatives=reps)
    return out


def boundary_inventory(analysis):
    """Preserve every qualifying family and exact location across scales."""
    inventory={}
    for scale,data in analysis.items():
        for r in data['records']:
            if not r['qualifying_families'] and not r['meter_transition']: continue
            b=r['bar_1']
            item=inventory.setdefault(b,dict(bar_1=b,tick=r['tick'],scales=[],meter_transition=False))
            item['meter_transition'] |= r['meter_transition']
            item['scales'].append(dict(scale=int(scale),families=list(r['qualifying_families']),converging=b in data['candidate_bars']))
    for item in inventory.values():
        item['persistent_families']=[f for f in FAMILIES if sum(f in s['families'] for s in item['scales'])>=2]
    return [inventory[b] for b in sorted(inventory)]

