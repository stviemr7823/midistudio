"""Bounded, read-only observations of an accepted compact melodic snapshot.

Counts are global manifest counts; examples are bounded, not a census.
No detector execution, provider calls or full snapshot reconstruction.
"""
from __future__ import annotations

import json
from contextlib import closing

SUMMARY_VERSION = 3
PREFIX = 'melodic.compact.'
# Limits bound returned payloads; ranked SQL may scan category metadata.
LIMITS = {'motive': 8, 'occurrence': 8, 'passage': 12,
          'part_summary': 32, 'doubling': 8, 'variant': 8,
          'transfer': 8, 'note': 32}
PAGE_BYTES = 131072


def _ranked_page(snapshot, category, *, limit, max_payload_bytes, motive_ids=()):
    """SQL selects metadata only; bounded payload retrieval follows.

    Read-only connection; no schema changes. Ranking can scan the category.
    """
    args = [snapshot.analysis_id, PREFIX + category]
    if category == 'motive':
        sql = """SELECT record_id, LENGTH(CAST(payload_json AS BLOB)) AS payload_bytes
                 FROM evidence WHERE analysis_id=? AND category=?
                 ORDER BY CAST(json_extract(payload_json,'$.priority.inspection_rank') AS INTEGER),
                          json_extract(payload_json,'$.motive.id'), ordinal LIMIT ?"""
    elif category == 'passage':
        sql = """SELECT record_id, LENGTH(CAST(payload_json AS BLOB)) AS payload_bytes
                 FROM evidence WHERE analysis_id=? AND category=?
                 ORDER BY json_array_length(json_extract(payload_json,'$.note_ids')) DESC,
                          CAST(json_extract(payload_json,'$.supported_fragments') AS INTEGER) DESC,
                          ordinal LIMIT ?"""
    elif category == 'occurrence':
        if not motive_ids:
            return dict(analysis_id=snapshot.analysis_id, records=[], payload_bytes=0,
                        blocked_record=None, next_offset=None, matching_total=0)
        marks = ','.join('?' for _ in motive_ids)
        # Round-robin chronological examples, one per motive before any second example.
        order = 'CASE motive_id ' + ' '.join('WHEN ? THEN '+str(i) for i in range(len(motive_ids))) + ' END'
        sql = f"""WITH candidates AS (
            SELECT record_id, ordinal, measure_start, measure_end,
                LENGTH(CAST(payload_json AS BLOB)) AS payload_bytes,
                json_extract(payload_json,'$.occurrence.motive') AS motive_id
            FROM evidence WHERE analysis_id=? AND category=?
                AND json_extract(payload_json,'$.occurrence.motive') IN ({marks})
        ), ranked AS (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY motive_id ORDER BY
                measure_start IS NULL, measure_start, measure_end, ordinal) AS seq,
                COUNT(*) OVER () AS matching_total FROM candidates
        ) SELECT record_id,payload_bytes,matching_total FROM ranked
          ORDER BY seq, {order}, ordinal LIMIT ?"""
        args.extend(motive_ids); args.extend(motive_ids)
    else:
        raise ValueError('Unsupported ranked category')
    with closing(snapshot._store._connect()) as db:
        db.execute('PRAGMA query_only=ON')
        rows = db.execute(sql, (*args, limit+1)).fetchall()
    matching_total = (rows[0]['matching_total'] if rows else 0) if category == 'occurrence' else None
    records = []; used = 0; blocked = None
    for row in rows[:limit]:
        size = row['payload_bytes']
        if used + size > max_payload_bytes:
            blocked = dict(row); break
        record = snapshot.record(row['record_id'], max_payload_bytes=max_payload_bytes-used)
        if record is None or record.category != PREFIX+category:
            raise ValueError('Ranked evidence disappeared or changed')
        records.append(record); used += size
    return dict(analysis_id=snapshot.analysis_id, records=records, payload_bytes=used,
                blocked_record=blocked, next_offset=len(records) if blocked or len(rows)>limit else None,
                matching_total=matching_total)


def _example(record, payload):
    return dict(record_id=record.record_id, midi_measure_start=record.measure_start,
                midi_measure_end=record.measure_end, **payload)


