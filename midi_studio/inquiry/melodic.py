"""Read-only, snapshot-bound melodic inquiry adapter (not a protocol endpoint).
Measures here are one-based MIDI-derived measures, including initial silence.
Part IDs are raw track:zero-based-channel IDs. Public channel filters are 1-based.
"""
import json
import re
from collections import Counter
from contextlib import closing

PREFIX = 'melodic.compact.'
LIMITATION = 'Detector candidates, not verified themes or score measures; encoded repeats count.'

def encode(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(',', ':'))

# Fixed projections: never return unbounded membership arrays or whole snapshots.
FIELDS = {
    'motive': {'motive_id':'motive.id','notes':'motive.notes','intervals':'motive.intervals','rhythm':'motive.rhythm','ensemble_occurrences':'motive.ensemble_occurrences','instrumental_occurrences':'motive.instrumental_occurrences','rank':'priority.inspection_rank','supported_occurrences':'priority.supported_occurrences'},
    'occurrence': {'occurrence_id':'occurrence.id','motive_id':'occurrence.motive','parts':'occurrence.parts','label':'review.label','presentation':'review.presentation','doubled':'occurrence.doubled'},
    'variant': {'a':'a','b':'b','relationship':'relationship','interval_index':'interval_index','delta_semitones':'delta_semitones'},
    'passage': {'passage_id':'id','part':'part','supported_fragments':'supported_fragments'},
    'note': {'note_id':'source.id','part':'source.part','pitch':'source.pitch','start_tick':'source.start','end_tick':'source.end','label':'evidence.label','baseline':'evidence.baseline','refined':'evidence.refined','conflict':'evidence.conflict','bass':'evidence.bass_evidence','figuration':'evidence.figuration_evidence','prior_label':'evidence.prior_label','transfer_ids':'evidence.transfer_ids'},
}
ARRAYS = {'intervals','rhythm','parts','transfer_ids'}

def _part_labels(parts):
    """Track names are source labels, not verified instrument assignments."""
    names = {pid: ' '.join(meta['name'].split()) for pid, meta in parts.items()}
    counts = Counter(name.casefold() for name in names.values() if name)
    labels = {}
    for pid, meta in parts.items():
        name = names[pid]
        suffix = f"track {meta['track']}, ch {meta['channel'] + 1}"
        labels[pid] = (f"{name} ({suffix})" if counts[name.casefold()] > 1
                       else name or suffix)
    return labels


def _integer(n, low, high):
    if type(n) is not int or not low <= n <= high:
        raise ValueError('Invalid integer argument')
    return n

def validate_intervals(intervals):
    if type(intervals) is not list or not 1 <= len(intervals) <= 32 or any(type(n) is not int or not -127 <= n <= 127 for n in intervals):
        raise ValueError('Expected 1–32 signed semitone intervals')

