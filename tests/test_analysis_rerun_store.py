import tempfile
import unittest
from pathlib import Path
from midi_studio.engine.evidence_store import (
    EvidenceStore, EvidenceRecord, SourceIdentity, AnalysisIdentity,
)


class AnalysisRerunStoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = EvidenceStore(Path(tmp.name) / 'analysis.sqlite3')
        self.source = SourceIdentity('a' * 64, 10)
        self.identity = AnalysisIdentity.create(self.source.source_id, 'theory', 'v1')
        self.old = [EvidenceRecord('overview', 'composition', {'notes': 10})]
        self.new = [EvidenceRecord('overview', 'composition', {'notes': 12})]
        self.store.publish(self.source, self.identity, self.old)

    def test_explicit_replacement(self):
        self.store.publish(self.source, self.identity, self.new, replace=True)
        self.assertEqual(list(self.store.iter_records(self.identity.analysis_id)), self.new)
        self.assertTrue(self.store.verify_snapshot(self.identity.analysis_id)['valid'])

    def test_failed_replacement_rolls_back(self):
        def broken():
            yield self.new[0]
            raise ValueError('Interrupted replacement')
        with self.assertRaises(ValueError):
            self.store.publish(self.source, self.identity, broken(), replace=True)
        self.assertEqual(list(self.store.iter_records(self.identity.analysis_id)), self.old)
        self.assertTrue(self.store.verify_snapshot(self.identity.analysis_id)['valid'])
