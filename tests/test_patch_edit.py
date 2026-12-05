"""General MIDI patch editing and preservation witnesses."""

import tempfile
import unittest
from pathlib import Path

import mido

from midi_studio.midi.patch_edit import (
    substitute_program,
    set_channel_patch,
)
from midi_studio.midi.working_copy import WorkingMidi


def is_patch_event(message, channel):
    return (
        getattr(message, "channel", None) == channel
        and (
            message.type == "program_change"
            or (
                message.type == "control_change"
                and message.control in (0, 32)
            )
        )
    )


def event_witness(midi, excluded_channel=None):
    """Track-qualified absolute event representation."""
    result = []

    for index, track in enumerate(midi.tracks):
        tick = 0

        for message in track:
            tick += message.time

            if is_patch_event(message, excluded_channel):
                continue

            result.append((
                index,
                tick,
                message.copy(time=0),
            ))

    return result


def patch_witness(midi, channel):
    return [
        (index, tick, message)
        for index, tick, message in event_witness(midi)
        if is_patch_event(message, channel)
    ]


def specimen():
    midi = mido.MidiFile(type=1, ticks_per_beat=480)

    conductor = midi.add_track("Conductor")
    conductor.append(mido.MetaMessage(
        "set_tempo", tempo=500000, time=0
    ))
    conductor.append(mido.MetaMessage(
        "time_signature", numerator=3,
        denominator=4, time=0
    ))
    conductor.append(mido.MetaMessage(
        "key_signature", key="Eb", time=0
    ))
    conductor.append(mido.MetaMessage(
        "set_tempo", tempo=600000, time=960
    ))
    conductor.append(mido.MetaMessage(
        "end_of_track", time=480
    ))

    first = midi.add_track("First instrument")

    first.extend([
        mido.Message(
            "control_change", channel=2,
            control=0, value=4, time=0
        ),
        mido.Message(
            "control_change", channel=2,
            control=32, value=5, time=0
        ),
        mido.Message(
            "program_change", channel=2,
            program=40, time=12
        ),
        mido.Message(
            "control_change", channel=2,
            control=7, value=90, time=3
        ),
        mido.Message(
            "control_change", channel=2,
            control=10, value=45, time=0
        ),
        mido.Message(
            "note_on", channel=2,
            note=60, velocity=80, time=5
        ),
        mido.Message(
            "control_change", channel=2,
            control=64, value=127, time=120
        ),
        mido.Message(
            "note_off", channel=2,
            note=60, time=360
        ),
        mido.Message(
            "program_change", channel=2,
            program=41, time=20
        ),
        mido.Message(
            "note_on", channel=2,
            note=64, velocity=72, time=10
        ),
        mido.Message(
            "note_on", channel=2,
            note=64, velocity=0, time=480
        ),
        mido.Message(
            "control_change", channel=2,
            control=64, value=0, time=0
        ),
        mido.MetaMessage(
            "end_of_track", time=48
        ),
    ])

    second = midi.add_track("Second instrument")

    second.extend([
        mido.Message(
            "program_change", channel=5,
            program=42, time=0
        ),
        mido.Message(
            "note_on", channel=5,
            note=48, velocity=75, time=0
        ),
        mido.Message(
            "note_off", channel=5,
            note=48, time=960
        ),
        mido.MetaMessage(
            "end_of_track", time=0
        ),
    ])

    return midi


