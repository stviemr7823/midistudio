"""Regression tests for transport and acoustic measure consumers."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import mido
import numpy as np

from midi_studio.engine.acoustic_checks import (
    _sec_to_bar_1,
    run_acoustic_checks,
)
from midi_studio.engine.midi_reader import analyze_midi
from midi_studio.ui.main_window import MainWindow


class MeasureConsumerTests(unittest.TestCase):

    def setUp(self):
        self.tmp = TemporaryDirectory(
            prefix="midistudio-consumers-"
        )
        self.addCleanup(self.tmp.cleanup)

    def make_document(
        self,
        numerator=4,
        denominator=4,
        total_ticks=7680,
        meter_change=None,
        tempo_change=None,
        sustained=False,
        silent=False,
    ):
        midi = mido.MidiFile(
            type=1,
            ticks_per_beat=480,
        )

        meta = mido.MidiTrack()
        notes = mido.MidiTrack()

        midi.tracks.extend([meta, notes])

        events = [
            (0, mido.MetaMessage(
                "time_signature",
                numerator=numerator,
                denominator=denominator,
            )),
            (0, mido.MetaMessage(
                "set_tempo",
                tempo=500000,
            )),
        ]

        if meter_change is not None:
            tick, n, d = meter_change

            events.append((
                tick,
                mido.MetaMessage(
                    "time_signature",
                    numerator=n,
                    denominator=d,
                ),
            ))

        if tempo_change is not None:
            tick, tempo = tempo_change

            events.append((
                tick,
                mido.MetaMessage(
                    "set_tempo",
                    tempo=tempo,
                ),
            ))

        previous = 0

        for tick, msg in sorted(
            events,
            key=lambda event: event[0],
        ):
            meta.append(
                msg.copy(time=tick - previous)
            )
            previous = tick

        meta.append(mido.MetaMessage(
            "end_of_track",
            time=total_ticks - previous,
        ))

        if silent:
            notes.append(mido.MetaMessage(
                "end_of_track",
                time=total_ticks,
            ))
        else:
            duration = total_ticks if sustained else 480

            notes.append(mido.Message(
                "note_on",
                note=60,
                velocity=80,
                time=0,
            ))
            notes.append(mido.Message(
                "note_off",
                note=60,
                time=duration,
            ))
            notes.append(mido.MetaMessage(
                "end_of_track",
                time=total_ticks - duration,
            ))

        path = Path(self.tmp.name) / "consumer.mid"
        midi.save(path)

        return analyze_midi(path)

    def test_C01_transport_four_four(self):
        doc = self.make_document()
        locate = MainWindow._tick_to_bar_beat

        self.assertEqual(locate(0, doc), (1, 1))
        self.assertEqual(locate(480, doc), (1, 2))
        self.assertEqual(locate(1920, doc), (2, 1))

    def test_C02_transport_six_eight(self):
        doc = self.make_document(
            numerator=6,
            denominator=8,
            total_ticks=5760,
        )

        locate = MainWindow._tick_to_bar_beat

        self.assertEqual(locate(240, doc), (1, 2))
        self.assertEqual(locate(1200, doc), (1, 6))
        self.assertEqual(locate(1440, doc), (2, 1))

    def test_C03_transport_two_two(self):
        doc = self.make_document(
            numerator=2,
            denominator=2,
        )

        locate = MainWindow._tick_to_bar_beat

        self.assertEqual(locate(959, doc), (1, 1))
        self.assertEqual(locate(960, doc), (1, 2))
        self.assertEqual(locate(1920, doc), (2, 1))

    def test_C04_transport_mixed_meter(self):
        doc = self.make_document(
            total_ticks=6720,
            meter_change=(3840, 3, 4),
        )

        locate = MainWindow._tick_to_bar_beat

        self.assertEqual(locate(3839, doc), (2, 4))
        self.assertEqual(locate(3840, doc), (3, 1))
        self.assertEqual(locate(5280, doc), (4, 1))

    def test_C05_transport_endpoint(self):
        doc = self.make_document(total_ticks=4800)
        locate = MainWindow._tick_to_bar_beat

        self.assertEqual(locate(4800, doc), (3, 2))
        self.assertEqual(locate(9600, doc), (3, 2))

    def test_C06_acoustic_rest(self):
        doc = self.make_document()

        # Only one note at the beginning of the score.
        # Subsequent measures consist entirely of silence.
        self.assertEqual(doc.total_notes, 1)
        self.assertEqual(_sec_to_bar_1(4.5, doc), 3)
        self.assertEqual(_sec_to_bar_1(6.5, doc), 4)

    def test_C07_acoustic_sustained_note(self):
        doc = self.make_document(sustained=True)

        self.assertEqual(doc.total_notes, 1)
        self.assertEqual(_sec_to_bar_1(3.0, doc), 2)
        self.assertEqual(_sec_to_bar_1(5.0, doc), 3)
        self.assertEqual(_sec_to_bar_1(7.0, doc), 4)

    def test_C08_acoustic_compound_meter(self):
        doc = self.make_document(
            numerator=6,
            denominator=8,
            total_ticks=5760,
        )

        self.assertEqual(_sec_to_bar_1(1.49, doc), 1)
        self.assertEqual(_sec_to_bar_1(1.50, doc), 2)
        self.assertEqual(_sec_to_bar_1(3.00, doc), 3)
        self.assertEqual(_sec_to_bar_1(4.50, doc), 4)

    def test_C09_acoustic_tempo_change(self):
        doc = self.make_document(
            tempo_change=(3840, 1000000),
        )

        # First two measures last two seconds each.
        # Subsequent measures last four seconds each.
        self.assertEqual(_sec_to_bar_1(3.99, doc), 2)
        self.assertEqual(_sec_to_bar_1(4.00, doc), 3)
        self.assertEqual(_sec_to_bar_1(7.99, doc), 3)
        self.assertEqual(_sec_to_bar_1(8.00, doc), 4)

    def test_C10_acoustic_mixed_meter(self):
        doc = self.make_document(
            total_ticks=6720,
            meter_change=(3840, 3, 4),
        )

        self.assertEqual(_sec_to_bar_1(3.99, doc), 2)
        self.assertEqual(_sec_to_bar_1(4.00, doc), 3)
        self.assertEqual(_sec_to_bar_1(5.49, doc), 3)
        self.assertEqual(_sec_to_bar_1(5.50, doc), 4)

    def test_C11_acoustic_render_tail(self):
        doc = self.make_document()

        self.assertEqual(_sec_to_bar_1(8.0, doc), 4)
        self.assertEqual(_sec_to_bar_1(20.0, doc), 4)

    def test_C12_acoustic_silent_document(self):
        doc = self.make_document(silent=True)

        self.assertEqual(doc.total_notes, 0)
        self.assertEqual(_sec_to_bar_1(5.0, doc), 3)

    def test_C13_acoustic_no_document(self):
        self.assertEqual(_sec_to_bar_1(0.0, None), 1)
        self.assertEqual(_sec_to_bar_1(4.0, None), 3)

    def test_C14_subtick_boundary(self):
        doc = self.make_document()

        self.assertEqual(
            _sec_to_bar_1(1.9999, doc),
            1,
        )
        self.assertEqual(
            _sec_to_bar_1(2.0000, doc),
            2,
        )

    def test_C15_clipping_diagnostic_localization(self):
        doc = self.make_document()

        sample_rate = 8000
        samples = np.zeros(
            (sample_rate * 8, 1),
            dtype=np.float64,
        )

        # Place clipping in the otherwise silent third bar.
        samples[sample_rate * 4 + 100, 0] = 1.0

        diagnostics = run_acoustic_checks(
            samples,
            sample_rate,
            doc,
        )

        clipping = [
            d for d in diagnostics
            if d.rule_id == "sample_clipping"
        ]

        self.assertEqual(len(clipping), 1)
        self.assertEqual(clipping[0].bar_start, 3)
        self.assertEqual(clipping[0].bar_end, 3)

    def test_C16_silent_render_span(self):
        doc = self.make_document()

        samples = np.zeros(
            (8000 * 10, 1),
            dtype=np.float64,
        )

        diagnostics = run_acoustic_checks(
            samples,
            8000,
            doc,
        )

        silent = [
            d for d in diagnostics
            if d.rule_id == "silent_render"
        ]

        self.assertEqual(len(silent), 1)
        self.assertEqual(silent[0].bar_start, 1)
        self.assertEqual(silent[0].bar_end, 4)


if __name__ == "__main__":
    unittest.main()
