import statistics as st
from dataclasses import dataclass
from math import isfinite
from collections import defaultdict,Counter
from fractions import Fraction as F
from math import log2
# Provisional effect floors, in feature units. No inferred probabilities.
FLOORS={'attacks_per_beat':1.,'distinct_positions_per_beat':.5,'offbeat_share':.15,'mean_sounding_notes':1.,'grid_entropy':.3}
def measure_rows(data):
    by=defaultdict(list); cells=data['cells']; bars=defaultdict(list)
    for j,c in enumerate(cells): bars[c['bar_1']].append(j)
    for r in data['rows']:
        if r['channel']!=9: by[r['cell']].append(r)
    result=[]
    for b,idx in sorted(bars.items()):
        cs=[cells[j] for j in idx]; meter=cs[0]['meter']; duration=sum(F(c['end'])-F(c['start']) for c in cs)
        attacks=0; off=0; positions=0; sounding=F(0); grids=Counter()
        for j in idx:
            phases=set()
            for r in by[j]:
                attacks+=r['onsets']; sounding+=F(r['note_ticks']); grids.update(r['grid']); phases.update(F(p) for p,n in r['phases'].items() if n); off+=sum(n for p,n in r['phases'].items() if F(p)!=0)
            positions+=len(phases)
        assert attacks==sum(grids.values())
        result.append(dict(bar=b,meter=meter,partial=any(c['partial'] for c in cs),attacks=attacks,features=dict(attacks_per_beat=attacks/len(cs),distinct_positions_per_beat=positions/len(cs),offbeat_share=off/attacks if attacks else None,mean_sounding_notes=float(sounding/duration),grid_entropy=-sum(n/attacks*log2(n/attacks) for n in grids.values() if n) if attacks else None)))
    return result

def compare(x, peers, floor, minimum_peers=8, mad_multiplier=3):
    if x is None or len(peers)<minimum_peers:return None
    med=st.median(peers); mad=st.median(abs(v-med) for v in peers); delta=x-med
    threshold=max(floor,mad_multiplier*1.4826*mad)
    return dict(value=x,median=med,mad=mad,threshold=threshold,n=len(peers),delta=delta,flag=abs(delta)>=threshold)

@dataclass(frozen=True)
class AssessmentPolicy:
    radius: int = 8
    minimum_peers: int = 8
    mad_multiplier: float = 3.0
    minimum_families: int = 2
    floors: tuple = tuple(FLOORS.items())

    def __post_init__(self):
        if any(type(v) is not int or v < 1 for v in (self.radius,self.minimum_peers,self.minimum_families)):
            raise ValueError('Positive integer policy values required')
        if not isfinite(self.mad_multiplier) or self.mad_multiplier < 0:
            raise ValueError('Invalid MAD multiplier')
        if len(self.floors)!=len(FLOORS) or set(dict(self.floors))!=set(FLOORS) or any(not isfinite(v) or v<=0 for _,v in self.floors):
            raise ValueError('Positive finite floors required for all features')

def assess(rows, policy=AssessmentPolicy()):
    region=0; prev=None; previous_bar=None
    for r in rows:
        if r['meter']!=prev or previous_bar is None or r['bar']!=previous_bar+1:region+=1
        previous_bar=r['bar']
        prev=r['meter'];r['region']=region
    valid=[r for r in rows if not r['partial'] and r['attacks']>0]
    by=defaultdict(list); reg=defaultdict(list)
    for r in valid:by[r['meter']].append(r);reg[r['region']].append(r)
    for r in valid:
        g=[p for p in by[r['meter']] if p is not r]; l=[p for p in reg[r['region']] if 0<abs(p['bar']-r['bar'])<=policy.radius]
        r['comparisons']={}; flags=[]
        for k,floor in policy.floors:
            x=r['features'][k]; a=compare(x,[p['features'][k] for p in g if p['features'][k] is not None],floor,policy.minimum_peers,policy.mad_multiplier); b=compare(x,[p['features'][k] for p in l if p['features'][k] is not None],floor,policy.minimum_peers,policy.mad_multiplier)
            r['comparisons'][k]={'meter':a,'local':b}
            if a and b and a['flag'] and b['flag'] and a['delta']*b['delta']>0:flags.append(k)
        r['flags']=flags
    # Require two distinct feature families (density metrics count once).
    def families(r):return len({ 'density' if k in ('attacks_per_beat','distinct_positions_per_beat') else k for k in r.get('flags',[])})
    flagged=[r for r in valid if families(r)>=policy.minimum_families]; passages=[]
    for r in flagged:
        if not passages or r['bar']!=passages[-1][-1]['bar']+1 or r['region']!=passages[-1][-1]['region']:passages.append([])
        passages[-1].append(r)
    return dict(measures=len(rows),eligible=len(valid),partial=sum(r['partial'] for r in rows),no_attacks=sum(not r['partial'] and not r['attacks'] for r in rows),flagged=len(flagged),passages=[dict(start=p[0]['bar'],end=p[-1]['bar'],meter=p[0]['meter'],features=dict(Counter(k for r in p for k in r['flags']))) for p in passages],rows=rows)


def analyze_rhythmic_assessment(grouped, *, policy=AssessmentPolicy()):
    """Assess MS25 grouped-beat evidence; does not mutate input.

    Counts refer to supported measures. Unsupported measure numbers are
    reported separately. No inferred musical significance or probabilities.
    """
    rows=measure_rows(grouped)
    result=assess(rows,policy)
    unsupported=sorted(set(grouped['unsupported_measures']))
    if set(unsupported)&{r['bar'] for r in rows}:
        raise ValueError('Unsupported measures overlap supplied cells')
    result['unsupported_measures']=unsupported
    result['total_measures']=len(rows)+len(unsupported)
    return result
