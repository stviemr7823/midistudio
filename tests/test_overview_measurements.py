"""Overview presentation of existing MIDI measurements."""

import unittest

from pathlib import Path
from types import SimpleNamespace as NS

from PySide6.QtWidgets import QApplication

from midi_studio.score.models import (
    ChannelSummary,
    MidiDocument,
)
from midi_studio.score.note_activity import NoteActivity
from midi_studio.ui.analysis_panel import (
    AnalysisPanel,
    _measurement_html,
    _instrumentation_html,
    _overview_html,
)


def specimen():
    return MidiDocument(
        filepath=Path("Quartet & Strings.mid"),
        raw_midi=None,
        format=1,
        ticks_per_beat=480,
        duration_seconds=125.8,
        duration_bars=64,
        total_notes=1200,
        dynamic_range={
            "min": 22,
            "max": 118,
            "avg": 76.5,
        },
        activity=NoteActivity(
            peak_polyphony=8,
            mean_polyphony=3.7,
        ),
        channels={
            2: ChannelSummary(
                channel=2,
                gm_name="Violin",
                family="Strings",
                note_count=700,
                pitch_min=55,
                pitch_max=88,
                velocity_min=22,
                velocity_max=118,
                avg_velocity=78,
                activity=NoteActivity(
                    peak_polyphony=3,
                    mean_polyphony=1.4,
                ),
            ),
            7: ChannelSummary(
                channel=7,
                gm_name="Cello",
                family="Strings",
                note_count=500,
                pitch_min=36,
                pitch_max=72,
                velocity_min=30,
                velocity_max=102,
                avg_velocity=74.4,
                activity=NoteActivity(
                    peak_polyphony=2,
                    mean_polyphony=1.2,
                ),
            ),
        },
        prepared_analysis=NS(evidence={}),
        brief_text="Original technical brief",
    )


class OverviewMeasurementTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_composition_measurements(self):
        html = _measurement_html(specimen())

        for value in (
            "02:05",
            "64",
            "1,200",
            "22–118",
            "76.5",
            "Peak polyphony",
            "Mean active polyphony",
            "3.7",
        ):
            self.assertIn(value, html)

    def test_instrument_measurements(self):
        html = _instrumentation_html(specimen())

        for value in (
            "03",
            "08",
            "Violin",
            "Cello",
            "700",
            "500",
            "22–118",
            "30–102",
        ):
            self.assertIn(value, html)

    def test_markup_is_escaped(self):
        doc = specimen()
        doc.channels[2].gm_name = "<Custom & Instrument>"

        html = _overview_html(doc)

        self.assertIn(
            "Quartet &amp; Strings.mid", html
        )
        self.assertIn(
            "&lt;Custom &amp; Instrument&gt;", html
        )
        self.assertNotIn(
            "<Custom & Instrument>", html
        )

    def test_prepared_analysis_status(self):
        doc = specimen()

        self.assertIn(
            "Deterministic analysis available",
            _overview_html(doc),
        )

        doc.prepared_analysis = None

        self.assertNotIn(
            "Deterministic analysis available",
            _overview_html(doc),
        )

    def test_empty_document(self):
        doc = specimen()
        doc.total_notes = 0
        doc.channels.clear()
        doc.dynamic_range.clear()
        doc.activity = NoteActivity()

        html = _overview_html(doc)

        self.assertIn(
            "No sounding MIDI channels", html
        )
        self.assertNotIn("Velocity range", html)
        self.assertNotIn("nan", html.lower())

    def test_technical_details_preserved(self):
        panel = AnalysisPanel()
        self.addCleanup(panel.close)

        doc = specimen()
        panel.set_document(doc)

        original = panel.brief_view.toPlainText()

        self.assertIn("Peak polyphony", original)
        self.assertIn("Violin", original)
        self.assertIn("Cello", original)

        panel.technical_chk.setChecked(True)

        self.assertEqual(
            panel.brief_view.toPlainText(),
            doc.brief_text,
        )

        panel.technical_chk.setChecked(False)

        self.assertEqual(
            panel.brief_view.toPlainText(),
            original,
        )

    def test_document_replacement(self):
        panel = AnalysisPanel()
        self.addCleanup(panel.close)

        doc = specimen()
        panel.set_document(doc)

        replacement = specimen()
        replacement.filepath = Path("Solo.mid")
        replacement.channels.pop(7)

        panel.set_document(replacement)

        text = panel.brief_view.toPlainText()

        self.assertIn("Solo.mid", text)
        self.assertNotIn("Cello", text)

        panel.set_document(None)

        self.assertEqual(
            panel.brief_view.toPlainText(), ""
        )


if __name__ == "__main__":
    unittest.main()
