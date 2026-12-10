"""Extracted frozen ML05.4-motives.py algorithm; in-memory records."""
import json, statistics, math
from collections import defaultdict, Counter
from fractions import Fraction
from bisect import bisect_right
from .stage_models import RecurrenceEvidence

def js(x): return json.dumps(x,separators=(',',':'))
def sign(x):return (x>0)-(x<0)

def analyze_recurrence(source, presence) -> RecurrenceEvidence:
    sm=source.summary; ppq=sm['ppq']; pm={'excluded_drums':presence.excluded_drums}
    if presence.source_sha256 != sm['source_sha256']: raise ValueError('source mismatch')
    notes={n['id']:dict(n) for n in source.notes}
    for n in notes.values():
        for k in ('start','end','duration','pitch'):n[k]=int(n[k])
    paths=defaultdict(list); membership={}; labels={}
    for f in presence.fragments:
        ids=json.loads(f['note_ids']); assert len(ids)==int(f['notes'])
        for i in ids:
            assert i not in membership and notes[i]['part']==f['part'];membership[i]=f['id'];labels[i]=f['label'];paths[int(f['path'])].append(notes[i])
    assert len(membership)==len(notes)-pm['excluded_drums']
    assert {r['note_id']:(r['fragment'],r['label']) for r in presence.note_membership}=={i:(membership[i],labels[i]) for i in membership}
    beats=source.beats; from fractions import Fraction
    starts=[Fraction(b['start']) for b in beats]
    groups=defaultdict(dict); windows=0; skipped=Counter()
    for path,ns in sorted(paths.items()):
        ns.sort(key=lambda n:(n['start'],n['pitch'],n['id']))
        assert len({n['part'] for n in ns})==1 and all(x['end']<=y['start'] for x,y in zip(ns,ns[1:]))
        for i in range(len(ns)):
            for length in range(3,9):
                f=ns[i:i+length]
                if len(f)!=length:break
                gaps=tuple(y['start']-x['start'] for x,y in zip(f,f[1:])); pitches=tuple(n['pitch'] for n in f)
                if max(gaps)>2*ppq:break
                windows+=1
                if len(set(pitches))==1:skipped['repeated_pitch']+=1;continue
                if length>=4 and len(set(pitches))==2 and all(pitches[j]==pitches[j-2] for j in range(2,length)):skipped['alternation']+=1;continue
                intervals=tuple(y-x for x,y in zip(pitches,pitches[1:])); g=math.gcd(*gaps); rhythm=tuple(x//g for x in gaps)
                art=tuple('short' if 2*n['duration']<gap else 'long' if n['duration']>gap else 'held' for n,gap in zip(f,gaps+(gaps[-1],)))
                key=(intervals,rhythm); onset=tuple(n['start'] for n in f); ensemble=(onset,pitches[0]%12)
                occ=groups[key].setdefault(ensemble,[])
                occ.append(dict(path=path,part=f[0]['part'],note_ids=[n['id'] for n in f],pitches=pitches,durations=[n['duration'] for n in f],articulation=art,fragments=sorted({membership[n['id']] for n in f}),labels=sorted({labels[n['id']] for n in f}),end=f[-1]['end']))
    # Recurrence must have at least two nonoverlapping onset spans; overlapping copies remain evidence.
    ranked=[]
    for key,occs in groups.items():
        spans=sorted({e[0] for e in occs},key=lambda x:(x[-1],x[0],x)); last=-1; independent=0
        for ons in spans:
            if ons[0]>last:independent+=1;last=ons[-1]
        if independent>=2:ranked.append((key,occs,independent))
    ranked.sort(key=lambda z:(-z[2],-len(z[0][0]),z[0]))
    families=[]; occurrences=[]; buckets=defaultdict(list); probe=[]
    for k,(key,occs,independent) in enumerate(ranked,1):
        intervals,rhythm=key; mid=f'M{k:05d}'; cross=0; doubled=0; arts=Counter(); label_counts=Counter(); distinct_starts=len({e[0][0] for e in occs})
        for (ons,pc),members in sorted(occs.items()):
            oid=f'O{len(occurrences)+1:06d}'; parts=sorted({m['part'] for m in members}); crossing=any(len(m['fragments'])>1 for m in members);cross+=crossing;doubled+=len(parts)>1
            arts.update({tuple(m['articulation']) for m in members}); label_counts.update({label for m in members for label in m['labels']})
            row=dict(id=oid,motive=mid,start=ons[0],last_onset=ons[-1],end=max(m['end'] for m in members),measure_first=beats[bisect_right(starts,ons[0])-1]['musical_measure'],measure_last=beats[bisect_right(starts,max(m['end'] for m in members)-1)-1]['musical_measure'],onsets=js(ons),parts=js(parts),members=js(members),cross_fragment=int(crossing),doubled=int(len(parts)>1));occurrences.append(row)
            if ppq==192 and ons[0] in (480,1248) and intervals in ((0,0,-4),(0,0,-3)) and rhythm==(1,1,1):probe.append(row)
        fam=dict(id=mid,notes=len(intervals)+1,intervals=js(intervals),rhythm=js(rhythm),ensemble_occurrences=len(occs),instrumental_occurrences=sum(map(len,occs.values())),distinct_starts=distinct_starts,nonoverlap_onset_spans=independent,cross_fragment_occurrences=cross,doubled_occurrences=doubled,articulation_counts=js(sorted((list(k),v) for k,v in arts.items())),label_counts=js(dict(sorted(label_counts.items()))));families.append(fam)
        buckets[(tuple(map(sign,intervals)),rhythm)].append((mid,intervals))
    # Pairwise bounded interval variants; no transitive merging. Index one-coordinate edits.
    links=[]
    for bucket in buckets.values():
        index={iv:mid for mid,iv in bucket}
        for mid,iv in bucket:
            for j,x in enumerate(iv):
                for delta in (1,2):
                    y=x+delta
                    if sign(x)!=sign(y):continue
                    other=index.get(iv[:j]+(y,)+iv[j+1:])
                    if other:links.append(dict(a=mid,b=other,relationship='single_interval_variant',interval_index=j,delta_semitones=delta))
    links.sort(key=lambda r:(r['a'],r['b']))
    return RecurrenceEvidence(sm['source_sha256'], families, occurrences, links, probe)