class PatchEditingTests(unittest.TestCase):

    def test_preserves_all_nonpatch_events(self):
        midi = specimen()
        before = event_witness(midi, 2)

        substitute_program(midi, 2, 71)

        self.assertEqual(
            event_witness(midi, 2), before
        )
        self.assertEqual(midi.type, 1)
        self.assertEqual(midi.ticks_per_beat, 480)
        self.assertEqual(len(midi.tracks), 3)

    def test_single_consistent_program(self):
        midi = specimen()

        substitute_program(midi, 2, 71)

        events = patch_witness(midi, 2)

        self.assertEqual(len(events), 3)
        self.assertEqual(
            [message.type for _, _, message in events],
            ["control_change",
             "control_change",
             "program_change"],
        )
        self.assertEqual(
            [tick for _, tick, _ in events],
            [0, 0, 0],
        )
        self.assertEqual(events[0][2].control, 0)
        self.assertEqual(events[0][2].value, 0)
        self.assertEqual(events[1][2].control, 32)
        self.assertEqual(events[1][2].value, 0)
        self.assertEqual(events[2][2].program, 71)

    def test_other_channel_unchanged(self):
        midi = specimen()
        before = patch_witness(midi, 5)

        substitute_program(midi, 2, 71)

        self.assertEqual(
            patch_witness(midi, 5), before
        )

    def test_channel_without_initial_program(self):
        midi = mido.MidiFile(type=0)
        track = midi.add_track()

        track.append(mido.Message(
            "note_on", channel=3,
            note=67, velocity=90, time=0
        ))
        track.append(mido.Message(
            "note_off", channel=3,
            note=67, time=480
        ))

        before = event_witness(midi, 3)

        substitute_program(midi, 3, 73)

        self.assertEqual(
            event_witness(midi, 3), before
        )
        self.assertEqual(track[2].program, 73)
        self.assertEqual(track[3].type, "note_on")

    def test_shared_channel_across_tracks(self):
        midi = specimen()

        track = midi.add_track("Shared channel")
        track.extend([
            mido.Message(
                "program_change", channel=2,
                program=68, time=240
            ),
            mido.Message(
                "note_on", channel=2,
                note=72, velocity=60, time=20
            ),
            mido.Message(
                "note_off", channel=2,
                note=72, time=80
            ),
        ])

        before = event_witness(midi, 2)

        substitute_program(midi, 2, 71)

        self.assertEqual(
            event_witness(midi, 2), before
        )
        self.assertEqual(
            len(patch_witness(midi, 2)), 3
        )

    def test_percussion_rejected(self):
        midi = specimen()
        before = event_witness(midi)

        with self.assertRaises(ValueError):
            substitute_program(midi, 9, 40)

        self.assertEqual(event_witness(midi), before)

    def test_unoccupied_channel_rejected(self):
        midi = specimen()
        before = event_witness(midi)

        with self.assertRaises(ValueError):
            substitute_program(midi, 12, 40)

        self.assertEqual(event_witness(midi), before)

    def test_invalid_selections_rejected(self):
        for channel, program in (
            (-1, 40),
            (16, 40),
            (2, -1),
            (2, 128),
            (2, 40.5),
            (True, 40),
        ):
            with self.subTest(
                channel=channel, program=program
            ):
                with self.assertRaises(ValueError):
                    substitute_program(
                        specimen(), channel, program
                    )

    def test_program_boundaries(self):
        for program in (0, 127):
            midi = specimen()
            substitute_program(midi, 2, program)

            self.assertEqual(
                patch_witness(midi, 2)[-1][2].program,
                program,
            )

    def test_independent_sequences_rejected(self):
        midi = specimen()
        midi.type = 2

        with self.assertRaises(ValueError):
            substitute_program(midi, 2, 40)

    def test_repeated_selection_is_stable(self):
        midi = specimen()

        substitute_program(midi, 2, 71)
        before = event_witness(midi)

        substitute_program(midi, 2, 71)

        self.assertEqual(event_witness(midi), before)

    def test_working_document_transaction(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "specimen.mid"
            specimen().save(str(source))

            original = source.read_bytes()

            with WorkingMidi(source) as document:
                before = event_witness(
                    mido.MidiFile(
                        str(document.working_path)
                    ), 2
                )

                self.assertTrue(
                    set_channel_patch(document, 2, 71)
                )
                self.assertEqual(document.revision, 1)
                self.assertTrue(document.dirty)

                revised = mido.MidiFile(
                    str(document.working_path)
                )

                self.assertEqual(
                    event_witness(revised, 2), before
                )

                self.assertFalse(
                    set_channel_patch(document, 2, 71)
                )
                self.assertEqual(document.revision, 1)

                self.assertEqual(
                    source.read_bytes(), original
                )

                document.revert()
                self.assertFalse(document.dirty)

                self.assertEqual(
                    document.working_path.read_bytes(),
                    original,
                )

    def test_rejected_edit_preserves_working_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "specimen.mid"
            specimen().save(str(source))

            with WorkingMidi(source) as document:
                before = document.fingerprint

                with self.assertRaises(ValueError):
                    set_channel_patch(document, 12, 71)

                self.assertEqual(document.revision, 0)
                self.assertEqual(
                    document.fingerprint, before
                )
                self.assertFalse(document.dirty)


if __name__ == "__main__":
    unittest.main()
