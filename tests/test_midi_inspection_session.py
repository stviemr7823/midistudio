from fractions import Fraction
import unittest

import mido

from midi_studio.midi.inspection.session import (
    MidiInspection,
)

from midi_studio.midi.inspection.instrumentation import (
    Route,
)


def cc(number, value, time=0):
    return mido.Message(
        "control_change",
        control=number,
        value=value,
        time=time,
    )


def specimen():

    mid = mido.MidiFile(
        type=1, ticks_per_beat=480
    )

    conductor = mid.add_track()

    conductor.extend([
        mido.MetaMessage(
            "set_tempo", tempo=500000
        ),
        mido.MetaMessage(
            "time_signature",
            numerator=4,
            denominator=4,
        ),
        mido.MetaMessage(
            "end_of_track", time=3840
        ),
    ])

    part = mid.add_track()

    part.extend([
        cc(0, 0),
        cc(32, 0),

        mido.Message(
            "program_change", program=40
        ),

        cc(7, 100),
        cc(11, 80),

        mido.Message(
            "note_on", note=60, velocity=90
        ),

        mido.Message(
            "note_off", note=60, time=480
        ),

        cc(11, 100, time=480),

        mido.Message(
            "program_change", program=41,
            time=960,
        ),

        cc(121, 0, time=480),

        mido.MetaMessage(
            "end_of_track", time=1440
        ),
    ])

    return mid


class InspectionSessionTests(unittest.TestCase):

    route = Route(None, 0)

    def setUp(self):
        self.inspection = MidiInspection.from_midi(
            specimen()
        )

    def test_summary(self):

        summary = self.inspection.summary()

        self.assertEqual(summary.track_count, 2)
        self.assertEqual(summary.event_count, 14)
        self.assertEqual(summary.note_message_count, 2)
        self.assertEqual(summary.non_note_message_count, 12)

        self.assertEqual(summary.measures, 2)
        self.assertEqual(summary.duration_seconds, 4)

        self.assertTrue(summary.chronology_available)

    def test_routes(self):

        self.assertEqual(
            self.inspection.routes(),
            (self.route,),
        )

    def test_state_initial(self):

        state = self.inspection.state_at(
            self.route, 0
        )

        self.assertEqual(
            state.instrumentation.program.value,
            40,
        )

        self.assertEqual(
            state.instrumentation.active_bank,
            0,
        )

        values = state.controller_values

        self.assertEqual(values[7].value, 100)
        self.assertEqual(values[11].value, 80)
        self.assertEqual(values[10].status, "unspecified")

    def test_measure_query(self):

        state = self.inspection.state_at_measure(
            self.route, 2
        )

        self.assertEqual(state.position.tick, 1920)

        self.assertEqual(
            state.instrumentation.program.value,
            41,
        )

    def test_fractional_position(self):

        tick = self.inspection.tick_at_measure(
            1, 2, Fraction(1, 4)
        )

        self.assertEqual(tick, 600)

    def test_reset_state(self):

        state = self.inspection.state_at(
            self.route, 2400
        )

        values = state.controller_values

        self.assertEqual(values[7].value, 100)

        self.assertEqual(
            values[11].status,
            "reset_uncertain",
        )

        self.assertEqual(
            values[11].declared.value, 100
        )

    def test_event_defaults(self):

        page = self.inspection.events()

        self.assertEqual(page.total_matches, 12)

        self.assertTrue(
            all(
                item.event.message_type
                not in ("note_on", "note_off")
                for item in page.events
            )
        )

    def test_include_notes(self):

        page = self.inspection.events(
            include_notes=True
        )

        self.assertEqual(page.total_matches, 14)

    def test_event_pagination(self):

        first = self.inspection.events(limit=5)

        self.assertEqual(len(first.events), 5)
        self.assertTrue(first.has_more)
        self.assertEqual(first.next_offset, 5)

        second = self.inspection.events(
            limit=5,
            offset=first.next_offset,
        )

        self.assertEqual(len(second.events), 5)

        third = self.inspection.events(
            limit=5,
            offset=second.next_offset,
        )

        self.assertEqual(len(third.events), 2)
        self.assertFalse(third.has_more)

        identities = [
            item.event.identity
            for page in (first, second, third)
            for item in page.events
        ]

        self.assertEqual(len(set(identities)), 12)

    def test_event_type_filter(self):

        page = self.inspection.events(
            message_types=("program_change",)
        )

        self.assertEqual(page.total_matches, 2)

    def test_controller_filter(self):

        page = self.inspection.events(
            route=self.route,
            controller=11,
        )

        self.assertEqual(page.total_matches, 2)

        self.assertEqual(
            [
                item.event.value("value")
                for item in page.events
            ],
            [80, 100],
        )

    def test_track_filter(self):

        page = self.inspection.events(
            track_index=0
        )

        self.assertEqual(page.total_matches, 3)

    def test_controller_history(self):

        history = self.inspection.controller_history(
            self.route, 11
        )

        self.assertEqual(len(history), 2)

        self.assertEqual(
            history[-1].declared.value,
            100,
        )

    def test_observations(self):

        warnings = self.inspection.observations()

        self.assertEqual(len(warnings), 1)

        self.assertEqual(
            warnings[0].category,
            "controller_reset",
        )

        self.assertEqual(warnings[0].tick, 2400)

        self.assertEqual(
            self.inspection.observations(
                through_tick=2399
            ),
            (),
        )

    def test_unsupported_format_two(self):

        mid = mido.MidiFile(type=2)
        mid.add_track()

        inspection = MidiInspection.from_midi(mid)

        self.assertFalse(
            inspection.summary()
            .chronology_available
        )

        with self.assertRaises(ValueError):
            inspection.events()

    def test_unsupported_smpte(self):

        mid = mido.MidiFile(
            type=0, ticks_per_beat=-6360
        )

        mid.add_track()

        inspection = MidiInspection.from_midi(mid)

        self.assertEqual(
            inspection.summary().timing_mode,
            "smpte",
        )

        self.assertFalse(
            inspection.summary()
            .chronology_available
        )

    def test_invalid_event_limits(self):

        for limit in (0, 1001):

            with self.assertRaises(ValueError):
                self.inspection.events(
                    limit=limit
                )

        with self.assertRaises(ValueError):
            self.inspection.events(offset=-1)

    def test_invalid_measure(self):

        with self.assertRaises(ValueError):
            self.inspection.tick_at_measure(3)

    def test_unknown_route(self):

        with self.assertRaises(ValueError):

            self.inspection.state_at(
                Route(99, 0), 0
            )

    def test_note_only_route(self):

        mid = mido.MidiFile(type=0)

        track = mid.add_track()

        track.append(
            mido.Message(
                "note_on",
                channel=5,
                note=60,
                velocity=90,
            )
        )

        inspection = MidiInspection.from_midi(mid)

        route = Route(None, 5)

        self.assertIn(
            route, inspection.routes()
        )

        state = inspection.state_at(route, 0)

        self.assertIsNone(
            state.instrumentation.program
        )

    def test_partial_measure_boundary(self):

        mid = mido.MidiFile(
            type=0, ticks_per_beat=480
        )

        track = mid.add_track()

        track.append(
            mido.MetaMessage(
                "end_of_track", time=600
            )
        )

        inspection = MidiInspection.from_midi(mid)

        with self.assertRaises(ValueError):
            inspection.tick_at_measure(1, 3)


if __name__ == "__main__":
    unittest.main()
