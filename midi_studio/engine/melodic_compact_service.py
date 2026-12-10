"""Compact cache access. Open handles assume immutable published records."""
from dataclasses import dataclass
from hashlib import sha256
from .evidence_store import AnalysisIdentity, SourceIdentity, EvidenceStore
from .melodic_codec import METHOD_VERSION
from .melodic_compact import PROJECTION_VERSION, project_melodic
from .melodic_service import MelodicCacheIntegrityError
from ..score.melodic.pipeline import analyze_melodic

PREFIX = 'melodic.compact.'
CATEGORIES = frozenset('manifest source measure beat note fragment motive occurrence membership doubling part_summary passage variant selected_link alternative_link path transfer'.split())

def _budget(value):
    if type(value) is not int or not 1 <= value <= 1048576:
        raise ValueError('Invalid compact payload budget')

@dataclass(frozen=True)
class CompactSnapshot:
    analysis_id: str
    source_id: str
    cache_hit: bool
    _store: EvidenceStore

    def manifest(self):
        return self.record(PREFIX+'manifest').payload

    def query(self, category, *, measure_start=None, measure_end=None, channel=None,
              include_unlocated=False, limit=20, offset=0, max_payload_bytes=65536):
        if category not in CATEGORIES:
            raise ValueError('Unknown compact category')
        _budget(max_payload_bytes)
        return self._store.query(self.analysis_id, category=PREFIX+category,
            measure_start=measure_start, measure_end=measure_end, channel=channel,
            include_unlocated=include_unlocated, limit=limit, offset=offset,
            max_payload_bytes=max_payload_bytes)

    def record(self, record_id, *, max_payload_bytes=65536):
        if not isinstance(record_id,str) or not record_id.startswith(PREFIX):
            raise ValueError('Not a compact record identifier')
        _budget(max_payload_bytes)
        return self._store.record(self.analysis_id, record_id, max_payload_bytes=max_payload_bytes)

class CompactMelodicService:
    def __init__(self, store: EvidenceStore):
        self.store = store

    @staticmethod
    def identities(data: bytes, *, allow_reference_correction=False):
        if not isinstance(data, bytes) or type(allow_reference_correction) is not bool:
            raise TypeError('Expected immutable MIDI bytes and boolean correction option')
        source = SourceIdentity(sha256(data).hexdigest(), len(data))
        identity = AnalysisIdentity.create(source.source_id, 'melodic', METHOD_VERSION,
            {'projection': 'compact', 'projection_version': PROJECTION_VERSION,
             'allow_reference_correction': allow_reference_correction})
        return source, identity

    def _open(self, source, identity, hit):
        aid = identity.analysis_id
        try:
            check = self.store.verify_snapshot(aid)
            if not check or not check['valid']:
                raise ValueError('Snapshot checksum mismatch')
            record = self.store.record(aid, PREFIX+'manifest')
            if record is None or record.category != PREFIX+'manifest':
                raise ValueError('Missing compact manifest')
            m = record.payload
            if (m['projection_version'] != PROJECTION_VERSION or
                m['method_version'] != METHOD_VERSION or m['source_sha256'] != source.source_id or
                m['record_count'] + 1 != check['record_count'] or
                sum(m['categories'].values()) != m['record_count'] or
                any(not k.startswith(PREFIX) or k.removeprefix(PREFIX) not in CATEGORIES for k in m['categories'])):
                raise ValueError('Incompatible compact manifest')
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
            raise MelodicCacheIntegrityError(aid) from exc
        return CompactSnapshot(aid, source.source_id, hit, self.store)

    def lookup(self, data: bytes, *, allow_reference_correction=False):
        source, identity = self.identities(data, allow_reference_correction=allow_reference_correction)
        if self.store.analysis(identity.analysis_id) is None:
            return None
        return self._open(source, identity, True)

    def get_or_analyze(self, data: bytes, *, allow_reference_correction=False):
        source, identity = self.identities(data, allow_reference_correction=allow_reference_correction)
        cached = self.lookup(data, allow_reference_correction=allow_reference_correction)
        if cached is not None:
            return cached
        evidence = analyze_melodic(data, expected_sha256=source.source_id,
            allow_reference_correction=allow_reference_correction)
        records = project_melodic(evidence, source.source_id)
        published = self.store.publish(source, identity, records)
        del records, evidence
        return self._open(source, identity, not published)
