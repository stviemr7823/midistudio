import json
from contextlib import closing
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from midi_studio.engine.evidence_store import EvidenceStore
from midi_studio.engine import melodic_compact_service as service_module
from midi_studio.engine import melodic_summary as summary_module
from midi_studio.engine.melodic_summary import summarize_melodic, LIMITS, PAGE_BYTES
from test_melodic_service_ml072b2 import midi


class SummaryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = EvidenceStore(Path(temp.name) / 'test.sqlite3')
        self.service = service_module.CompactMelodicService(self.store)

    def check(self, data, correction=False):
        snap = self.service.get_or_analyze(data, allow_reference_correction=correction)
        manifest = snap.manifest()
        calls = []
        query = type(snap).query
        def bounded(obj, category, **kw):
            calls.append(category)
            self.assertEqual(kw['limit'], LIMITS[category])
            self.assertEqual(kw['max_payload_bytes'], PAGE_BYTES)
            return query(obj, category, **kw)
        ranked = summary_module._ranked_page
        def bounded_ranked(obj, category, **kw):
            calls.append(category)
            self.assertEqual(kw['limit'], LIMITS[category])
            self.assertEqual(kw['max_payload_bytes'], PAGE_BYTES)
            return ranked(obj, category, **kw)
        with patch.object(summary_module, '_ranked_page', bounded_ranked), \
             patch.object(type(snap), 'query', bounded), \
             patch.object(service_module, 'analyze_melodic', side_effect=AssertionError('detector')), \
             patch.object(EvidenceStore, 'publish', side_effect=AssertionError('write')), \
             patch.object(EvidenceStore, 'iter_records', side_effect=AssertionError('full scan')), \
             patch.object(EvidenceStore, 'verify_snapshot', side_effect=AssertionError('reverification')):
            result = summarize_melodic(snap)
            self.assertEqual(calls, list(LIMITS))
            self.assertEqual(result, summarize_melodic(snap))
        self.assertEqual(result['note_labels'], manifest['labels'])
        self.assertEqual(result['source_id'], snap.source_id)
        self.assertEqual(result['analysis_id'], snap.analysis_id)
        self.assertEqual(result['note_count'], sum(manifest['labels'].values()))
        self.assertEqual(result['possible_notes'], manifest['labels'].get('possible_melodic', 0))
        for category, coverage in result['coverage'].items():
            self.assertLessEqual(coverage['inspected'], LIMITS[category])
            self.assertLessEqual(coverage['payload_bytes'], PAGE_BYTES)
            self.assertEqual(coverage['total'], manifest['categories'].get('melodic.compact.'+category, 0))
        for m in result['motives']:
            record = snap.record(m['record_id']).payload
            self.assertEqual(m['intervals_semitones'], json.loads(record['motive']['intervals']))
            self.assertEqual(m['ensemble_occurrences'], record['motive']['ensemble_occurrences'])
            self.assertEqual(m['instrumental_occurrences'], record['motive']['instrumental_occurrences'])
        self.assertEqual([m['inspection_rank'] for m in result['motives']],
                         list(range(1, min(8, result['category_counts'].get('motive', 0))+1)))
        ids = {m['motive_id'] for m in result['motives']}
        self.assertEqual({o['motive_id'] for o in result['occurrences']}, ids)
        self.assertTrue(all(o['motive_id'] == snap.record(o['record_id']).payload['occurrence']['motive'] for o in result['occurrences']))
        # Independent test-only full category read to verify global selection.
        with closing(self.store._connect()) as db:
            rows = db.execute("SELECT payload_json FROM evidence WHERE analysis_id=? AND category=?",
                              (snap.analysis_id, 'melodic.compact.passage')).fetchall()
        scores = sorted(((len(json.loads(p['note_ids'])), int(p['supported_fragments']))
                         for p in (json.loads(row[0]) for row in rows)), reverse=True)
        actual = [(p['note_count'], int(p['supported_fragments'])) for p in result['passages']]
        self.assertEqual(actual, scores[:len(actual)])
        if scores and not result['coverage']['passage']['blocked']:
            self.assertEqual(len(actual), min(8, len(scores)))
        json.dumps(result, allow_nan=False)
        return result

    def test_unavailable(self):
        self.assertIsNone(summarize_melodic(None))

    def test_synthetic(self):
        s = self.check(midi())
        self.assertEqual(s['note_count'], 8)
        self.assertTrue(s['motives'])

    def test_empty_and_percussion(self):
        self.assertEqual(self.check(midi(None))['note_count'], 0)
        result = self.check(midi(36, True))
        self.assertEqual(result['note_labels'], {'excluded_percussion': 8})
        self.assertFalse(result['motives'])

    def test_blocked_query(self):
        snap = self.service.get_or_analyze(midi())
        query = summary_module._ranked_page
        def blocked(obj, category, **kw):
            if category == 'motive':
                kw['max_payload_bytes'] = 1
            return query(obj, category, **kw)
        with patch.object(summary_module, '_ranked_page', blocked):
            result = summarize_melodic(snap)
        self.assertTrue(result['coverage']['motive']['blocked'])
        self.assertFalse(result['coverage']['motive']['complete'])
        self.assertGreater(result['coverage']['motive']['total'], 0)
        self.assertFalse(result['motives'])

    def test_frozen(self):
        root = Path(os.environ['ML07_FIXTURES'])
        expected = {'symphony': (10953,2612,1218), 'sonata': (1154,0,411),
                    'bach': (4225,283,1332), 'quartet': (5478,271,896)}
        for name, totals in expected.items():
            with self.subTest(name=name):
                data = next((root/name).glob('*.mid')).read_bytes()
                result = self.check(data, name == 'quartet')
                self.assertEqual((result['note_count'],result['supported_notes'],result['possible_notes']),totals)
                output = Path(os.environ['ML073_SUMMARY_OUTPUT'])
                (output/(name+'.json')).write_text(json.dumps(result,indent=2),encoding='utf-8')
