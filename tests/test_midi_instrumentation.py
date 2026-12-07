import unittest

import mido

from midi_studio.midi.inspection import inspect_midi

from midi_studio.midi.inspection.chronology import (
    build_chronology,
)

from midi_studio.midi.inspection.instrumentation import (
    Route,
    build_instrumentation,
)


def build(*tracks):
    mid = mido.MidiFile(
        type=1, ticks_per_beat=480
    )

    for messages in tracks:
        track = mid.add_track()
        track.extend(messages)

    return build_instrumentation(
        build_chronology(inspect_midi(mid))
    )


def cc(control, value, time=0, channel=0):
    return mido.Message(
        "control_change",
        control=control,
        value=value,
        time=time,
        channel=channel,
    )


def program(value, time=0, channel=0):
    return mido.Message(
        "program_change",
        program=value,
        time=time,
        channel=channel,
    )


def end(time=0):
    return mido.MetaMessage(
        "end_of_track", time=time
    )


class InstrumentationTests(unittest.TestCase):

    route = Route(None, 0)

    def test_unspecified_initial_state(self):

        index = build([end(480)])

        state = index.state_at(self.route, 0)

        self.assertIsNone(state.program)
        self.assertIsNone(state.active_bank)
        self.assertIsNone(state.pending_bank)

    def test_initial_program(self):

        index = build([
            program(40), end(480)
        ])

        state = index.state_at(self.route, 480)

        self.assertEqual(state.program.value, 40)
        self.assertEqual(
            state.program.identity, (0, 0)
        )
        self.assertIsNone(state.active_bank)

    def test_complete_bank_activation(self):

        index = build([
            cc(0, 2),
            cc(32, 5),
            program(40),
            end(480),
        ])

        state = index.state_at(self.route, 0)

        self.assertEqual(state.pending_bank, 261)
        self.assertEqual(state.active_bank, 261)
        self.assertEqual(state.program.value, 40)

    def test_partial_bank_remains_partial(self):

        index = build([
            cc(0, 2),
            program(40),
            end(480),
        ])

        state = index.state_at(self.route, 0)

        self.assertEqual(state.active_msb.value, 2)
        self.assertIsNone(state.active_lsb)
        self.assertIsNone(state.active_bank)

    def test_pending_bank_not_activated(self):

        index = build([
            cc(0, 0),
            cc(32, 0),
            program(40),
            cc(0, 2, time=480),
            program(41, time=480),
            end(480),
        ])

        before = index.state_at(self.route, 480)
        after = index.state_at(self.route, 960)

        self.assertEqual(before.active_bank, 0)
        self.assertEqual(before.pending_bank, 256)
        self.assertEqual(before.program.value, 40)

        self.assertEqual(after.active_bank, 256)
        self.assertEqual(after.program.value, 41)

    def test_program_before_bank(self):

        index = build([
            program(40),
            cc(0, 2),
            cc(32, 5),
            end(480),
        ])

        state = index.state_at(self.route, 0)

        self.assertIsNone(state.active_bank)
        self.assertEqual(state.pending_bank, 261)

    def test_repeated_program_preserved(self):

        index = build([
            program(40),
            program(40, time=480),
            end(),
        ])

        history = index.history(self.route)

        self.assertEqual(len(history), 2)
        self.assertEqual(
            history[-1].after.program.identity,
            (0, 1),
        )

    def test_same_tick_before_after(self):

        index = build([
            program(40),
            program(41),
            end(480),
        ])

        before = index.state_at_event(
            self.route, (0, 1)
        )

        after = index.state_at_event(
            self.route, (0, 1),
            inclusive=True,
        )

        self.assertEqual(before.program.value, 40)
        self.assertEqual(after.program.value, 41)
        self.assertEqual(index.ambiguities, ())

    def test_query_at_note_event(self):

        index = build([
            program(40),
            mido.Message(
                "note_on", note=60, velocity=80
            ),
            program(41),
            end(480),
        ])

        state = index.state_at_event(
            self.route, (0, 1)
        )

        self.assertEqual(state.program.value, 40)

    def test_channel_independence(self):

        index = build([
            program(40, channel=0),
            program(73, channel=1),
            end(480),
        ])

        self.assertEqual(
            index.state_at(Route(None, 0), 0)
            .program.value,
            40,
        )

        self.assertEqual(
            index.state_at(Route(None, 1), 0)
            .program.value,
            73,
        )

    def test_port_independence(self):

        index = build([
            mido.MetaMessage("midi_port", port=0),
            program(40),
            mido.MetaMessage("midi_port", port=2),
            program(73),
            end(480),
        ])

        self.assertEqual(
            index.state_at(Route(0, 0), 0)
            .program.value,
            40,
        )

        self.assertEqual(
            index.state_at(Route(2, 0), 0)
            .program.value,
            73,
        )

        self.assertIsNone(
            index.state_at(Route(None, 0), 0)
            .program
        )

    def test_shared_explicit_route(self):

        index = build(
            [
                mido.MetaMessage(
                    "midi_port", port=0
                ),
                program(40),
                end(480),
            ],
            [
                mido.MetaMessage(
                    "midi_port", port=0
                ),
                program(73, time=240),
                end(240),
            ],
        )

        route = Route(0, 0)

        self.assertEqual(
            index.state_at(route, 0).program.value,
            40,
        )

        self.assertEqual(
            index.state_at(route, 240).program.value,
            73,
        )

    def test_cross_track_program_ambiguity(self):

        index = build(
            [program(40), end(480)],
            [program(73), end(480)],
        )

        self.assertEqual(len(index.ambiguities), 1)

        self.assertEqual(
            index.ambiguities[0].reason,
            "cross_track_program",
        )

        self.assertEqual(
            index.state_at(self.route, 0)
            .program.value,
            73,
        )

        self.assertEqual(
            len(index.ambiguity_history(
                self.route, 480
            )),
            1,
        )

    def test_cross_track_bank_program_ambiguity(self):

        index = build(
            [cc(0, 2), end(480)],
            [program(40), end(480)],
        )

        self.assertEqual(
            index.ambiguities[0].reason,
            "cross_track_bank_program_order",
        )

    def test_identical_cross_track_programs(self):

        index = build(
            [program(40), end(480)],
            [program(40), end(480)],
        )

        self.assertEqual(index.ambiguities, ())

    def test_noninstrumentation_events(self):

        index = build([
            program(40),
            cc(7, 100),
            cc(11, 90),
            mido.Message(
                "sysex", data=(125, 1, 2)
            ),
            end(480),
        ])

        self.assertEqual(
            len(index.history(self.route)), 1
        )

        self.assertEqual(
            index.state_at(self.route, 480)
            .program.value,
            40,
        )

    def test_query_bounds(self):

        index = build([end(480)])

        for tick in (-1, 481):
            with self.assertRaises(ValueError):
                index.state_at(self.route, tick)

        with self.assertRaises(KeyError):
            index.state_at_event(
                self.route, (99, 99)
            )


if __name__ == "__main__":
    unittest.main()
