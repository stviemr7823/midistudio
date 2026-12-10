"""Frozen ML06.1b refinement detector, in-memory interface."""
import bisect, statistics as st, collections as C
from dataclasses import dataclass
from typing import Any
from .models import SourceEvidence
from .stage_models import ConsolidationEvidence
from .texture import TextureEvidence

@dataclass(frozen=True)
class RefinementEvidence:
    source_sha256: str
    note_evidence: list[dict[str, Any]]
    links: list[dict[str, Any]]
    alternatives: list[dict[str, Any]]
    paths: list[dict[str, Any]]

def analyze_refinement(source: SourceEvidence, consolidated: ConsolidationEvidence, texture: TextureEvidence) -> RefinementEvidence:
    digest=source.summary['source_sha256']
    if not digest == consolidated.source_sha256 == texture.source_sha256: raise ValueError('source mismatch')
    notes=[dict(n) for n in source.notes]; base={r['note_id']:r for r in consolidated.note_evidence}; tex={r['note_id']:r for r in texture.note_evidence}; ppq=source.summary['ppq']
    if len(base)!=len(consolidated.note_evidence) or len(tex)!=len(texture.note_evidence): raise ValueError('duplicate evidence note IDs')
    for n in notes:
        for k in ('start','end','pitch','duration'): n[k]=int(n[k])
    ix={n['id']:n for n in notes};assert len(ix)==len(notes)==len(base)==len(tex) and ix.keys()==base.keys()==tex.keys()
    by=C.defaultdict(list)
    for n in notes:by[n['part']].append(n)
    evidence=[]; selected=[]; paths=[]; alternatives=[]
    for part,nn in sorted(by.items()):
        if source.parts[part]['gm_drum_channel']:
            for n in sorted(nn,key=lambda n:(n['start'],n['pitch'],n['id'])):
                i=n['id']; label='excluded_percussion'
                if base[i]['label']!=label or tex[i]['label']!=label: raise ValueError('invalid percussion evidence')
                evidence.append(dict(note_id=i,part=part,baseline=label,texture_label=label,label=label,reason='gm_drum_channel',figuration_evidence=0,bass_evidence=0,supported_motivic=0,selective_path=0,conflict=0))
            continue
        nn.sort(key=lambda n:(n['start'],n['pitch'],n['id'])); starts=[n['start'] for n in nn]
        def win(lo,hi):return nn[bisect.bisect_left(starts,lo):bisect.bisect_right(starts,hi)]
        fig={n['id'] for n in nn if tex[n['id']]['label']=='figuration'}; bass={n['id'] for n in nn if tex[n['id']]['label']=='bass_evidence'}; added=set()
        # Relative low octave support, including short articulations, only where texture exists.
        for n in nn:
            i=n['id']; local=win(n['start']-2*ppq,n['start']+2*ppq)
            upper=[q for q in local if q['id'] in fig and q['pitch']>n['pitch']]
            if len(upper)<3:continue
            for m in win(n['start']-.15*ppq,n['start']+.15*ppq):
                if m['pitch']!=n['pitch']+12:continue
                if sum(q['pitch']>m['pitch'] for q in upper)>=3 and min(n['end'],m['end'])>max(n['start'],m['start']):added.update((i,m['id']))
            # Isolated low sustained note beneath established faster figuration.
            if n['duration']>=2*ppq and sum(q['pitch']>=n['pitch']+12 for q in upper)>=4:added.add(i)
        bass |= added
        # Independent recurrence may compete with the periodic stream. Require local upper-register separation,
        # not merely highest pitch at an onset. No hard exclusion of interior residual candidates.
        eligible=[]; features={}
        for n in nn:
            i=n['id']; pulse=float(tex[i]['pulse_ticks'] or 0)
            context=[q for q in win(n['start']-2*ppq,n['start']+2*ppq) if q['id'] in fig and q['id']!=i]
            upper=bool(len(context)>=3 and n['pitch']>=st.median(q['pitch'] for q in context)+3)
            features[i]=(pulse,upper)
            if i not in bass and pulse and (i not in fig or upper):eligible.append(n)
        es=[n['start'] for n in eligible]; out=C.defaultdict(list); inc=C.defaultdict(list)
        for n in eligible:
            i=n['id']; pulse,upper=features[i]
            for m in eligible[bisect.bisect_right(es,n['start']+.2*pulse):bisect.bisect_right(es,n['start']+9*pulse)]:
                j=m['id']; interval=abs(n['pitch']-m['pitch']); gap=max(0,m['start']-n['end'])
                if interval>5 or m['start']<n['end']-.15*pulse:continue
                if (i in fig or j in fig) and (interval!=0 or not (upper and features[j][1])):continue
                if not any(q['id'] in fig and q['id'] not in (i,j) for q in win(n['start']+1,m['start']-1)):continue
                cost=round(interval/4+gap/(3*pulse)+.12*(m['start']-n['start'])/pulse+.15*abs(n['duration']-m['duration'])/pulse,8)
                out[i].append((cost,j));inc[j].append((cost,i));alternatives.append(dict(part=part,from_id=i,to_id=j,cost=cost))
        nxt={};prev={}
        for i,opts in sorted(out.items()):
            opts.sort(); cost,j=opts[0]; back=sorted(inc[j]);
            if back[0][1]!=i or (len(opts)>1 and opts[1][0]-cost<.08) or (len(back)>1 and back[1][0]-cost<.08):continue
            nxt[i]=j;prev[j]=i;selected.append(dict(part=part,from_id=i,to_id=j,cost=cost))
        promoted=set()
        for i in sorted(set(nxt)-set(prev)):
            seq=[i]
            while seq[-1] in nxt:seq.append(nxt[seq[-1]])
            qualifies=len(seq)>=3 and (any(x not in fig for x in seq))
            if qualifies:promoted.update(seq)
            paths.append(dict(part=part,note_ids=' '.join(seq),notes=len(seq),promoted=int(qualifies)))
        for n in nn:
            i=n['id']; b=base[i]['label']; old=tex[i]['label']; label=old; reason='texture_fallback'
            if b=='supported_melodic':label=b;reason='preserve_supported_baseline'
            elif i in bass:label='bass_evidence';reason='bass_context'
            elif i in promoted:label='possible_melodic';reason='selective_path'
            elif old=='possible_melodic' and tex[i]['reason']=='residual_link_across_figuration':label='unclassified';reason='insufficient_selective_linkage'
            evidence.append(dict(note_id=i,part=part,baseline=b,texture_label=old,label=label,reason=reason,figuration_evidence=int(i in fig or b=='figuration'),bass_evidence=int(i in bass),supported_motivic=base[i]['supported_motivic'],selective_path=int(i in promoted),conflict=int(label in ('supported_melodic','possible_melodic') and (i in fig or i in bass))))
    return RefinementEvidence(digest,evidence,selected,alternatives,paths)
