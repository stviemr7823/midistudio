from dataclasses import dataclass
from typing import Any
from collections import defaultdict, Counter
import json

def index(rows, key):
    result={r[key]:r for r in rows}
    if len(result)!=len(rows): raise ValueError('duplicate identity: '+key)
    return result

@dataclass(frozen=True)
class UnionEvidence:
    source_sha256: str
    note_evidence: list[dict[str, Any]]

def analyze_union(source, consolidated, refined):
    digest=source.summary['source_sha256']
    if not digest==consolidated.source_sha256==refined.source_sha256: raise ValueError('source mismatch')
    n=index(source.notes,'id'); b=index(consolidated.note_evidence,'note_id'); r=index(refined.note_evidence,'note_id')
    if n.keys()!=b.keys() or n.keys()!=r.keys(): raise ValueError('note inventory mismatch')
    pos={'supported_melodic','possible_melodic'}; rows=[]
    for i in n:
        x,y=b[i],r[i]; bl,rl=x['label'],y['label']
        if y['baseline']!=bl or x['supported_motivic']!=y['supported_motivic']: raise ValueError('inconsistent upstream evidence: '+i)
        bp,rp=bl in pos,rl in pos
        label='supported_melodic' if 'supported_melodic' in (bl,rl) else 'possible_melodic' if bp or rp else rl
        fig=int(y['figuration_evidence']); bass=int(y['bass_evidence'])
        rows.append(dict(note_id=i,baseline=bl,refined=rl,label=label,melodic_origin='both' if bp and rp else 'symbolic_only' if bp else 'texture_only' if rp else 'neither',figuration_evidence=fig,bass_evidence=bass,supported_motivic=x['supported_motivic'],selective_path=y['selective_path'],conflict=int((bp or rp) and (fig or bass))))
    return UnionEvidence(digest,rows)
