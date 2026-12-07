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
)

from midi_studio.midi.inspection.performance_state import (
    PerformanceKey,
    build_performance_state,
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

    return build_performance_state(
        build_chronology(inspect_midi(mid))
    )


class PerformanceStateTests(unittest.TestCase):

    route = Route(None, 0)

    def key(self, number):
        return ControllerKey(
            self.route, number
        )

    def performance(self, kind, note=None):
        return PerformanceKey(
            self.route, kind, note
        )

    def test_unspecified_controller(self):

        index = build([end(480)])

        result = index.controller_at(
            self.key(11), 0
        )

        self.assertEqual(
            result.status, "unspecified"
        )

        self.assertIsNone(result.value)

    def test_expression_reset_boundary(self):

        index = build([
            cc(11, 80),
            cc(121, 0, time=240),
            end(240),
        ])

        before = index.controller_at(
            self.key(11), 239
        )

        after = index.controller_at(
            self.key(11), 240
        )

        self.assertEqual(before.value, 80)

        self.assertEqual(
            after.status, "reset_uncertain"
        )

        self.assertIsNone(after.value)
        self.assertEqual(after.declared.value, 80)
        self.assertEqual(after.boundary.identity, (0, 1))

    def test_redeclaration_after_reset(self):

        index = build([
            cc(11, 80),
            cc(121, 0, time=240),
            cc(11, 95, time=120),
            end(120),
        ])

        result = index.controller_at(
            self.key(11), 480
        )

        self.assertEqual(result.status, "encoded")
        self.assertEqual(result.value, 95)

    def test_volume_preserved(self):

        index = build([
            cc(7, 100),
            cc(121, 0, time=240),
            end(240),
        ])

        self.assertEqual(
            index.controller_at(
                self.key(7), 480
            ).value,
            100,
        )

    def test_bank_preserved(self):

        index = build([
            cc(0, 2),
            cc(32, 5),
            cc(121, 0, time=240),
            end(240),
        ])

        self.assertEqual(
            index.controller_at(
                self.key(0), 480
            ).value,
            2,
        )

        self.assertEqual(
            index.controller_at(
                self.key(32), 480
            ).value,
            5,
        )

    def test_reset_channel_independence(self):

        index = build([
            cc(11, 80),
            cc(121, 0, channel=1),
            end(480),
        ])

        self.assertEqual(
            index.controller_at(
                self.key(11), 480
            ).value,
            80,
        )

    def test_reset_before_declaration_same_tick(self):

        index = build([
            cc(121, 0),
            cc(11, 90),
            end(),
        ])

        self.assertEqual(
            index.controller_at(
                self.key(11), 0
            ).value,
            90,
        )

    def test_reset_after_declaration_same_tick(self):

        index = build([
            cc(11, 90),
            cc(121, 0),
            end(),
        ])

        self.assertEqual(
            index.controller_at(
                self.key(11), 0
            ).status,
            "reset_uncertain",
        )

    def test_channel_mode_rejected_as_setting(self):

        index = build([
            cc(121, 0),
            end(),
        ])

        with self.assertRaises(ValueError):
            index.controller_at(
                self.key(121), 0
            )

    def test_pitchwheel_signed_values(self):

        index = build([
            mido.Message(
                "pitchwheel", pitch=-8192
            ),
            mido.Message(
                "pitchwheel", pitch=8191,
                time=240,
            ),
            end(240),
        ])

        key = self.performance("pitchwheel")

        self.assertEqual(
            index.performance_at(
                key, 0
            ).value,
            -8192,
        )

        self.assertEqual(
            index.performance_at(
                key, 480
            ).value,
            8191,
        )

        self.assertEqual(len(index.history(key)), 2)

    def test_pitchwheel_reset_boundary(self):

        index = build([
            mido.Message(
                "pitchwheel", pitch=500
            ),
            cc(121, 0, time=240),
            end(240),
        ])

        result = index.performance_at(
            self.performance("pitchwheel"),
            480,
        )

        self.assertEqual(
            result.status, "reset_uncertain"
        )

        self.assertEqual(result.declared.value, 500)

    def test_channel_pressure(self):

        index = build([
            mido.Message(
                "aftertouch", value=45
            ),
            end(480),
        ])

        result = index.performance_at(
            self.performance("aftertouch"),
            480,
        )

        self.assertEqual(result.value, 45)

    def test_polyphonic_pressure_independence(self):

        index = build([
            mido.Message(
                "polytouch", note=60, value=25
            ),
            mido.Message(
                "polytouch", note=64, value=90
            ),
            end(),
        ])

        self.assertEqual(
            index.performance_at(
                self.performance("polytouch", 60),
                0,
            ).value,
            25,
        )

        self.assertEqual(
            index.performance_at(
                self.performance("polytouch", 64),
                0,
            ).value,
            90,
        )

    def test_sysex_boundary(self):

        index = build([
            cc(7, 100),
            mido.Message(
                "sysex", data=(125, 1, 2),
                time=240,
            ),
            end(240),
        ])

        result = index.controller_at(
            self.key(7), 480
        )

        self.assertEqual(
            result.status, "sysex_uncertain"
        )

        self.assertEqual(result.declared.value, 100)

    def test_sysex_redeclaration(self):

        index = build([
            mido.Message(
                "sysex", data=(125, 1, 2)
            ),
            cc(11, 100),
            end(),
        ])

        self.assertEqual(
            index.controller_at(
                self.key(11), 0
            ).value,
            100,
        )

    def test_explicit_sysex_port_independence(self):

        index = build([
            mido.MetaMessage("midi_port", port=0),
            cc(7, 100),
            mido.MetaMessage("midi_port", port=2),
            mido.Message(
                "sysex", data=(125, 1, 2)
            ),
            end(),
        ])

        result = index.controller_at(
            ControllerKey(Route(0, 0), 7),
            0,
        )

        self.assertEqual(result.value, 100)

    def test_cross_track_pressure_ambiguity(self):

        index = build(
            [
                mido.Message(
                    "aftertouch", value=30
                ),
                end(),
            ],
            [
                mido.Message(
                    "aftertouch", value=60
                ),
                end(),
            ],
        )

        self.assertEqual(
            len(index.ambiguities), 1
        )

        self.assertEqual(
            index.ambiguities[0].values,
            (30, 60),
        )

    def test_invalid_queries(self):

        index = build([end(480)])

        with self.assertRaises(ValueError):
            index.controller_at(
                self.key(7), 481
            )

        with self.assertRaises(ValueError):
            self.performance("polytouch")

        with self.assertRaises(ValueError):
            self.performance("pitchwheel", 60)


if __name__ == "__main__":
    unittest.main()
