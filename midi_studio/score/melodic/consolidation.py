"""Extracted frozen ML05.5-consolidate.py algorithm; in-memory records."""
import json, statistics, math
from collections import defaultdict, Counter
from fractions import Fraction
from bisect import bisect_right
from .stage_models import ConsolidationEvidence

def js(x): return json.dumps(x,separators=(',',':'))
def cyclic(p):
    # Require two complete cycles, not merely an incidental three-note figure.
    return any(len(p)>=2*k and all(p[i]==p[i-k] for i in range(k,len(p))) for k in range(2,5))

def analyze_consolidation(source, presence, recurrence) -> ConsolidationEvidence:
    sm=source.summary; ppq=sm['ppq']; pm={'excluded_drums':presence.excluded_drums}
    if not sm['source_sha256']==presence.source_sha256==recurrence.source_sha256: raise ValueError('source mismatch')
    notes={r['id']:r for r in source.notes};frags={r['id']:r for r in presence.fragments};families={r['id']:r for r in recurrence.motives};occs=recurrence.occurrences
    membership={};by_path=defaultdict(list)
    for f in frags.values():
        ids=json.loads(f['note_ids']);assert len(ids)==int(f['notes'])
        for i in ids:
            assert i not in membership and notes[i]['part']==f['part'];membership[i]=f['id']
        by_path[f['path']].append(f)
    assert {r['note_id']:r['fragment'] for r in presence.note_membership}==membership
    assert len(membership)==len(notes)-pm['excluded_drums']
    # Detect cyclic figuration across artificial fragment boundaries, along existing paths.
    cyc=set()
    for fs in by_path.values():
        ids=[i for f in sorted(fs,key=lambda r:int(r['start'])) for i in json.loads(f['note_ids'])];ps=[int(notes[i]['pitch']) for i in ids];ts=[int(notes[i]['start']) for i in ids]
        for k in range(2,5):
            for j in range(len(ids)-3*k+1):
                q=ps[j:j+3*k];g=[b-a for a,b in zip(ts[j:j+3*k],ts[j+1:j+3*k])]
                if len(set(q))>1 and max(g)<=ppq and max(g)==min(g) and all(q[z]==q[z-k] for z in range(k,len(q))):cyc.update(ids[j:j+3*k])
    # Occurrence evidence: complementary melodic label and distinctive articulation.
    # Never merge variant families or promote a whole family from one good occurrence.
    rows=[];members_by_id={};strong_by_family=defaultdict(list);seen=set()
    for r in occs:
        oid=r['id'];assert oid not in seen;seen.add(oid);fam=families[r['motive']];members=json.loads(r['members']);members_by_id[oid]=members
        support=[];fig=[];onsets=json.loads(r['onsets']);iv=json.loads(fam['intervals'])
        for u in members:
            ids=u['note_ids'];assert all(i in membership and notes[i]['part']==u['part'] for i in ids);assert [int(notes[i]['start']) for i in ids]==onsets
            assert [int(notes[i]['pitch']) for i in ids]==u['pitches'];assert [b-a for a,b in zip(u['pitches'],u['pitches'][1:])]==iv
            isfig=sum(i in cyc for i in ids)*2>=len(ids) or all(frags[membership[i]]['label']=='figuration_candidate' for i in ids)
            melodic=sum(frags[membership[i]]['label']=='melodic_candidate' for i in ids)*2>=len(ids)
            art=u['articulation'];distinctive=(art[-1]=='long' and any(x=='short' for x in art[:-1])) or (len(set(onsets[j+1]-onsets[j] for j in range(len(onsets)-1)))>1 and len(set(iv))>1)
            if isfig:fig.append(ids)
            elif melodic and distinctive:support.append(ids)
        label='supported_motivic' if support else 'figuration_evidence' if len(fig)==len(members) else 'possible_motivic'
        row=dict(id=oid,motive=r['motive'],start=int(r['start']),end=int(r['end']),notes=int(fam['notes']),label=label,supported_members=js(support),figuration_members=js(fig),nested_in='[]',presentation='retain');rows.append(row)
        if support:strong_by_family[r['motive']].append(row)
    assert Counter(r['motive'] for r in rows)==Counter({k:int(v['ensemble_occurrences']) for k,v in families.items()})
    # Exact contiguous source-note containment; hide only when every member is covered
    # by longer occurrences of the same evidence class. Preserve all original rows.
    index=defaultdict(list)
    for r in rows:
        for u in members_by_id[r['id']]:
            ids=u['note_ids']
            for length in range(3,len(ids)):
                for j in range(len(ids)-length+1):index[(r['label'],tuple(ids[j:j+length]))].append(r['id'])
    for r in rows:
        hits=[set(index.get((r['label'],tuple(u['note_ids'])),[])) for u in members_by_id[r['id']]]
        # Common parent occurrence must account for all instrumental members.
        parents=set.intersection(*hits) if hits else set()
        if parents:r['nested_in']=js(sorted(parents));r['presentation']='nested'
    supported_notes={i for r in rows for ids in json.loads(r['supported_members']) for i in ids}
    frows=[];nrows=[];passages=[]
    for f in frags.values():
        ids=json.loads(f['note_ids']);fig=sum(i in cyc for i in ids);mot=sum(i in supported_notes for i in ids)
        flags=json.loads(f['flags']);base=f['label'];label='unclassified'
        if base=='figuration_candidate' or fig*2>=len(ids):label='figuration_evidence'
        elif base=='melodic_candidate' and (mot*2>=len(ids) or ('terminal_lengthening' in flags and float(f['onset_independence'])>=.5)):label='supported_melodic'
        elif base=='melodic_candidate' or mot:label='possible_melodic'
        frows.append(dict(id=f['id'],path=f['path'],part=f['part'],start=f['start'],end=f['end'],base_label=base,label=label,cyclic_notes=fig,motivic_notes=mot,note_ids=f['note_ids']))
        for i in ids:nrows.append(dict(note_id=i,fragment=f['id'],label=label,cyclic_evidence=int(i in cyc),supported_motivic=int(i in supported_notes)))
    fmap={r['id']:r for r in frows}
    # Join adjacent supported/possible fragments only on the same frozen path,
    # with short gap and modest pitch step. Do not cross explicit figuration.
    for path,fs in sorted(by_path.items(),key=lambda x:int(x[0])):
        group=[]
        def flush():
            if not group:return
            ids=[i for f in group for i in json.loads(f['note_ids'])];passages.append(dict(id=f'P{len(passages)+1:05d}',path=path,part=group[0]['part'],start=group[0]['start'],end=group[-1]['end'],fragments=js([f['id'] for f in group]),note_ids=js(ids),supported_fragments=sum(fmap[f['id']]['label']=='supported_melodic' for f in group)))
        for f in sorted(fs,key=lambda r:int(r['start'])):
            if fmap[f['id']]['label'] not in ('supported_melodic','possible_melodic'):
                flush();group=[];continue
            if group:
                prev=group[-1];gap=int(f['start'])-int(prev['end']);step=abs(json.loads(f['pitches'])[0]-json.loads(prev['pitches'])[-1])
                if not(0<=gap<=ppq/2 and step<=5 and 'terminal_lengthening' not in json.loads(prev['flags'])):flush();group=[]
            group.append(f)
        flush()
    # Rank for inspection, not calibrated probability or definitive themes.
    byfam=defaultdict(list)
    for r in rows:byfam[r['motive']].append(r)
    ranks=[]
    for k,f in families.items():
        rr=byfam[k];strong=strong_by_family[k];shown=[r for r in strong if r['presentation']=='retain'];starts=len({r['start'] for r in shown});ranks.append(dict(id=k,notes=f['notes'],intervals=f['intervals'],rhythm=f['rhythm'],all_occurrences=len(rr),supported_occurrences=len(strong),retained_supported_occurrences=len(shown),retained_supported_starts=starts,nested_occurrences=sum(r['presentation']=='nested' for r in rr)))
    ranks.sort(key=lambda r:(-r['retained_supported_starts'],-r['supported_occurrences'],-int(r['notes']),r['id']))
    for j,r in enumerate(ranks,1):r['inspection_rank']=j
    assert Counter(r['note_id'] for r in nrows)==Counter(membership.keys())
    # GM percussion has source identity but no pitched fragment membership.
    for i,n in notes.items():
        if source.parts[n['part']]['gm_drum_channel']:
            nrows.append(dict(note_id=i,fragment='',label='excluded_percussion',cyclic_evidence=0,supported_motivic=0))
    assert Counter(r['note_id'] for r in nrows)==Counter(notes.keys())
    probes={r['id'] for r in recurrence.opening_probe}
    return ConsolidationEvidence(sm['source_sha256'], rows, frows, nrows, passages, ranks, [r for r in rows if r['id'] in probes])
