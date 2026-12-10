from dataclasses import dataclass
from typing import Any
from collections import defaultdict, Counter
import json

def index(rows, key):
    result={r[key]:r for r in rows}
    if len(result)!=len(rows): raise ValueError('duplicate identity: '+key)
    return result

@dataclass(frozen=True)
class TransferEvidence:
    source_sha256: str
    note_evidence: list[dict[str, Any]]
    transfers: list[dict[str, Any]]

def analyze_transfer(recurrence, consolidated, combined):
    digest=recurrence.source_sha256
    if not digest==consolidated.source_sha256==combined.source_sha256: raise ValueError('source mismatch')
    n=index(combined.note_evidence,'note_id'); base=index(consolidated.note_evidence,'note_id'); o=index(recurrence.occurrences,'id'); r=index(consolidated.occurrence_review,'id')
    if n.keys()!=base.keys() or o.keys()!=r.keys() or any(n[i]['baseline']!=base[i]['label'] for i in n):raise ValueError('inventory mismatch')
    pos={'possible_melodic','supported_melodic'}; donors=defaultdict(list); targets=[]
    for oid,x in o.items():
        y=r[oid]
        if x['motive']!=y['motive'] or x['start']!=y['start'] or x['end']!=y['end']:raise ValueError('occurrence mismatch '+oid)
        for m in json.loads(x['members']):
            ids=m['note_ids']; art=tuple(m['articulation'])
            if len(ids)!=int(y['notes']) or len(set(ids))!=len(ids) or not set(ids)<=n.keys():raise ValueError('invalid member '+oid)
            if len(ids)<4 or y['presentation']!='retain' or y['label']=='figuration_evidence':continue
            key=(x['motive'],art)
            if ids in json.loads(y['supported_members']) and all(n[i]['label']=='supported_melodic' for i in ids):donors[key].append((oid,x,m))
            targets.append((key,oid,x,m))
    evidence=defaultdict(set); transfers=[]
    for key,oid,x,m in targets:
        ids=m['note_ids'];new=[i for i in ids if n[i]['label']=='unclassified' and not int(n[i]['figuration_evidence']) and not int(n[i]['bass_evidence'])]
        if not new or any(n[i]['label'] not in pos|{'unclassified'} or int(n[i]['figuration_evidence']) or int(n[i]['bass_evidence']) for i in ids):continue
        candidates=[(d,dx,dm) for d,dx,dm in donors[key] if d!=oid and (int(dx['end'])<=int(x['start']) or int(x['end'])<=int(dx['start'])) and not set(ids).intersection(dm['note_ids'])]
        if not candidates:continue
        d,dx,dm=min(candidates,key=lambda v:(abs(int(v[1]['start'])-int(x['start'])),v[0],v[2]['part'],v[2]['note_ids']))
        tid=f'T{len(transfers)+1:06d}'; transfers.append(dict(transfer_id=tid,motive=x['motive'],donor=d,target=oid,donor_part=dm['part'],target_part=m['part'],donor_notes=json.dumps(dm['note_ids']),target_notes=json.dumps(ids),promoted_notes=json.dumps(new)))
        for i in new:evidence[i].add(tid)
    rows=[]
    for i,x in n.items():
        y=dict(x);y['prior_label']=x['label'];y['label']='possible_melodic' if i in evidence else x['label'];y['transfer_ids']=json.dumps(sorted(evidence.get(i,())));rows.append(y)
    return TransferEvidence(digest,rows,transfers)
