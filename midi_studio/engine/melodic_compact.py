"""Consumer projection; deliberately not a lossless research codec."""
from bisect import bisect_left, bisect_right
from fractions import Fraction
from collections import Counter
from .evidence_store import EvidenceRecord
from .melodic_codec import _validate, _digest, METHOD_VERSION

PROJECTION_VERSION = 1

def project_melodic(e, digest):
    _validate(e, digest)
    records = []
    measures = e.source.measures
    starts = [Fraction(m['start']) for m in measures]
    ends = [Fraction(m['end']) for m in measures]
    notes = {n['id']: n for n in e.source.notes}
    def extent(a,b):
        if a is None or b is None or not starts: return None,None
        i=bisect_right(ends,Fraction(a)); j=bisect_left(starts,Fraction(b))-1
        if i>j or i>=len(measures) or j<0: return None,None
        return measures[i]['midi_measure'],measures[j]['midi_measure']
    def add(category, payload, a=None,b=None,channel=None):
        cat='melodic.compact.'+category
        lo,hi=extent(a,b)
        records.append(EvidenceRecord(f'{cat}:{len(records)}',cat,payload,lo,hi,channel))
    def joined(left,right,key):
        index={r[key]:r for r in right}
        if len(index)!=len(right) or len(left)!=len(right) or {r[key] for r in left}!=set(index): raise ValueError('projection join mismatch: '+key)
        return [(r,index[r[key]]) for r in left]
    add('source',dict(summary=e.source.summary,parts=e.source.parts,program_changes=e.source.program_changes,pairing_diagnostics=e.source.pairing_diagnostics))
    for category,rows in [('measure',measures),('beat',e.source.beats)]:
        for r in rows:
            p={k:r[k] for k in ('midi_measure','musical_measure','start','end','beat','numerator','denominator','partial_measure') if k in r}
            add(category,p,r['start'],r['end'])
    final={r['note_id']:r for r in e.final.note_evidence}
    for n in e.source.notes: add('note',dict(source=n,evidence=final[n['id']]),n['start'],n['end'],n['channel'])
    for r,v in joined(e.presence.fragments,e.consolidation.fragment_review,'id'): add('fragment',dict(fragment=r,review=v),r['start'],r['end'])
    for r,v in joined(e.recurrence.motives,e.consolidation.motive_priority,'id'): add('motive',dict(motive=r,priority=v))
    for r,v in joined(e.recurrence.occurrences,e.consolidation.occurrence_review,'id'): add('occurrence',dict(occurrence=r,review=v),r['start'],r['end'])
    for category,rows in [('membership',e.presence.note_membership),('doubling',e.presence.doubling),('part_summary',e.presence.part_summary),('passage',e.consolidation.passages),('variant',e.recurrence.variants),('selected_link',e.refinement.links),('alternative_link',e.refinement.alternatives),('path',e.refinement.paths),('transfer',e.final.transfers)]:
        for r in rows:
            a,b=r.get('start'),r.get('end'); channel=None
            if category=='membership':
                n=notes[r['note_id']]; a,b,channel=n['start'],n['end'],n['channel']
            elif category in ('selected_link','alternative_link'):
                n,m=notes[r['from_id']],notes[r['to_id']]; a,b=n['start'],m['end']; channel=n['channel']
            add(category,r,a,b,channel)
    manifest=dict(projection_version=PROJECTION_VERSION,method_version=METHOD_VERSION,source_sha256=digest,measure_basis='one-based MIDI measure including initial silence',record_count=len(records),categories=dict(Counter(r.category for r in records)),labels=dict(Counter(r['label'] for r in e.final.note_evidence)),records_digest=_digest(records))
    return [EvidenceRecord('melodic.compact.manifest','melodic.compact.manifest',manifest),*records]

def verify_projection(records,digest):
    if not records or records[0].record_id!='melodic.compact.manifest': raise ValueError('missing compact manifest')
    m=records[0].payload; body=records[1:]
    if m['projection_version']!=PROJECTION_VERSION or m['method_version']!=METHOD_VERSION or m['source_sha256']!=digest or m['record_count']!=len(body) or m['records_digest']!=_digest(body) or m['categories']!=dict(Counter(r.category for r in body)): raise ValueError('compact integrity failure')
    if any(r.record_id!=f'{r.category}:{i}' for i,r in enumerate(body)): raise ValueError('compact record order failure')
    return m
