import unittest
from copy import deepcopy
from fractions import Fraction
from types import SimpleNamespace
from midi_studio.midi.measure_map import build_measure_map
from midi_studio.ui.harmonic_annotations import HarmonicAnnotations


class HarmonicAnnotationTests(unittest.TestCase):
    def document(self):
        evidence = {'additional_theory': {'harmonic_passages': [{'representative_chords': [
            {'start_tick': {'$fraction': [1, 2]}, 'end_tick': 100, 'label': 'C'},
            {'start_tick': 200, 'end_tick': 300, 'label': 'G7'}]}]},
            'tonal_windows': [{'start_measure': 1, 'end_measure': 2, 'status': 'interpreted',
                               'candidates': [{'tonic': 'C', 'mode': 'major'}]}]}
        return SimpleNamespace(measure_map=build_measure_map(480, 3840), prepared_analysis=SimpleNamespace(evidence=evidence))

    def test_exact_intervals_and_no_continuity(self):
        index = HarmonicAnnotations(self.document())
        self.assertEqual(index.rows[0].start_tick, Fraction(1, 2))
        self.assertEqual(index.visible(100, 200), ())
        self.assertEqual(index.visible(50, 60)[0].end_tick, 100)

    def test_no_invented_roman_or_key(self):
        self.assertEqual([r.kind for r in HarmonicAnnotations(self.document()).rows], ['chord', 'chord'])

    def test_qualified_key_uses_measure_map(self):
        doc = self.document()
        doc.prepared_analysis.evidence['tonal_windows'][0]['status'] = 'qualified'
        key = next(r for r in HarmonicAnnotations(doc).rows if r.kind == 'key')
        self.assertEqual((key.start_tick, key.end_tick, key.label), (0, 3840, 'C major'))

    def test_missing_and_invalidated_evidence(self):
        doc = self.document()
        doc.prepared_analysis = None
        self.assertEqual(HarmonicAnnotations(doc).rows, ())

    def test_source_unchanged_and_duplicate_removed(self):
        doc = self.document()
        chords = doc.prepared_analysis.evidence['additional_theory']['harmonic_passages'][0]['representative_chords']
        chords.append(dict(chords[0]))
        before = deepcopy(doc.prepared_analysis.evidence)
        self.assertEqual(len(HarmonicAnnotations(doc).rows), 2)
        self.assertEqual(doc.prepared_analysis.evidence, before)

    def test_invalid_interval_omitted(self):
        doc = self.document()
        doc.prepared_analysis.evidence['additional_theory']['harmonic_passages'][0]['representative_chords'].append({'start_tick': 400, 'end_tick': 399, 'label': 'X'})
        self.assertEqual(len(HarmonicAnnotations(doc).rows), 2)

    def test_window_matches_exhaustive(self):
        index = HarmonicAnnotations(self.document())
        for lo in range(0, 400, 7):
            hi = lo + 41
            self.assertEqual(index.visible(lo, hi), tuple(r for r in index.rows if r.start_tick < hi and r.end_tick > lo))
