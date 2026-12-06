"""Persistent musical preparation: real SQLite, simulated analytical input."""
import hashlib
import importlib.util
from pathlib import Path
import sys
import sqlite3
from contextlib import closing
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from midi_studio.engine import theory_pipeline as p
from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine.theory_report import recover_report_evidence
from midi_studio.score import instrument_profiles


class MusicalPreparationStoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / 'fixture.mid'
        self.path.write_bytes(b'fixture identity')
        profile = self.root / 'profiles.json'
        profile.write_text('{}')
        self.db = self.root / 'evidence.sqlite3'
        self.store = EvidenceStore(self.db)
        self.digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.preparation = {'briefing': {'format':'musical-briefing-v2', 'source':{'midi_sha256':self.digest}},
                            'summary':'Musical summary', 'evidence':{'motivic':{}, 'harmonic':{}, 'observations':{}}}
        self.evidence = {'format':'fixture','source':{'midi_sha256':self.digest}, 'chronology':{},
                         'global_tonality':{}, 'melodic_coverage':{}, 'limitations':[], 'extraction_errors':[],
                         'channels':{}, 'measure_evidence':[], 'tonal_windows':[], 'recurrence':{'selected_patterns':[]},
                         'additional_theory':{'harmonic_passages':[], 'rhythmic_passages':[], 'structural_boundaries':[], 'playability':{'findings':[]}}}
        for patcher in (
            patch.dict(sys.modules, {'music21':SimpleNamespace(__version__='test')}),
            patch.object(instrument_profiles, '_BUNDLED_PROFILES_PATH', profile),
            patch.object(p, 'render_theory_report', return_value='Detail'),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def analyze(self, path, *, include_briefing=False):
        return {**self.evidence, **({'musical_preparation':self.preparation} if include_briefing else {})}

    def test_restart_roundtrip_and_reuse(self):
        with patch.object(p, 'analyze_theory', side_effect=self.analyze) as analyze:
            aid, reused = p.publish_theory(self.store, self.path, include_briefing=True)
            self.assertFalse(reused)
            reopened = EvidenceStore(self.db)
            self.assertEqual(p.publish_theory(reopened, self.path, include_briefing=True), (aid,True))
            analyze.assert_called_once_with(self.path, include_briefing=True)
        recovered = recover_report_evidence(reopened.iter_records(aid))
        self.assertEqual(recovered['musical_preparation'], self.preparation)
        self.assertTrue(reopened.verify_snapshot(aid)['valid'])
        self.assertEqual(reopened.record(aid,'theory-report').payload['text'],'Detail')

    def test_legacy_identity_preserved(self):
        with patch.object(p,'analyze_theory',side_effect=self.analyze) as analyze:
            legacy, _ = p.publish_theory(self.store,self.path)
            enhanced, _ = p.publish_theory(self.store,self.path,include_briefing=True)
            self.assertNotEqual(legacy,enhanced)
            self.assertEqual(p.publish_theory(self.store,self.path),(legacy,True))
            self.assertEqual(analyze.call_count,2)
        self.assertNotIn('musical_preparation',recover_report_evidence(self.store.iter_records(legacy)))
        self.assertTrue(self.store.verify_snapshot(legacy)['valid'])
        self.assertTrue(self.store.verify_snapshot(enhanced)['valid'])

    def test_force_replaces_preparation(self):
        with patch.object(p,'analyze_theory',side_effect=self.analyze) as analyze:
            aid,_=p.publish_theory(self.store,self.path,include_briefing=True)
            self.preparation['summary']='Updated summary'
            self.assertEqual(p.publish_theory(self.store,self.path,include_briefing=True,force=True),(aid,False))
            self.assertEqual(analyze.call_count,2)
        self.assertEqual(self.store.record(aid,'musical-preparation').payload['summary'],'Updated summary')
        self.assertTrue(self.store.verify_snapshot(aid)['valid'])

    def test_incompatible_force_preserves_snapshot(self):
        with patch.object(p,'analyze_theory',side_effect=self.analyze):
            aid,_=p.publish_theory(self.store,self.path,include_briefing=True)
            self.preparation['briefing']['format']='obsolete'
            with self.assertRaises(ValueError):
                p.publish_theory(self.store,self.path,include_briefing=True,force=True)
        self.assertEqual(self.store.record(aid,'musical-preparation').payload['briefing']['format'],'musical-briefing-v2')
        self.assertTrue(self.store.verify_snapshot(aid)['valid'])

    def test_wrong_specimen_rejected(self):
        self.preparation['briefing']['source']['midi_sha256']='b'*64
        with patch.object(p,'analyze_theory',side_effect=self.analyze):
            with self.assertRaises(ValueError):
                p.publish_theory(self.store,self.path,include_briefing=True)

    def test_preparation_version_change_preserves_old_snapshot(self):
        with patch.object(p, 'analyze_theory', side_effect=self.analyze) as analyze:
            old, _ = p.publish_theory(self.store, self.path, include_briefing=True)
            with patch.object(p, 'MUSICAL_PREPARATION_VERSION', 'future-version'):
                new, reused = p.publish_theory(self.store, self.path, include_briefing=True)
                self.assertFalse(reused)
                self.assertNotEqual(old, new)
                self.assertEqual(p.publish_theory(self.store, self.path, include_briefing=True), (new, True))
            self.assertEqual(analyze.call_count, 2)
        self.assertTrue(self.store.verify_snapshot(old)['valid'])
        self.assertTrue(self.store.verify_snapshot(new)['valid'])

    def test_changed_source_bytes_require_fresh_preparation(self):
        with patch.object(p, 'analyze_theory', side_effect=self.analyze) as analyze:
            old, _ = p.publish_theory(self.store, self.path, include_briefing=True)
            self.path.write_bytes(b'changed fixture identity')
            digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
            self.evidence['source']['midi_sha256'] = digest
            self.preparation['briefing']['source']['midi_sha256'] = digest
            new, reused = p.publish_theory(self.store, self.path, include_briefing=True)
            self.assertFalse(reused)
            self.assertNotEqual(old, new)
            self.assertEqual(analyze.call_count, 2)
        self.assertTrue(self.store.verify_snapshot(old)['valid'])
        self.assertTrue(self.store.verify_snapshot(new)['valid'])

    def test_profile_change_requires_fresh_preparation(self):
        with patch.object(p, 'analyze_theory', side_effect=self.analyze) as analyze:
            old, _ = p.publish_theory(self.store, self.path, include_briefing=True)
            instrument_profiles._BUNDLED_PROFILES_PATH.write_text('{"changed":true}')
            new, reused = p.publish_theory(self.store, self.path, include_briefing=True)
            self.assertFalse(reused)
            self.assertNotEqual(old, new)
            self.assertEqual(analyze.call_count, 2)
        self.assertTrue(self.store.verify_snapshot(old)['valid'])
        self.assertTrue(self.store.verify_snapshot(new)['valid'])

    def test_missing_cached_preparation_requires_explicit_reanalysis(self):
        with patch.object(p, 'analyze_theory', side_effect=self.analyze) as analyze:
            aid, _ = p.publish_theory(self.store, self.path, include_briefing=True)
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute("DELETE FROM evidence WHERE analysis_id=? AND record_id=?",
                           (aid, 'musical-preparation'))
            with self.assertRaisesRegex(ValueError, 'explicit reanalysis'):
                p.publish_theory(self.store, self.path, include_briefing=True)
            self.assertEqual(analyze.call_count, 1)
            self.assertEqual(p.publish_theory(self.store, self.path, include_briefing=True, force=True), (aid, False))
            self.assertEqual(analyze.call_count, 2)
        self.assertTrue(self.store.verify_snapshot(aid)['valid'])

    def test_incompatible_cached_preparation_requires_explicit_reanalysis(self):
        with patch.object(p, 'analyze_theory', side_effect=self.analyze) as analyze:
            aid, _ = p.publish_theory(self.store, self.path, include_briefing=True)
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute("UPDATE evidence SET payload_json=? WHERE analysis_id=? AND record_id=?",
                           ('{}', aid, 'musical-preparation'))
            with self.assertRaisesRegex(ValueError, 'explicit reanalysis'):
                p.publish_theory(self.store, self.path, include_briefing=True)
            self.assertEqual(analyze.call_count, 1)
            self.assertEqual(self.store.record(aid, 'musical-preparation').payload, {})


class RealMusicalPreparationStoreTests(unittest.TestCase):
    def test_real_midi_roundtrip(self):
        if not importlib.util.find_spec('music21') or not instrument_profiles._BUNDLED_PROFILES_PATH.is_file():
            self.skipTest('Full production resources unavailable')
        from test_theory_report import make_fixture
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'fixture.mid'
            make_fixture(path)
            db=Path(tmp)/'evidence.sqlite3'
            store=EvidenceStore(db)
            with patch.object(p,'analyze_theory',wraps=p.analyze_theory) as analyze:
                aid,hit=p.publish_theory(store,path,include_briefing=True)
                self.assertFalse(hit)
                reopened=EvidenceStore(db)
                self.assertEqual(p.publish_theory(reopened,path,include_briefing=True),(aid,True))
                analyze.assert_called_once_with(path,include_briefing=True)
            e=recover_report_evidence(reopened.iter_records(aid))
            self.assertEqual(e['musical_preparation'],reopened.record(aid,'musical-preparation',max_payload_bytes=8*1024*1024).payload)
            self.assertTrue(reopened.verify_snapshot(aid)['valid'])
            self.assertTrue(p.valid_musical_preparation(e['musical_preparation'],e['source']['midi_sha256']))