def summarize_melodic(snapshot):
    """Return JSON-compatible observations; None denotes unavailable evidence.

    Caller must supply the current accepted snapshot. This function does not
    determine document currency. Call off the GUI thread.
    """
    if snapshot is None:
        return None
    manifest = snapshot.manifest()
    labels = dict(manifest['labels'])
    counts = {k.removeprefix(PREFIX): v for k, v in manifest['categories'].items()}
    if manifest['source_sha256'] != snapshot.source_id or sum(labels.values()) != counts.get('note', 0):
        raise ValueError('Inconsistent melodic summary manifest')
    pages = {}; coverage = {}
    for category, limit in LIMITS.items():
        if category in ('motive', 'passage'):
            page = _ranked_page(snapshot, category, limit=limit, max_payload_bytes=PAGE_BYTES)
        elif category == 'occurrence':
            ids = tuple(r.payload['motive']['id'] for r in pages['motive'])
            page = _ranked_page(snapshot, category, limit=limit, max_payload_bytes=PAGE_BYTES, motive_ids=ids)
        else:
            page = snapshot.query(category, limit=limit, max_payload_bytes=PAGE_BYTES)
        records = page['records']; total = counts.get(category, 0)
        if len(records) > total or page['analysis_id'] != snapshot.analysis_id:
            raise ValueError('Inconsistent melodic summary query')
        pages[category] = records
        coverage[category] = dict(total=total, inspected=len(records),
            complete=len(records) == total and page['blocked_record'] is None and page['next_offset'] is None,
            blocked=page['blocked_record'] is not None, payload_bytes=page['payload_bytes'])
        if category == 'occurrence':
            coverage[category]['matching_total'] = page['matching_total']
            coverage[category]['matching_complete'] = len(records) == page['matching_total'] and page['next_offset'] is None
    motives = []
    for record in pages['motive']:
        m = record.payload['motive']; p = record.payload['priority']
        motives.append(_example(record, dict(motive_id=m['id'], notes=m['notes'],
            intervals_semitones=json.loads(m['intervals']), onset_gap_ratio=json.loads(m['rhythm']),
            ensemble_occurrences=m['ensemble_occurrences'], instrumental_occurrences=m['instrumental_occurrences'],
            distinct_starts=m['distinct_starts'], doubled_occurrences=m['doubled_occurrences'],
            supported_occurrences=p['supported_occurrences'], retained_supported_starts=p['retained_supported_starts'],
            nested_occurrences=p['nested_occurrences'], inspection_rank=p['inspection_rank'])))
    motives.sort(key=lambda m: (m['inspection_rank'], m['motive_id']))
    occurrences = []
    for record in pages['occurrence']:
        o = record.payload['occurrence']; r = record.payload['review']
        occurrences.append(_example(record, dict(occurrence_id=o['id'], motive_id=o['motive'],
            parts=json.loads(o['parts']), label=r['label'], presentation=r['presentation'],
            doubled=bool(o['doubled']))))
    passages = [_example(r, dict(passage_id=r.payload['id'], part=r.payload['part'],
                    note_count=len(json.loads(r.payload['note_ids'])),
                    supported_fragments=r.payload['supported_fragments'])) for r in pages['passage']]
    conflicts = []
    for r in pages['note']:
        e = r.payload['evidence']; n = r.payload['source']
        if e['conflict']:
            conflicts.append(_example(r, dict(note_id=e['note_id'], part=n['part'], label=e['label'],
                baseline=e['baseline'], refined=e['refined'], bass_evidence=bool(e['bass_evidence']),
                figuration_evidence=bool(e['figuration_evidence']))))
    def selected(category, keys, decode=()):
        return [_example(r, {k: json.loads(r.payload[k]) if k in decode else r.payload[k]
                             for k in keys}) for r in pages[category]]
    return dict(summary_version=SUMMARY_VERSION, analysis_id=snapshot.analysis_id,
        source_id=snapshot.source_id, method_version=manifest['method_version'],
        projection_version=manifest['projection_version'], measure_basis=manifest['measure_basis'],
        note_labels=labels, note_count=sum(labels.values()),
        supported_notes=labels.get('supported_melodic', 0), possible_notes=labels.get('possible_melodic', 0),
        category_counts=counts, coverage=coverage, motives=motives[:8], occurrences=occurrences[:8],
        passages=passages[:8], part_presence=selected('part_summary', ('part','name','melodic_candidate','figuration_candidate','uncertain','repeated_pitch','insufficient')),
        doubling=selected('doubling', ('id','parts','count'), ('parts',)),
        variants=selected('variant', ('a','b','relationship','interval_index','delta_semitones')),
        transfers=selected('transfer', ('transfer_id','motive','donor','target','donor_part','target_part')),
        conflict_examples=conflicts, limitations=[
            'Classification totals are detector outputs, not verified melodic accuracy.',
            'Motives are globally ordered by stored inspection rank; payload retrieval is bounded. Passages are globally ranked by note count, then supported fragments. Other categories may be sampled prefixes.',
            'Occurrence examples are drawn from selected motives in round-robin chronological order; passage examples are independent.',
            'Part presence counts are upstream fragment labels, not final note classifications.',
            'Conflicts are sampled from the opening note prefix; absence does not establish absence of conflict.',
            'Exact recurrence does not establish thematic significance; encoded repeats are not formal counts.',
            'Measures are MIDI-derived, not verified printed-score measures.'])
