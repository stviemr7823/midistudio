"""Versioned lossless evidence records. No database access or analysis on decode."""
from dataclasses import fields
from collections import Counter
import json
from .evidence_store import EvidenceRecord, canonical_json, digest_json, require_digest
from ..score.melodic.pipeline import (MelodicEvidence, SourceEvidence, PresenceEvidence,
    RecurrenceEvidence, ConsolidationEvidence, TextureEvidence, RefinementEvidence,
    UnionEvidence, TransferEvidence)

SCHEMA_VERSION = 1
METHOD_VERSION = 'ml06.5-ml07.1f.1'
STAGES = dict(source=SourceEvidence, presence=PresenceEvidence, recurrence=RecurrenceEvidence,
    consolidation=ConsolidationEvidence, texture=TextureEvidence, refinement=RefinementEvidence,
    union=UnionEvidence, final=TransferEvidence)

def _validate(e, digest):
    require_digest(digest, 'melodic source digest')
    if e.source.summary['source_sha256'] != digest or any(getattr(e,s).source_sha256 != digest for s in STAGES if s != 'source'):
        raise ValueError('melodic source mismatch')
    ids = [n['id'] for n in e.source.notes]
    if len(set(ids)) != len(ids) or e.source.summary['notes'] != len(ids):
        raise ValueError('source inventory mismatch')
    for s in ('consolidation','texture','refinement','union','final'):
        a = [n['note_id'] for n in getattr(e,s).note_evidence]
        if len(a) != len(ids) or set(a) != set(ids):
            raise ValueError('note inventory mismatch: '+s)

def encode_melodic(e: MelodicEvidence, source_sha256: str) -> list[EvidenceRecord]:
    _validate(e, source_sha256)
    records = []; layout = {}
    channels = {n['id']:n['channel'] for n in e.source.notes}
    for s, cls in STAGES.items():
        stage = getattr(e,s); layout[s] = {}
        for f in fields(cls):
            value = getattr(stage,f.name); category = 'melodic.'+s+'.'+f.name
            is_rows = isinstance(value,list)
            rows = value if is_rows else [value]
            layout[s][f.name] = {'rows':is_rows,'count':len(rows)}
            for i,row in enumerate(rows):
                payload = json.loads(canonical_json(row))
                if payload != row: raise ValueError('non-lossless JSON value: '+category)
                channel = None
                if s == 'source' and f.name == 'notes': channel = row['channel']
                elif f.name == 'note_evidence': channel = channels[row['note_id']]
                records.append(EvidenceRecord(f'{category}:{i}',category,payload,channel=channel))
    manifest = dict(schema_version=SCHEMA_VERSION,method_version=METHOD_VERSION,source_sha256=source_sha256,layout=layout,
        record_count=len(records), labels=dict(Counter(r['label'] for r in e.final.note_evidence)),
        records_digest=_digest(records))
    return [EvidenceRecord('melodic.manifest','melodic.manifest',manifest),*records]

def _digest(records):
    return digest_json([[r.record_id,r.category,r.payload,r.measure_start,r.measure_end,r.channel] for r in records])

def decode_melodic(records, source_sha256: str) -> MelodicEvidence:
    records = list(records)
    if not records or records[0].record_id != 'melodic.manifest': raise ValueError('missing melodic manifest')
    m=records[0].payload
    if m.get('schema_version') != SCHEMA_VERSION or m.get('method_version') != METHOD_VERSION or m.get('source_sha256') != source_sha256:
        raise ValueError('incompatible melodic manifest')
    if m['record_count'] != len(records)-1 or m['records_digest'] != _digest(records[1:]): raise ValueError('melodic record integrity failure')
    i=1; stages={}
    for s,cls in STAGES.items():
        values={}
        for f in fields(cls):
            cat='melodic.'+s+'.'+f.name; spec=m['layout'][s][f.name]; count=spec['count']
            if type(count) is not int or count<0 or i+count>len(records) or type(spec['rows']) is not bool or (not spec['rows'] and count!=1): raise ValueError('invalid melodic layout')
            rows=records[i:i+count]; i+=count
            if any(r.record_id != f'{cat}:{j}' or r.category != cat for j,r in enumerate(rows)): raise ValueError('melodic record order mismatch')
            values[f.name]=[r.payload for r in rows] if spec['rows'] else rows[0].payload
        stages[s]=cls(**values)
    e=MelodicEvidence(**stages)
    if i!=len(records) or encode_melodic(e,source_sha256)!=records: raise ValueError('melodic schema mismatch')
    return e
