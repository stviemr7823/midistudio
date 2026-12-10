"""Extracted frozen ML05.3-presence.py algorithm; in-memory records."""
import json, statistics, math
from collections import defaultdict, Counter
from fractions import Fraction
from bisect import bisect_right
from .stage_models import PresenceEvidence

def js(x): return json.dumps(x,separators=(',',':'))
def paths(notes,ppq):
    result=[]
    for part in sorted({n['part'] for n in notes}):
        active=[]
        for n in sorted((n for n in notes if n['part']==part),key=lambda n:(n['start'],n['pitch'],n['id'])):
            active=[p for p in active if n['start']-p[-1]['end']<=ppq]
            candidates=[]
            for i,p in enumerate(active):
                a=p[-1];gap=n['start']-a['end'];interval=abs(n['pitch']-a['pitch'])
                if gap<0 or interval>12:continue
                cost=interval/4+2*gap/ppq+.5*abs(n['duration']-a['duration'])/max(1,n['duration'],a['duration'])
                if cost<=3:candidates.append((cost,i))
            if candidates:active[min(candidates)[1]].append(n)
            else:
                p=[n];active.append(p);result.append(p)
    return result

def fragments(path,ppq):
    # Partition at conspicuous held-note endings; bound long paths without overlapping windows.
    current=[]
    for i,n in enumerate(path):
        current.append(n)
        gap=path[i+1]['start']-n['end'] if i+1<len(path) else ppq+1
        held=len(current)>=4 and n['duration']>=ppq and n['duration']>=2*statistics.median(x['duration'] for x in current[:-1])
        if gap>ppq/2 or held or len(current)>=16 or i==len(path)-1:
            yield current;current=[]


def analyze_presence(source) -> PresenceEvidence:
    summary=source.summary; ppq=summary['ppq']; parts=source.parts; notes=[dict(n) for n in source.notes]
    assert len(notes)==summary['notes']==len({n['id'] for n in notes});assert all(n['end']-n['start']==n['duration']>0 for n in notes)
    pitched=[n for n in notes if not parts[n['part']]['gm_drum_channel']]; beats=source.beats;starts=[Fraction(b['start']) for b in beats]; byid={n['id']:n for n in notes}
    def context(n):
        b=beats[bisect_right(starts,n['start'])-1]; others=[byid[i] for i in json.loads(b['note_ids']) if i!=n['id'] and not parts[byid[i]['part']]['gm_drum_channel'] and byid[i]['start']<=n['start']<byid[i]['end']];return others
    ps=paths(pitched,ppq);rows=[]; membership=[];groups=defaultdict(list)
    for pi,p in enumerate(ps):
        for f in fragments(p,ppq):
            fid=f'F{len(rows)+1:05d}'; pitches=[n['pitch'] for n in f]; intervals=[y-x for x,y in zip(pitches,pitches[1:])]; gaps=[y['start']-x['start'] for x,y in zip(f,f[1:])]; dur=[n['duration'] for n in f]; n=len(f)
            contexts=[context(x) for x in f]; independent=sum(not any(y['start']==x['start'] and y['pitch']%12!=x['pitch']%12 for y in c) for x,c in zip(f,contexts))/n
            regular=bool(gaps) and max(gaps)-min(gaps)<=max(1,ppq/48); alternating=n>=4 and len(set(pitches))==2 and all(pitches[i]==pitches[i-2] for i in range(2,n)) and pitches[0]!=pitches[1]
            cycle=next((k for k in range(2,5) if n>=2*k and all(pitches[i]==pitches[i-k] for i in range(k,n))),0)
            shortlong=n>=4 and regular and dur[-1]>=2*statistics.median(dur[:-1]); motion=len(set(pitches))>=2; flags=[]
            if regular:flags.append('regular_onsets')
            if shortlong:flags.append('terminal_lengthening')
            if alternating:flags.append('alternation')
            if cycle:flags.append('pitch_cycle')
            if independent>=.5:flags.append('onset_independence')
            if n<3:label='insufficient'
            elif not motion:label='repeated_pitch'
            elif regular and (alternating or cycle) and not shortlong:label='figuration_candidate'
            elif shortlong or (n>=4 and independent>=.5 and not cycle):label='melodic_candidate'
            else:label='uncertain'
            b0=beats[bisect_right(starts,f[0]['start'])-1];b1=beats[bisect_right(starts,max(f[0]['start'],f[-1]['end']-1))-1]
            row=dict(id=fid,path=pi+1,part=f[0]['part'],start=f[0]['start'],end=f[-1]['end'],measure_first=b0['musical_measure'],measure_last=b1['musical_measure'],notes=n,pitches=js(pitches),intervals=js(intervals),onset_gaps=js(gaps),durations=js(dur),onset_independence=round(independent,4),flags=js(flags),label=label,note_ids=js([x['id'] for x in f]));rows.append(row)
            for x in f:membership.append(dict(note_id=x['id'],fragment=fid,label=label))
            if n>=3:groups[(tuple(x['start'] for x in f),tuple(intervals),pitches[0]%12)].append(row)
    doubling=[]
    for g in groups.values():
        if len({r['part'] for r in g})>=2:doubling.append(dict(id=f'D{len(doubling)+1:05d}',start=g[0]['start'],fragments=js([r['id'] for r in g]),parts=js(sorted({r['part'] for r in g})),count=len(g)))
    assert Counter(m['note_id'] for m in membership)==Counter(n['id'] for n in pitched)
    return PresenceEvidence(summary['source_sha256'], rows, membership, doubling, [r for r in rows if r['start']<2304 and r['end']>384], [dict(part=p,name=parts[p]['name'],**{k:sum(r['notes'] for r in rows if r['part']==p and r['label']==k) for k in ['melodic_candidate','figuration_candidate','uncertain','repeated_pitch','insufficient']}) for p in sorted(parts)], len(notes)-len(pitched))
