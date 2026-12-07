import unittest

import mido

from midi_studio.midi.inspection.session import (
    MidiInspection,
)

from midi_studio.midi.inspection.report import (
    build_report,
)

from midi_studio.midi.inspection.markdown_report import (
    render_inspection_markdown,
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


def render(*tracks, midi_type=1):

    mid = mido.MidiFile(
        type=midi_type,
        ticks_per_beat=480,
    )

    for messages in tracks:

        track = mid.add_track()
        track.extend(messages)

    inspection = MidiInspection.from_midi(mid)

    return render_inspection_markdown(
        build_report(inspection)
    )


class InspectionMarkdownTests(unittest.TestCase):

    def test_required_sections(self):

        text = render([program(40)])

        for heading in (
            "# MIDI Inspection",
            "## File structure",
            "## Instrumentation",
            "## Performance preparation",
            "## Observations",
            "## Interpretation notes",
        ):

            self.assertIn(heading, text)

    def test_program_declaration(self):

        text = render([
            program(40),
            program(41, 480),
        ])

        self.assertIn(
            "| 1 | Unspecified | 40, 41 | 2 | 1 | 0 |",
            text,
        )

    def test_unspecified_program(self):

        text = render([cc(7, 100)])

        self.assertIn("Not specified", text)

    def test_controller_inventory(self):

        text = render([
            cc(7, 100),
            cc(11, 80),
            cc(11, 90, 480),
        ])

        self.assertIn(
            "| 11 | Expression | 2 |",
            text,
        )

        self.assertIn(
            "| 11 | Expression | 2 | 1 | 80–90 |",
            text,
        )

    def test_repeated_controller_values(self):

        text = render([
            cc(11, 80),
            cc(11, 80, 480),
        ])

        self.assertIn(
            "| Repeated controller values | 1 |",
            text,
        )

        self.assertIn(
            "not necessarily redundant",
            text,
        )

    def test_reset_information(self):

        text = render([
            cc(11, 80),
            cc(121, 0, 480),
            mido.MetaMessage(
                "end_of_track", time=480
            ),
        ])

        self.assertIn(
            "**Information — Controller reset**",
            text,
        )

        self.assertIn(
            "Measure 1, beat 2",
            text,
        )

    def test_terminal_beat_position(self):

        text = render([
            cc(11, 80),
            cc(121, 0, 480),
        ])

        self.assertIn(
            "Measure 1, end of beat 1",
            text,
        )

        self.assertNotIn(
            "beat 1 + 1;",
            text,
        )

    def test_terminal_measure_position(self):

        text = render([
            cc(11, 80),
            cc(121, 0, 1920),
        ])

        self.assertIn(
            "Measure 1, end of beat 4",
            text,
        )

        self.assertNotIn(
            "Measure 1, beat 5",
            text,
        )

    def test_fractional_beat_position(self):

        text = render([
            cc(11, 80),
            cc(121, 0, 720),
            mido.MetaMessage(
                "end_of_track", time=480
            ),
        ])

        self.assertIn(
            "Measure 1, beat 2 + 1/2",
            text,
        )

    def test_cross_track_caution(self):

        text = render(
            [program(40)],
            [program(73)],
        )

        self.assertIn(
            "**Caution — Potential "
            "instrumentation ambiguity**",
            text,
        )

    def test_channel_mode_not_value_change(self):

        text = render([
            cc(121, 0),
            cc(121, 1, 480),
        ])

        self.assertIn(
            "| 121 | Reset all controllers "
            "| 2 | — | 0–1 |",
            text,
        )

    def test_empty_controller_inventory(self):

        text = render([program(40)])

        self.assertIn(
            "No controller instructions were found.",
            text,
        )

    def test_unsupported_chronology(self):

        text = render(
            [cc(7, 100)],
            midi_type=2,
        )

        self.assertIn(
            "Combined instrumentation histories "
            "are unavailable.",
            text,
        )

        self.assertIn(
            "| Controller declarations | 1 |",
            text,
        )

        self.assertNotIn(
            "| Repeated controller values | 0 |",
            text,
        )

    def test_aftertouch(self):

        text = render([
            mido.Message(
                "aftertouch", value=2
            ),
        ])

        self.assertIn(
            "| Channel pressure instructions | 1 |",
            text,
        )

    def test_explicit_port(self):

        text = render([
            mido.MetaMessage("midi_port", port=0),
            program(40),
        ])

        self.assertIn(
            "#### Channel 1, port 0",
            text,
        )

    def test_deterministic_output(self):

        messages = [
            program(40),
            cc(7, 100),
            cc(11, 80, 480),
        ]

        self.assertEqual(
            render(messages),
            render(messages),
        )

    def test_duration_format(self):

        text = render([
            mido.MetaMessage(
                "end_of_track", time=1920
            ),
        ])

        self.assertIn(
            "| Duration | 0:02.000 |",
            text,
        )

    def test_no_observations(self):

        text = render([program(40)])

        self.assertIn(
            "No additional observations",
            text,
        )


if __name__ == "__main__":
    unittest.main()