class MelodicInquiry:
    def __init__(self, snapshot, *, source_id):
        self.snapshot = snapshot if snapshot is not None and snapshot.source_id == source_id else None
        self.source_id = source_id
        self.reason = 'missing' if snapshot is None else 'incompatible_source'

    def _base(self):
        if self.snapshot is None:
            return {'status':'unavailable','reason':self.reason,'source_id':self.source_id}
        return {'status':'ready','analysis_id':self.snapshot.analysis_id,'source_id':self.source_id,'measure_basis':'one-based MIDI measures including initial silence','limitations':LIMITATION}

    def overview(self):
        out = self._base()
        if self.snapshot is not None:
            m = self.snapshot.manifest()
            if m['source_sha256'] != self.source_id:
                raise ValueError('Inconsistent snapshot source')
            out.update(note_labels=m['labels'], counts={k.removeprefix(PREFIX):v for k,v in m['categories'].items()}, method_version=m['method_version'], projection_version=m['projection_version'])
        return out

    def _page(self, category, *, analysis_id=None, motive_id=None, first=None, last=None, channel=None, intervals=None, limit=8, offset=0, max_bytes=2400):
        _integer(limit,1,32); _integer(offset,0,1000000); _integer(max_bytes,512,6000)
        if (first is None) != (last is None): raise ValueError('Both measures required')
        if first is not None:
            _integer(first,1,1000000); _integer(last,first,min(first+63,1000000))
        if channel is not None: _integer(channel,1,16)
        if intervals is not None: validate_intervals(intervals)
        out = self._base()
        if self.snapshot is None: return out
        if category in ('occurrence','variant'):
            if analysis_id != self.snapshot.analysis_id: raise ValueError('Stale or missing analysis identity')
            if not isinstance(motive_id,str) or not re.fullmatch(r'M[0-9]{5,12}',motive_id): raise ValueError('Invalid motive ID')
        conditions = ['analysis_id=?','category=?']; args = [self.snapshot.analysis_id,PREFIX+category]
        if first is not None:
            conditions += ['measure_start IS NOT NULL','measure_end >= ?','measure_start <= ?']; args += [first,last]
        if channel is not None:
            conditions += ['channel=?']; args.append(channel-1)
        if intervals is not None:
            conditions += ["json(json_extract(payload_json,'$.motive.intervals'))=?"]; args.append(encode(intervals))
        if category == 'occurrence':
            conditions += ["json_extract(payload_json,'$.occurrence.motive')=?"]; args.append(motive_id)
        elif category == 'variant':
            conditions += ["(json_extract(payload_json,'$.a')=? OR json_extract(payload_json,'$.b')=?)"]; args += [motive_id,motive_id]
        where = ' AND '.join(conditions)
        cols = ['record_id','measure_start','measure_end'] + [f"json_extract(payload_json,'$.{path}') AS {name}" for name,path in FIELDS[category].items()]
        if category == 'passage': cols.append("json_array_length(json_extract(payload_json,'$.note_ids')) AS note_count")
        order = 'ordinal' if category not in ('motive','passage') else ('CAST(rank AS INTEGER), ordinal' if category=='motive' else 'note_count DESC, supported_fragments DESC, ordinal')
        with closing(self.snapshot._store._connect()) as db:
            db.execute('PRAGMA query_only=ON')
            if motive_id is not None:
                found = db.execute("SELECT 1 FROM evidence WHERE analysis_id=? AND category=? AND json_extract(payload_json,'$.motive.id')=? LIMIT 1",(self.snapshot.analysis_id,PREFIX+'motive',motive_id)).fetchone()
                if found is None:
                    out.update(status='unknown_motive', motive_id=motive_id)
                    return out
            total = db.execute('SELECT COUNT(*) FROM evidence WHERE '+where,args).fetchone()[0]
            rows = db.execute('SELECT '+','.join(cols)+' FROM evidence WHERE '+where+' ORDER BY '+order+' LIMIT ? OFFSET ?',(*args,limit,offset)).fetchall()
            labels = {}
            if rows and category in ('occurrence', 'passage', 'note'):
                source = db.execute("SELECT json_extract(payload_json,'$.parts') FROM evidence WHERE analysis_id=? AND category=? LIMIT 1", (self.snapshot.analysis_id, PREFIX+'source')).fetchone()
                if source is not None and source[0] is not None:
                    labels = _part_labels(json.loads(source[0]))
        out.update(total=total,offset=offset,examples=[],next_offset=None,blocked=False)
        if intervals is not None: out['intervals_filter'] = intervals
        if first is not None: out['scope'] = {'first':first,'last':last,'channel':channel}
        if motive_id is not None: out['motive_id'] = motive_id
        # Account for complete encoded response, not just rows. Never skip a blocked row.
        for raw in rows:
            row = dict(raw)
            for key in ARRAYS & row.keys():
                if row[key] is not None: row[key] = json.loads(row[key])
            if row.get('part') is not None:
                row['part_name'] = labels.get(row['part'], row['part'])
            if row.get('parts') is not None:
                row['part_names'] = [labels.get(pid, pid) for pid in row['parts']]
            out['examples'].append(row)
            out['next_offset'] = offset+len(out['examples']) if offset+len(out['examples']) < total else None
            if len(encode(out)) > max_bytes:
                out['examples'].pop(); out['blocked']=True; break
        out['next_offset'] = offset+len(out['examples']) if offset+len(out['examples']) < total else None
        if len(encode(out)) > max_bytes:
            # Metadata alone may exceed unusually small budgets; never return an oversized packet.
            raise ValueError('Evidence budget too small for response metadata')
        return out

    def list_motives(self, *, intervals=None, limit=8, offset=0, max_bytes=2400):
        return self._page('motive',intervals=intervals,limit=limit,offset=offset,max_bytes=max_bytes)

    def motive_occurrences(self, *, analysis_id, motive_id, first=None,last=None,limit=8,offset=0,max_bytes=2400):
        return self._page('occurrence',analysis_id=analysis_id,motive_id=motive_id,first=first,last=last,limit=limit,offset=offset,max_bytes=max_bytes)

    def motive_variants(self, *, analysis_id,motive_id,limit=8,offset=0,max_bytes=2400):
        return self._page('variant',analysis_id=analysis_id,motive_id=motive_id,limit=limit,offset=offset,max_bytes=max_bytes)

    def melodic_passages(self, *, first,last,limit=8,offset=0,max_bytes=2400):
        return self._page('passage',first=first,last=last,limit=limit,offset=offset,max_bytes=max_bytes)

    def examine_melodic_material(self, *, first,last,channel=None,limit=8,offset=0,max_bytes=2400):
        return self._page('note',first=first,last=last,channel=channel,limit=limit,offset=offset,max_bytes=max_bytes)
