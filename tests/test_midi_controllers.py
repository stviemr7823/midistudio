import unittest

import mido

from midi_studio.midi.inspection import inspect_midi

from midi_studio.midi.inspection.chronology import (
    build_chronology,
)

from midi_studio.midi.inspection.instrumentation import (
    Route,
)

from midi_studio.midi.inspection.controllers import (
    ControllerKey,
    build_controllers,
)


def cc(control, value, time=0, channel=0):
    return mido.Message(
        "control_change",
        control=control,
        value=value,
        time=time,
        channel=channel,
    )


def end(time=0):
    return mido.MetaMessage(
        "end_of_track", time=time
    )


def build(*tracks):
    mid = mido.MidiFile(
        type=1, ticks_per_beat=480
    )

    for messages in tracks:
        track = mid.add_track()
        track.extend(messages)

    return build_controllers(
        build_chronology(inspect_midi(mid))
    )


class ControllerTests(unittest.TestCase):

    route = Route(None, 0)

    def key(self, number):
        return ControllerKey(
            self.route, number
        )

    def test_unspecified_value(self):
        index = build([end(480)])

        self.assertIsNone(
            index.last_declared_at(
                self.key(7), 0
            )
        )

    def test_delayed_declaration(self):
        index = build([
            cc(7, 90, time=240),
            end(240),
        ])

        self.assertIsNone(
            index.last_declared_at(
                self.key(7), 239
            )
        )

        value = index.last_declared_at(
            self.key(7), 240
        )

        self.assertEqual(value.value, 90)
        self.assertEqual(value.identity, (0, 0))

    def test_prevailing_declaration(self):
        index = build([
            cc(11, 80),
            cc(11, 100, time=480),
            end(480),
        ])

        self.assertEqual(
            index.last_declared_at(
                self.key(11), 479
            ).value,
            80,
        )

        self.assertEqual(
            index.last_declared_at(
                self.key(11), 960
            ).value,
            100,
        )

    def test_repeated_values_preserved(self):
        index = build([
            cc(11, 80),
            cc(11, 80, time=120),
            cc(11, 90, time=120),
            end(),
        ])

        history = index.histories[self.key(11)]

        self.assertEqual(history.count, 3)
        self.assertEqual(history.repeated_count, 1)
        self.assertEqual(history.value_range, (80, 90))

    def test_independent_controllers(self):
        index = build([
            cc(7, 100),
            cc(11, 80),
            cc(10, 64),
            end(),
        ])

        values = index.declared_values_at(
            self.route, 0
        )

        self.assertEqual(
            {
                number: value.value
                for number, value in values.items()
            },
            {7: 100, 10: 64, 11: 80},
        )

    def test_channel_independence(self):
        index = build([
            cc(7, 80, channel=0),
            cc(7, 100, channel=1),
            end(),
        ])

        value = index.last_declared_at(
            ControllerKey(Route(None, 1), 7),
            0,
        )

        self.assertEqual(value.value, 100)

    def test_port_independence(self):
        index = build([
            cc(7, 50),
            mido.MetaMessage("midi_port", port=0),
            cc(7, 80),
            mido.MetaMessage("midi_port", port=2),
            cc(7, 100),
            end(),
        ])

        for port, expected in (
            (None, 50), (0, 80), (2, 100)
        ):
            key = ControllerKey(
                Route(port, 0), 7
            )

            self.assertEqual(
                index.last_declared_at(
                    key, 0
                ).value,
                expected,
            )

    def test_same_tick_before_after(self):
        index = build([
            cc(11, 80),
            cc(11, 100),
            end(480),
        ])

        before = index.last_declared_at_event(
            self.key(11), (0, 1)
        )

        after = index.last_declared_at_event(
            self.key(11), (0, 1),
            inclusive=True,
        )

        self.assertEqual(before.value, 80)
        self.assertEqual(after.value, 100)

    def test_query_at_note_event(self):
        index = build([
            cc(11, 80),
            mido.Message(
                "note_on", note=60, velocity=90
            ),
            cc(11, 100),
            end(),
        ])

        value = index.last_declared_at_event(
            self.key(11), (0, 1)
        )

        self.assertEqual(value.value, 80)

    def test_interval_inclusive(self):
        index = build([
            cc(7, 80),
            cc(7, 90, time=240),
            cc(7, 100, time=240),
            end(),
        ])

        found = index.instructions_between(
            self.key(7), 240, 480
        )

        self.assertEqual(
            [item.declared.value for item in found],
            [90, 100],
        )

    def test_empty_interval(self):
        index = build([
            cc(7, 80),
            end(480),
        ])

        self.assertEqual(
            index.instructions_between(
                self.key(7), 100, 200
            ),
            (),
        )

    def test_bank_declarations_preserved(self):
        index = build([
            cc(0, 2),
            cc(32, 5),
            end(),
        ])

        self.assertEqual(
            index.last_declared_at(
                self.key(0), 0
            ).value,
            2,
        )

        self.assertEqual(
            index.last_declared_at(
                self.key(32), 0
            ).value,
            5,
        )

    def test_all_controller_numbers(self):
        index = build([
            cc(number, 64)
            for number in range(128)
        ])

        self.assertEqual(
            len(index.histories), 128
        )

        self.assertEqual(
            len(index.declared_values_at(
                self.route, 0
            )),
            120,
        )

    def test_channel_mode_not_setting(self):
        index = build([
            cc(7, 100),
            cc(123, 0),
            end(),
        ])

        self.assertNotIn(
            123,
            index.declared_values_at(
                self.route, 0
            ),
        )

        self.assertEqual(
            len(index.history(self.key(123))), 1
        )

    def test_reset_is_historical_instruction(self):
        index = build([
            cc(11, 80),
            cc(121, 0, time=240),
            end(240),
        ])

        # Reset interpretation belongs to MI04.3.
        self.assertEqual(
            index.last_declared_at(
                self.key(11), 480
            ).value,
            80,
        )

        self.assertEqual(
            len(index.history(self.key(121))), 1
        )

        self.assertNotIn(
            121,
            index.declared_values_at(
                self.route, 480
            ),
        )

    def test_cross_track_conflict(self):
        index = build(
            [cc(11, 80), end()],
            [cc(11, 100), end()],
        )

        self.assertEqual(len(index.ambiguities), 1)

        self.assertEqual(
            index.ambiguities[0].values,
            (80, 100),
        )

    def test_same_track_override(self):
        index = build([
            cc(11, 80),
            cc(11, 100),
            end(),
        ])

        self.assertEqual(index.ambiguities, ())

    def test_cross_track_final_agreement(self):
        index = build(
            [cc(11, 80), cc(11, 100), end()],
            [cc(11, 100), end()],
        )

        self.assertEqual(index.ambiguities, ())

    def test_unrelated_messages(self):
        index = build([
            mido.Message("program_change", program=40),
            mido.Message("pitchwheel", pitch=300),
            end(),
        ])

        self.assertEqual(len(index.histories), 0)

    def test_invalid_queries(self):
        index = build([end(480)])

        for tick in (-1, 481):
            with self.assertRaises(ValueError):
                index.last_declared_at(
                    self.key(7), tick
                )

        with self.assertRaises(ValueError):
            index.instructions_between(
                self.key(7), 300, 200
            )

        with self.assertRaises(KeyError):
            index.last_declared_at_event(
                self.key(7), (99, 99)
            )

        with self.assertRaises(ValueError):
            self.key(128)


if __name__ == "__main__":
    unittest.main()
