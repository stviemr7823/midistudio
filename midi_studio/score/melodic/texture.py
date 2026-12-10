"""Frozen ML06.1a texture detector, in-memory interface."""
import statistics,bisect,collections
from dataclasses import dataclass
from typing import Any
from .models import SourceEvidence
from .stage_models import ConsolidationEvidence

@dataclass(frozen=True)
class TextureEvidence:
    source_sha256: str
    note_evidence: list[dict[str, Any]]
    streams: list[dict[str, Any]]
    links: list[dict[str, Any]]

def analyze_texture(source: SourceEvidence, consolidated: ConsolidationEvidence) -> TextureEvidence:
    digest=source.summary['source_sha256']
    if digest != consolidated.source_sha256: raise ValueError('source mismatch')
    ppq=source.summary['ppq']; notes=[dict(n) for n in source.notes]; old={r['note_id']:r['label'] for r in consolidated.note_evidence}
    if len(old)!=len(consolidated.note_evidence): raise ValueError('duplicate baseline note IDs')
    for n in notes:
        for k in ('start','end','pitch','duration'):n[k]=int(n[k])
    ids={n['id'] for n in notes};assert len(ids)==len(notes) and ids==set(old)
    by=collections.defaultdict(list)
    for n in notes:by[n['part']].append(n)
    evidence={}; streams=[]; links=[]
    for part,nn in sorted(by.items()):
        if source.parts[part]['gm_drum_channel']:
            for n in sorted(nn,key=lambda n:(n['start'],n['pitch'],n['id'])):
                i=n['id']
                if old[i]!='excluded_percussion': raise ValueError('invalid percussion baseline')
                evidence[i]=dict(note_id=i,part=part,baseline=old[i],label=old[i],reason='gm_drum_channel',pulse_ticks='',residual_links=0)
            continue
        nn.sort(key=lambda n:(n['start'],n['pitch'],n['id'])); starts=[n['start'] for n in nn]; N=len(nn)
        def window(lo,hi):return nn[bisect.bisect_left(starts,lo):bisect.bisect_right(starts,hi)]
        bass=set()
        for n in nn:
            if n['duration']<2*ppq:continue
            nearby=window(n['start']-ppq*.12,n['start']+ppq*.12)
            for m in nearby:
                if abs(n['pitch']-m['pitch'])==12 and m['duration']>=2*ppq and abs(n['end']-m['end'])<=ppq*.5:
                    # Require evidence of higher, faster material during octave sustain.
                    if sum(q['pitch']>max(n['pitch'],m['pitch']) and q['duration']<ppq*1.5 for q in window(max(n['start'],m['start']),min(n['end'],m['end'])))>=3:bass.update((n['id'],m['id']))
        # Discover local pulse chains without using a score grid or melody labels.
        candidates=[]
        for n in nn:
            if n['id'] in bass or n['duration']>ppq*1.5:continue
            for m in window(n['start']+ppq*.23,n['start']+ppq*1.35):
                if m['id'] in bass or m['duration']>ppq*1.5 or abs(m['pitch']-n['pitch'])>12:continue
                chain=[n,m]; gaps=[m['start']-n['start']]
                while len(chain)<24:
                    last=chain[-1]; pulse=statistics.median(gaps[-4:]); target=last['start']+pulse
                    opts=[q for q in window(target-pulse*.26,target+pulse*.26) if q['id'] not in bass and q['duration']<=1.55*pulse and abs(q['pitch']-last['pitch'])<=12]
                    if not opts:break
                    q=min(opts,key=lambda q:(abs(q['start']-target)/pulse+.035*abs(q['pitch']-last['pitch'])+.2*abs(q['duration']-last['duration'])/pulse,q['id']))
                    gaps.append(q['start']-last['start']);chain.append(q)
                if len(chain)<7 or len({q['pitch'] for q in chain})<3:continue
                # Recurring signed interval pairs suggest arpeggiated/cyclic texture.
                iv=[y['pitch']-x['pitch'] for x,y in zip(chain,chain[1:])]; pairs=list(zip(iv,iv[1:])); cyc=len(pairs)-len(set(pairs))
                if cyc<2:continue
                pulse=statistics.median(gaps); regular=statistics.mean(abs(g-pulse)/pulse for g in gaps)
                candidates.append((len(chain),cyc,-regular,tuple(q['id'] for q in chain),pulse))
        fig=set(); pulse_at={}; selected=[]
        for length,cyc,reg,seq,pulse in sorted(candidates,reverse=True):
            if len(set(seq)-fig)<max(3,length//2):continue
            selected.append((seq,pulse));fig.update(seq)
            streams.append(dict(part=part,note_ids=' '.join(seq),pulse_ticks=round(pulse,3),notes=length))
        index={n['id']:n for n in nn}
        for seq,pulse in selected:
            lo=index[seq[0]]['start'];hi=index[seq[-1]]['end']
            for q in window(lo-pulse,hi+pulse):pulse_at.setdefault(q['id'],[]).append(pulse)
        residual=[n for n in nn if n['id'] not in bass|fig and n['id'] in pulse_at]
        rs=[n['start'] for n in residual]; adj=collections.defaultdict(set)
        for n in residual:
            pulse=statistics.median(pulse_at[n['id']]);
            for m in residual[bisect.bisect_right(rs,n['start']+pulse*.25):bisect.bisect_right(rs,n['start']+pulse*9)]:
                if abs(m['pitch']-n['pitch'])>5 or m['start']<n['end']-pulse*.15:continue
                # Require at least one intervening accompaniment onset.
                if not any(q['id'] in fig for q in window(n['start']+1,m['start']-1)):continue
                adj[n['id']].add(m['id']);adj[m['id']].add(n['id']);links.append(dict(part=part,from_id=n['id'],to_id=m['id']))
        for n in nn:
            i=n['id']; label=old[i]; reason='frozen_fallback'; pulse=statistics.median(pulse_at[i]) if i in pulse_at else None
            if i in bass:label='bass_evidence';reason='sustained_octave_with_faster_upper_material'
            elif i in fig:label='figuration';reason='local_recurrent_interval_pulse_chain'
            elif pulse and adj[i]:label='possible_melodic';reason='residual_link_across_figuration'
            evidence[i]=dict(note_id=i,part=part,baseline=old[i],label=label,reason=reason,pulse_ticks=round(pulse,3) if pulse else '',residual_links=len(adj[i]))
    return TextureEvidence(digest,list(evidence.values()),streams,links)
