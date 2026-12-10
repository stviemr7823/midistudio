"""Explicit cache operations, independent of application lifecycle."""
from dataclasses import dataclass
from hashlib import sha256
from .evidence_store import AnalysisIdentity, SourceIdentity, EvidenceStore
from .melodic_codec import encode_melodic, decode_melodic, METHOD_VERSION, SCHEMA_VERSION
from ..score.melodic.pipeline import analyze_melodic, MelodicEvidence

@dataclass(frozen=True)
class MelodicSnapshot:
    analysis_id: str
    evidence: MelodicEvidence
    cache_hit: bool

class MelodicCacheIntegrityError(RuntimeError):
    pass

class MelodicService:
    def __init__(self, store: EvidenceStore):
        self.store = store

    @staticmethod
    def identities(data: bytes, *, allow_reference_correction=False):
        if not isinstance(data, bytes) or type(allow_reference_correction) is not bool:
            raise TypeError('Expected immutable MIDI bytes and boolean correction option')
        source = SourceIdentity(sha256(data).hexdigest(), len(data))
        identity = AnalysisIdentity.create(source.source_id, 'melodic', METHOD_VERSION,
            {'codec_schema': SCHEMA_VERSION, 'allow_reference_correction': allow_reference_correction})
        return source, identity

    def lookup(self, data: bytes, *, allow_reference_correction=False):
        source, identity = self.identities(data, allow_reference_correction=allow_reference_correction)
        aid = identity.analysis_id
        if self.store.analysis(aid) is None:
            return None
        try:
            check = self.store.verify_snapshot(aid)
            if not check or not check['valid']:
                raise ValueError('Snapshot checksum mismatch')
            evidence = decode_melodic(self.store.iter_records(aid), source.source_id)
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise MelodicCacheIntegrityError(aid) from exc
        return MelodicSnapshot(aid, evidence, True)

    def get_or_analyze(self, data: bytes, *, allow_reference_correction=False):
        source, identity = self.identities(data, allow_reference_correction=allow_reference_correction)
        cached = self.lookup(data, allow_reference_correction=allow_reference_correction)
        if cached is not None:
            return cached
        evidence = analyze_melodic(data, expected_sha256=source.source_id,
            allow_reference_correction=allow_reference_correction)
        self.store.publish(source, identity, encode_melodic(evidence, source.source_id))
        return MelodicSnapshot(identity.analysis_id, evidence, False)
