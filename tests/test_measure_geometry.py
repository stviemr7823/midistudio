"""Viewport measure geometry without an OpenGL context."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import mido
import numpy as np

from midi_studio.engine.midi_reader import analyze_midi
from midi_studio.ui.measure_geometry import (
    build_measure_geometry,
)


class MeasureGeometryTests(unittest.TestCase):

    def setUp(self):
        self.tmp = TemporaryDirectory(
            prefix="midistudio-geometry-"
        )
        self.addCleanup(self.tmp.cleanup)

    def make_document(
        self,
        total_ticks=7680,
        meter=(4, 4),
        meter_change=None,
        tempo_change=None,
        first_note=0,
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
                numerator=meter[0],
                denominator=meter[1],
            )),
            (0, mido.MetaMessage(
                "set_tempo",
                tempo=500000,
            )),
        ]

        if meter_change:
            tick, n, d = meter_change

            events.append((
                tick,
                mido.MetaMessage(
                    "time_signature",
                    numerator=n,
                    denominator=d,
                ),
            ))

        if tempo_change:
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
            events, key=lambda event: event[0]
        ):
            meta.append(
                msg.copy(time=tick - previous)
            )
            previous = tick

        meta.append(mido.MetaMessage(
            "end_of_track",
            time=total_ticks - previous,
        ))

        if not silent:
            notes.append(mido.Message(
                "note_on",
                note=60,
                velocity=80,
                time=first_note,
            ))
            notes.append(mido.Message(
                "note_off",
                note=60,
                time=480,
            ))

        elapsed = (
            0 if silent else first_note + 480
        )

        notes.append(mido.MetaMessage(
            "end_of_track",
            time=total_ticks - elapsed,
        ))

        path = Path(self.tmp.name) / "geometry.mid"
        midi.save(path)

        return analyze_midi(path)

    def test_G01_constant_meter(self):
        g = build_measure_geometry(
            self.make_document()
        )

        np.testing.assert_allclose(
            g.starts, [0, 2, 4, 6]
        )
        np.testing.assert_allclose(
            g.ends, [2, 4, 6, 8]
        )
        np.testing.assert_allclose(
            g.centers, [1, 3, 5, 7]
        )

    def test_G02_delayed_first_note(self):
        g = build_measure_geometry(
            self.make_document(first_note=4320)
        )

        np.testing.assert_allclose(
            g.starts, [0, 2, 4, 6]
        )

    def test_G03_silent_document(self):
        g = build_measure_geometry(
            self.make_document(silent=True)
        )

        self.assertEqual(len(g.starts), 4)

        np.testing.assert_array_equal(
            g.indices, [0, 1, 2, 3]
        )

    def test_G04_compound_meter(self):
        g = build_measure_geometry(
            self.make_document(
                total_ticks=5760,
                meter=(6, 8),
            )
        )

        np.testing.assert_allclose(
            g.starts, [0, 1.5, 3, 4.5]
        )
        np.testing.assert_allclose(
            g.ends, [1.5, 3, 4.5, 6]
        )

    def test_G05_mixed_meter(self):
        g = build_measure_geometry(
            self.make_document(
                total_ticks=6720,
                meter_change=(3840, 3, 4),
            )
        )

        np.testing.assert_allclose(
            g.starts, [0, 2, 4, 5.5]
        )
        np.testing.assert_allclose(
            g.ends, [2, 4, 5.5, 7]
        )

    def test_G06_tempo_change(self):
        g = build_measure_geometry(
            self.make_document(
                tempo_change=(3840, 1000000)
            )
        )

        np.testing.assert_allclose(
            g.starts, [0, 2, 4, 8]
        )
        np.testing.assert_allclose(
            g.ends, [2, 4, 8, 12]
        )
        np.testing.assert_allclose(
            g.centers, [1, 3, 6, 10]
        )

    def test_G07_partial_final_measure(self):
        g = build_measure_geometry(
            self.make_document(total_ticks=4800)
        )

        np.testing.assert_allclose(
            g.starts, [0, 2, 4]
        )
        np.testing.assert_allclose(
            g.ends, [2, 4, 5]
        )
        np.testing.assert_allclose(
            g.centers, [1, 3, 4.5]
        )

    def test_G08_marker_window(self):
        g = build_measure_geometry(
            self.make_document()
        )

        self.assertEqual(
            list(g.marker_range(1.5, 4)),
            [1, 2],
        )
        self.assertEqual(
            list(g.marker_range(8, 10)),
            [],
        )

    def test_G09_label_window(self):
        g = build_measure_geometry(
            self.make_document()
        )

        self.assertEqual(
            list(g.label_range(2.5, 5)),
            [1, 2],
        )
        self.assertEqual(
            list(g.label_range(0, 0.9)),
            [],
        )

    def test_G10_empty_geometry(self):
        g = build_measure_geometry(None)

        self.assertEqual(len(g.starts), 0)
        self.assertEqual(len(g.ends), 0)
        self.assertEqual(
            list(g.marker_range(0, 10)),
            [],
        )

    def test_G11_read_only_geometry(self):
        g = build_measure_geometry(
            self.make_document()
        )

        for array in (
            g.indices,
            g.starts,
            g.ends,
            g.centers,
        ):
            self.assertFalse(array.flags.writeable)

    def test_G12_legacy_document(self):
        doc = self.make_document(
            first_note=4320
        )
        doc.measure_map = None

        g = build_measure_geometry(doc)

        np.testing.assert_array_equal(
            g.indices, [2]
        )
        np.testing.assert_allclose(
            g.starts, [4.5]
        )
        np.testing.assert_allclose(
            g.ends, [6.5]
        )


if __name__ == "__main__":
    unittest.main()
