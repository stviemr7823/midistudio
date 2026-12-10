"""Immutable display projection from an already verified compact snapshot.
No matching to legacy notes, detector invocation or writes. Channels are zero-based.
"""
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
import json

@dataclass(frozen=True, slots=True)
class DisplayNote:
    note_id: str
    track: int
    channel: int
    pitch: int
    velocity: int
    start_tick: int
    end_tick: int
    label: str
    supported_motivic: bool
    conflict: bool

    @property
    def geometry_key(self):
        return (self.channel, self.pitch, self.start_tick, self.end_tick, self.velocity)

@dataclass(frozen=True, slots=True)
class DisplayLink:
    from_id: str
    to_id: str

@dataclass(frozen=True, slots=True)
class NoteProjection:
    source_id: str
    analysis_id: str
    notes: tuple[DisplayNote, ...]
    links: tuple[DisplayLink, ...] = ()


def load_note_projection(snapshot):
    """One cursor over manifest and note records; immutable snapshot contract.

    None means unavailable; an empty projection means successful empty evidence.
    Caller must enforce current revision at delivery time.
    """
    if snapshot is None:
        return None
    notes = []
    links = []
    manifest = None
    ids = set()
    with closing(snapshot._store._connect()) as db:
        db.execute('PRAGMA query_only=ON')
        for row in db.execute('''SELECT category,payload_json FROM evidence
                WHERE analysis_id=? AND category IN (?,?,?) ORDER BY ordinal''',
                (snapshot.analysis_id, 'melodic.compact.manifest', 'melodic.compact.note', 'melodic.compact.selected_link')):
            payload = json.loads(row['payload_json'])
            if row['category'] == 'melodic.compact.manifest':
                if manifest is not None:
                    raise ValueError('Duplicate manifest')
                manifest = payload
                continue
            if row['category'] == 'melodic.compact.selected_link':
                links.append(DisplayLink(payload['from_id'], payload['to_id']))
                continue
            n, e = payload['source'], payload['evidence']
            if n['id'] != e['note_id'] or n['id'] in ids:
                raise ValueError('Invalid note identity')
            ids.add(n['id'])
            note = DisplayNote(n['id'], n['track'], n['channel'], n['pitch'], n['velocity'],
                               n['start'], n['end'], e['label'], bool(e['supported_motivic']), bool(e['conflict']))
            if not 0 <= note.channel <= 15 or not 0 <= note.pitch <= 127 or note.end_tick <= note.start_tick:
                raise ValueError('Invalid note geometry')
            notes.append(note)
    if (manifest is None or manifest['source_sha256'] != snapshot.source_id
            or len(notes) != manifest['categories'].get('melodic.compact.note', 0)
            or Counter(n.label for n in notes) != manifest['labels']):
        raise ValueError('Incompatible note projection')
    if any(a.start_tick > b.start_tick for a,b in zip(notes, notes[1:])):
        raise ValueError('Unordered source notes')
    by_id = {n.note_id: n for n in notes}
    if len(links) != manifest['categories'].get('melodic.compact.selected_link', 0) or len(set(links)) != len(links):
        raise ValueError('Invalid selected link inventory')
    for link in links:
        a, b = by_id.get(link.from_id), by_id.get(link.to_id)
        if a is None or b is None or a.start_tick >= b.start_tick or (a.track, a.channel) != (b.track, b.channel):
            raise ValueError('Invalid selected link endpoints')
    return NoteProjection(snapshot.source_id, snapshot.analysis_id, tuple(notes), tuple(links))
