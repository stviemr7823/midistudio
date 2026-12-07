import unittest

import mido

from midi_studio.midi.inspection.session import (
    MidiInspection,
)

from midi_studio.midi.inspection.instrumentation import (
    Route,
)

from midi_studio.midi.inspection.event_map import (
    MapLane,
    build_event_map,
)


def cc(number, value, time=0, channel=0):

    return mido.Message(
        "control_change",
        control=number,
        value=value,
        time=time,
        channel=channel,
    )


def build(*tracks, midi_type=1):

    mid = mido.MidiFile(
        type=midi_type,
        ticks_per_beat=480,
    )

    for messages in tracks:

        track = mid.add_track()
        track.extend(messages)

    return build_event_map(
        MidiInspection.from_midi(mid)
    )


class EventMapTests(unittest.TestCase):

    def test_implicit_tempo(self):

        event_map = build([
            cc(7, 100),
        ])

        self.assertEqual(
            event_map.tempos[0].bpm, 120
        )

        self.assertTrue(
            event_map.tempos[0].implicit
        )

        self.assertFalse(
            any(
                item.family == "tempo"
                for item in event_map.events
            )
        )

    def test_explicit_tempo_segments(self):

        event_map = build([
            mido.MetaMessage(
                "set_tempo", tempo=500000
            ),
            mido.MetaMessage(
                "set_tempo",
                tempo=600000,
                time=480,
            ),
            mido.MetaMessage(
                "end_of_track", time=480
            ),
        ])

        self.assertEqual(
            len(event_map.tempos), 2
        )

        self.assertEqual(
            event_map.tempos[0].end_tick, 480
        )

        self.assertEqual(
            event_map.tempos[1].bpm, 100
        )

        self.assertFalse(
            event_map.tempos[1].implicit
        )

        self.assertEqual(
            event_map.tempos[1].identity,
            (0, 1),
        )

    def test_same_tick_tempo_evidence(self):

        event_map = build([
            mido.MetaMessage(
                "set_tempo", tempo=500000
            ),
            mido.MetaMessage(
                "set_tempo", tempo=600000
            ),
        ])

        markers = event_map.events_between(
            0, 0,
            families=("tempo",),
        )

        self.assertEqual(len(markers), 2)

        self.assertEqual(
            event_map.tempos[-1].bpm, 100
        )

    def test_meter_and_structure(self):

        event_map = build([
            mido.MetaMessage(
                "time_signature",
                numerator=3,
                denominator=4,
            ),
            mido.MetaMessage(
                "key_signature", key="Dm"
            ),
            mido.MetaMessage(
                "marker", text="Development"
            ),
        ])

        self.assertEqual(
            [item.family for item in event_map.events],
            ["meter", "key_signature", "marker"],
        )

    def test_controller_families(self):

        event_map = build([
            cc(0, 2),
            cc(7, 100),
            cc(10, 64),
            cc(11, 80),
            cc(64, 127),
            cc(91, 20),
            cc(121, 0),
            cc(85, 40),
        ])

        self.assertEqual(
            [item.family for item in event_map.events],
            [
                "bank",
                "volume",
                "pan",
                "expression",
                "sustain",
                "reverb",
                "reset",
                "other_controller",
            ],
        )

    def test_note_messages_not_projected(self):

        event_map = build([
            mido.Message(
                "note_on",
                note=60,
                velocity=80,
            ),
            mido.Message(
                "note_off",
                note=60,
                time=480,
            ),
        ])

        self.assertEqual(event_map.events, ())

        self.assertIn(
            MapLane("channel", Route(None, 0)),
            event_map.lanes,
        )

    def test_route_independence(self):

        event_map = build([
            cc(7, 100),
            mido.MetaMessage(
                "midi_port", port=0
            ),
            cc(7, 90),
            cc(7, 80, channel=1),
        ])

        routes = {
            item.lane.route
            for item in event_map.events
        }

        self.assertEqual(
            routes,
            {
                Route(None, 0),
                Route(0, 0),
                Route(0, 1),
            },
        )

    def test_exact_identity_retrieval(self):

        event_map = build([
            cc(11, 80),
            cc(11, 90, time=480),
        ])

        item = event_map.event((0, 1))

        self.assertEqual(item.tick, 480)

        self.assertEqual(
            item.event.value("value"), 90
        )

    def test_interval_filter(self):

        event_map = build([
            cc(7, 100),
            cc(11, 80, time=480),
            cc(11, 90, time=480),
        ])

        selected = event_map.events_between(
            480, 960,
            families=("expression",),
        )

        self.assertEqual(
            [item.tick for item in selected],
            [480, 960],
        )

    def test_lane_filter(self):

        event_map = build([
            cc(7, 100),
            cc(7, 90, channel=1),
        ])

        selected = event_map.events_between(
            0, 0,
            lanes=(
                MapLane(
                    "channel",
                    Route(None, 1),
                ),
            ),
        )

        self.assertEqual(len(selected), 1)

        self.assertEqual(
            selected[0].event.value("value"),
            90,
        )

    def test_aggregation_retains_all_events(self):

        event_map = build([
            cc(11, number, time=1)
            for number in range(128)
        ])

        cells = event_map.cells(
            0, event_map.end_tick, 10
        )

        recovered = [
            item.identity
            for cell in cells
            for item in cell.events
        ]

        self.assertEqual(len(recovered), 128)

        self.assertEqual(
            len(set(recovered)), 128
        )

        self.assertLessEqual(len(cells), 10)

    def test_families_not_merged(self):

        event_map = build([
            cc(7, 100),
            cc(11, 80),
        ])

        cells = event_map.cells(0, 0, 1)

        self.assertEqual(len(cells), 2)

    def test_same_tick_collision(self):

        event_map = build([
            cc(11, 80),
            cc(11, 90),
            cc(11, 100),
        ])

        cells = event_map.cells(0, 0, 100)

        self.assertEqual(len(cells), 1)

        self.assertTrue(
            cells[0].aggregated
        )

        self.assertEqual(cells[0].count, 3)

    def test_terminal_cell(self):

        event_map = build([
            cc(7, 100),
            cc(7, 90, time=480),
        ])

        cells = event_map.cells(0, 480, 8)

        self.assertEqual(
            cells[-1].column, 7
        )

    def test_measure_geometry(self):

        event_map = build([
            mido.MetaMessage(
                "time_signature",
                numerator=3,
                denominator=4,
            ),
            mido.MetaMessage(
                "end_of_track",
                time=2880,
            ),
        ])

        self.assertEqual(
            len(event_map.measures), 2
        )

        self.assertEqual(
            event_map.measures[1].start_tick,
            1440,
        )

        self.assertEqual(
            event_map.measures[1].number, 2
        )

    def test_observation_projection(self):

        event_map = build([
            cc(121, 0, time=480),
        ])

        observations = (
            event_map.observations_between(
                0, 480
            )
        )

        self.assertEqual(len(observations), 1)

        self.assertEqual(
            observations[0].category,
            "controller_reset",
        )

    def test_position_retrieval(self):

        event_map = build([
            cc(7, 100, time=480),
            mido.MetaMessage(
                "end_of_track", time=480
            ),
        ])

        position = event_map.position_at(480)

        self.assertEqual(position.measure, 1)
        self.assertEqual(position.beat, 2)

    def test_unsupported_chronology(self):

        with self.assertRaises(ValueError):

            build(
                [cc(7, 100)],
                midi_type=2,
            )

    def test_invalid_queries(self):

        event_map = build([
            cc(7, 100),
        ])

        with self.assertRaises(ValueError):
            event_map.cells(0, 0, 0)

        with self.assertRaises(ValueError):
            event_map.events_between(-1, 0)

        with self.assertRaises(KeyError):
            event_map.event((99, 99))


if __name__ == "__main__":
    unittest.main()
