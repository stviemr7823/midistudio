import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

import mido

from midi_studio.engine.evidence_store import EvidenceStore

from midi_studio.engine.theory_pipeline import (
    analyze_theory,
    publish_theory,
    production_records,
)

from midi_studio.engine.theory_report import (
    render_theory_report,
    recover_report_evidence,
    PRESENTATION_VERSION,
)


def make_fixture(path):

    midi = mido.MidiFile(ticks_per_beat=192)

    track = mido.MidiTrack()
    midi.tracks.append(track)

    track.append(mido.MetaMessage(
        "time_signature",
        numerator=4,denominator=4,
    ))

    track.append(mido.Message(
        "program_change",program=0,channel=0,
    ))

    for i in range(32):

        for pitch in (60,64,67):

            track.append(mido.Message(
                "note_on",
                note=pitch,
                velocity=72,
                channel=0,
                time=0,
            ))

        for j,pitch in enumerate((60,64,67)):

            track.append(mido.Message(
                "note_off",
                note=pitch,
                velocity=0,
                channel=0,
                time=192 if j==0 else 0,
            ))

    midi.save(path)


class TheoryReportTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)

        cls.path = Path(cls.temp.name)/"fixture.mid"

        make_fixture(cls.path)

        cls.evidence = analyze_theory(cls.path)

    def test_complete_measure_accounting(self):

        evidence = self.evidence

        rows = evidence["measure_evidence"]

        self.assertEqual(
            len(rows),
            evidence["source"]["measure_count"],
        )

        self.assertEqual(
            sum(row["all_attacks"] for row in rows),
            96,
        )

    def test_harmonic_observation(self):

        passages = self.evidence[
            "additional_theory"
        ]["harmonic_passages"]

        labels = [
            chord["label"]
            for passage in passages
            for chord in passage["representative_chords"]
        ]

        self.assertIn("C major",labels)

    def test_report_qualifications(self):

        report = render_theory_report(self.evidence)

        self.assertIn("not established formal sections",report)
        self.assertIn("not identified themes",report)
        self.assertIn("not established compositional errors",report)

    def test_production_storage(self):

        with tempfile.TemporaryDirectory() as directory:

            store = EvidenceStore(
                Path(directory)/"evidence.sqlite3"
            )

            aid,hit = publish_theory(store,self.path)

            self.assertFalse(hit)

            self.assertTrue(
                store.verify_snapshot(aid)["valid"]
            )

            self.assertIsNotNone(
                store.record(
                    aid,"theory-report",
                    max_payload_bytes=1000000,
                )
            )

    def test_current_report_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvidenceStore(Path(directory)/"evidence.sqlite3")
            aid, hit = publish_theory(store, self.path)
            record = store.record(aid, "theory-report", max_payload_bytes=1000000)
            self.assertEqual(record.payload["presentation_version"], PRESENTATION_VERSION)
            reconstructed = recover_report_evidence(store.iter_records(aid))
            self.assertEqual(render_theory_report(reconstructed), record.payload["text"])
            self.assertTrue(store.verify_snapshot(aid)["valid"])

    def test_reuse_before_analysis(self):

        with tempfile.TemporaryDirectory() as directory:

            store = EvidenceStore(
                Path(directory)/"evidence.sqlite3"
            )

            aid,hit = publish_theory(store,self.path)

            with patch(
                "midi_studio.engine.theory_pipeline.analyze_theory",
                side_effect=AssertionError("Unexpected analysis"),
            ):

                again,reused = publish_theory(
                    store,self.path
                )

            self.assertEqual(again,aid)
            self.assertTrue(reused)

    def test_record_identifiers_unique(self):

        records = list(
            production_records(self.evidence)
        )

        self.assertEqual(
            len(records),
            len({r.record_id for r in records}),
        )

    def test_no_acoustic_dependency(self):

        self.assertNotIn(
            "acoustic",
            self.evidence,
        )


if __name__=="__main__":
    unittest.main()
