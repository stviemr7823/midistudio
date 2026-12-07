import unittest

import mido

from midi_studio.midi.inspection.session import (
    MidiInspection,
)

from midi_studio.midi.inspection.report import (
    build_report,
    controller_name,
)


def cc(number, value, time=0):
    return mido.Message(
        "control_change",
        control=number,
        value=value,
        time=time,
    )


def program(value, time=0):
    return mido.Message(
        "program_change",
        program=value,
        time=time,
    )


def build(*tracks, midi_type=1):

    mid = mido.MidiFile(
        type=midi_type,
        ticks_per_beat=480,
    )

    for messages in tracks:

        track = mid.add_track()
        track.extend(messages)

    return build_report(
        MidiInspection.from_midi(mid)
    )


class InspectionReportTests(unittest.TestCase):

    def test_initial_volume_not_automation(self):

        report = build([
            cc(7, 100),
        ])

        profile = report.routes[0].controllers[0]

        self.assertEqual(profile.declarations, 1)
        self.assertEqual(profile.changed_values, 0)
        self.assertFalse(profile.varying)

        self.assertEqual(
            report.volume_varying_routes, 0
        )

    def test_expression_changes(self):

        report = build([
            cc(11, 80),
            cc(11, 80, 120),
            cc(11, 100, 120),
        ])

        profile = report.routes[0].controllers[0]

        self.assertEqual(profile.declarations, 3)
        self.assertEqual(profile.changed_values, 1)
        self.assertEqual(profile.repeated_values, 1)

        self.assertEqual(
            (profile.minimum, profile.maximum),
            (80, 100),
        )

        self.assertEqual(
            report.expression_varying_routes, 1
        )

    def test_program_declarations_and_changes(self):

        report = build([
            program(40),
            program(40, 120),
            program(41, 120),
            program(40, 120),
        ])

        profile = report.routes[0].instrumentation

        self.assertEqual(profile.declarations, 4)
        self.assertEqual(profile.program_changes, 2)
        self.assertEqual(profile.programs, (40, 41))
        self.assertEqual(profile.initial_program, 40)
        self.assertEqual(profile.final_program, 40)

    def test_bank_change(self):

        report = build([
            cc(0, 0),
            cc(32, 0),
            program(40),
            cc(0, 2, 120),
            program(40),
        ])

        profile = report.routes[0].instrumentation

        self.assertEqual(profile.program_changes, 0)
        self.assertEqual(profile.bank_changes, 1)

    def test_pending_bank_not_active_change(self):

        report = build([
            cc(0, 0),
            cc(32, 0),
            program(40),
            cc(0, 2, 120),
        ])

        self.assertEqual(
            report.routes[0]
            .instrumentation.bank_changes,
            0,
        )

    def test_positive_note_onsets_only(self):

        report = build([
            mido.Message(
                "note_on", note=60, velocity=80
            ),
            mido.Message(
                "note_on", note=60, velocity=0,
                time=120,
            ),
            mido.Message(
                "note_off", note=62,
                time=120,
            ),
        ])

        self.assertEqual(
            report.routes[0].note_onsets, 1
        )

    def test_reset_classification(self):

        report = build([
            cc(11, 80),
            cc(121, 0, 120),
        ])

        observation = report.observations[0]

        self.assertEqual(
            observation.classification,
            "information",
        )

        self.assertEqual(
            observation.title,
            "Controller reset",
        )

    def test_conflict_classification(self):

        report = build(
            [program(40)],
            [program(73)],
        )

        self.assertEqual(
            report.observations[0].classification,
            "caution",
        )

    def test_sysex_classification(self):

        report = build([
            mido.Message(
                "sysex", data=(125, 1, 2)
            ),
        ])

        self.assertEqual(
            report.observations[0].classification,
            "limitation",
        )

    def test_channel_mode_not_automation(self):

        report = build([
            cc(121, 0),
            cc(121, 1, 120),
        ])

        profile = report.routes[0].controllers[0]

        self.assertTrue(profile.channel_mode)
        self.assertFalse(profile.varying)

    def test_track_membership(self):

        report = build(
            [program(40)],
            [cc(7, 100)],
        )

        self.assertEqual(
            report.routes[0].track_indices,
            (0, 1),
        )

    def test_pressure_count(self):

        report = build([
            mido.Message(
                "aftertouch", value=2
            ),
            mido.Message(
                "polytouch", note=60, value=4
            ),
            mido.Message(
                "pitchwheel", pitch=-100
            ),
        ])

        route = report.routes[0]

        self.assertEqual(route.aftertouch_count, 1)
        self.assertEqual(route.polytouch_count, 1)
        self.assertEqual(route.pitchwheel_count, 1)

    def test_controller_name_fallback(self):

        self.assertEqual(
            controller_name(7),
            "Volume",
        )

        self.assertEqual(
            controller_name(85),
            "Controller 85",
        )

    def test_unsupported_chronology(self):

        report = build(
            [cc(7, 100)],
            midi_type=2,
        )

        self.assertFalse(
            report.summary.chronology_available
        )

        self.assertEqual(report.routes, ())

        self.assertEqual(
            report.controller_declarations, 1
        )

        self.assertTrue(report.limitations)

    def test_note_only_route(self):

        report = build([
            mido.Message(
                "note_on",
                channel=4,
                note=60,
                velocity=80,
            ),
        ])

        profile = report.routes[0]

        self.assertEqual(profile.display_channel, 5)

        self.assertIsNone(
            profile.instrumentation.initial_program
        )

        self.assertEqual(profile.controllers, ())


if __name__ == "__main__":
    unittest.main()
