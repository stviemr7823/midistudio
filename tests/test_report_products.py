import json
import unittest
from midi_studio.engine.report_products import export_report_evidence, render_general_summary

class ReportProductsTests(unittest.TestCase):
    def test_export_roundtrip(self):
        e = {"source": {"name": "é"}, "values": [1, 2]}
        a = export_report_evidence(e, "id", "v10")
        b = export_report_evidence(e, "id", "v10", compact=True)
        self.assertEqual(json.loads(a), json.loads(b))
        self.assertEqual(json.loads(b)["evidence"], e)
        self.assertEqual(json.loads(b)["evidence_scope"], "report_projection")
        self.assertLess(len(b), len(a))

    def test_nonfinite_rejected(self):
        with self.assertRaises(ValueError):
            export_report_evidence({"x": float("nan")}, "id", "v10")

    def test_summary_low_coverage(self):
        e = {"source": {"measure_count": 4, "duration_seconds": 10},
             "channels": {"0": {"gm_name": "Piano", "note_count": 20}},
             "chronology": {"time_signatures": [], "tempo_map": []},
             "global_tonality": {"candidates": []}, "extraction_errors": [],
             "additional_theory": {
                 "scale_characteristics": {"selected": []}, "harmonic_passages": [],
                 "melodic_organization": {"motives": [], "figurations": []},
                 "accompaniment": {"examples": []}, "structural_recurrence": {"relationships": []},
                 "expressive_characteristics": {"tempo_trends": [], "abrupt_passages": [], "dynamic_trends": [], "dynamic_contrasts": []},
                 "articulation_characteristics": {"coverage": {"retained_notes": 0, "source_notes": 20}, "coverage_fraction": 0, "selected": {}},
                 "playability": {"examples": []}}}
        text = render_general_summary(e)
        self.assertIn("0 of 20", text)
        self.assertIn("may miss polyphonic", text)
        self.assertEqual(text, render_general_summary(json.loads(json.dumps(e, sort_keys=True))))
