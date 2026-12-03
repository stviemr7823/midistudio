"""Musician-facing brief and technical evidence preservation."""

import unittest

from pathlib import Path
from types import SimpleNamespace as NS

from PySide6.QtWidgets import QApplication

from midi_studio.ui.brief_presentation import (
    concise_sections,
    meter_description,
    melodic_description,
)
from midi_studio.ui.analysis_panel import AnalysisPanel


def measure(numerator, denominator):
    return NS(
        numerator=numerator,
        denominator=denominator,
        length_ticks=480,
    )


def document():
    return NS(
        filepath=Path("sample.mid"),
        duration_seconds=268.8,
        duration_bars=100,
        measure_map=NS(
            measures=(
                [measure(6, 8)]
                + [measure(4, 4)] * 99
            )
        ),
        time_signatures=[],
        tempo_map=[NS(bpm=112)],
        key_signatures=[
            NS(key="D minor", detected=True)
        ],
        channels={},
        sections=[],
        brief_text="Complete technical evidence\n",
    )


class BriefPresentationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_predominant_meter_not_first_event(self):
        self.assertEqual(
            meter_description(document()),
            "Predominantly 4/4; also 6/8",
        )

    def test_mixed_meter_without_majority(self):
        doc = document()
        doc.measure_map.measures = [
            measure(3, 4), measure(4, 4)
        ]

        self.assertEqual(
            meter_description(doc),
            "Mixed meter: 3/4, 4/4",
        )

    def test_no_measure_map_does_not_invent_dominance(self):
        doc = document()
        doc.measure_map = None
        doc.time_signatures = [
            NS(signature="6/8"),
            NS(signature="4/4"),
        ]

        self.assertEqual(
            meter_description(doc),
            "Mixed meter: 6/8, 4/4",
        )

    def test_concise_overview(self):
        sections = dict(concise_sections(document()))
        overview = sections["Overview"]

        self.assertIn("4:28", overview)
        self.assertIn("112 BPM", overview)
        self.assertIn("D minor (estimated)", overview)
        self.assertNotIn("confidence", overview)

    def test_insufficient_melodic_evidence(self):
        doc = document()
        doc.channels = {
            0: NS(
                is_percussion=False,
                note_count=1000,
                melodic=NS(
                    available=True,
                    participating_note_count=20,
                    interval_count=10,
                ),
            )
        }

        self.assertIsNone(melodic_description(doc))

    def test_qualified_stepwise_evidence(self):
        doc = document()
        doc.channels = {
            0: NS(
                is_percussion=False,
                note_count=100,
                melodic=NS(
                    available=True,
                    participating_note_count=80,
                    interval_count=60,
                    stepwise_count=45,
                    leap_count=10,
                    repeated_count=5,
                ),
            )
        }

        self.assertEqual(
            melodic_description(doc),
            "Predominantly stepwise melodic movement.",
        )

    def test_technical_details_roundtrip(self):
        panel = AnalysisPanel()
        self.addCleanup(panel.close)

        doc = document()
        panel.set_document(doc)

        brief = panel.brief_view.toPlainText()
        self.assertIn("Overview", brief)
        self.assertNotIn("Complete technical evidence", brief)

        panel.technical_chk.setChecked(True)
        self.assertEqual(
            panel.brief_view.toPlainText(),
            doc.brief_text,
        )

        panel.technical_chk.setChecked(False)
        self.assertEqual(
            panel.brief_view.toPlainText(),
            brief,
        )

        self.assertEqual(
            doc.brief_text,
            "Complete technical evidence\n",
        )

    def test_empty_workspace(self):
        panel = AnalysisPanel()
        self.addCleanup(panel.close)

        panel.set_document(document())
        panel.set_document(None)

        self.assertEqual(
            panel.brief_view.toPlainText(), ""
        )
        self.assertFalse(panel.technical_chk.isEnabled())


if __name__ == "__main__":
    unittest.main()
