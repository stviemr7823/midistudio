from dataclasses import FrozenInstanceError

import mido
import unittest

from midi_studio.midi.inspection import (
    inspect_midi,
    iter_events,
    chronological_events,
    message_counts,
    controller_counts,
)


class MidiInventoryTests(unittest.TestCase):

    def test_shared_edit_event_lookup(self):
        from midi_studio.midi.inspection.inventory import event_at
        from midi_studio.midi.inspection.controller_edit import _event_at as controller_lookup
        from midi_studio.midi.inspection.program_edit import _event_at as program_lookup

        inventory = inspect_midi(self.specimen())
        self.assertIs(controller_lookup, event_at)
        self.assertIs(program_lookup, event_at)
        for track_index, track in enumerate(inventory.tracks):
            for event_index, event in enumerate(track.events):
                self.assertIs(event_at(inventory, (track_index, event_index)), event)
        for identity in ((-1, 0), (len(inventory.tracks), 0),
                         (0, -1), (0, len(inventory.tracks[0].events))):
            with self.subTest(identity=identity):
                with self.assertRaisesRegex(RuntimeError, "Selected MIDI event no longer exists"):
                    event_at(inventory, identity)


    def specimen(self):
        mid = mido.MidiFile(type=1, ticks_per_beat=480)

        conductor = mido.MidiTrack()
        mid.tracks.append(conductor)

        conductor.extend([
            mido.MetaMessage(
                "track_name", name="Conductor"
            ),
            mido.MetaMessage(
                "set_tempo", tempo=500000
            ),
            mido.MetaMessage(
                "set_tempo", tempo=500000
            ),
            mido.MetaMessage(
                "set_tempo", tempo=750000, time=480
            ),
            mido.MetaMessage("end_of_track"),
        ])

        part = mido.MidiTrack()
        mid.tracks.append(part)

        part.extend([
            mido.MetaMessage("midi_port", port=2),
            mido.Message(
                "control_change",
                channel=0, control=0, value=1,
            ),
            mido.Message(
                "control_change",
                channel=0, control=32, value=5,
            ),
            mido.Message(
                "program_change",
                channel=0, program=40,
            ),
            mido.Message(
                "note_on", channel=0,
                note=60, velocity=90,
            ),
            mido.Message(
                "control_change",
                channel=0, control=11,
                value=100, time=120,
            ),
            mido.Message(
                "note_on", channel=0,
                note=60, velocity=0, time=360,
            ),
            mido.Message(
                "program_change",
                channel=0, program=41,
            ),
            mido.Message(
                "pitchwheel",
                channel=0, pitch=-200,
            ),
            mido.Message(
                "sysex", data=(125, 1, 2),
            ),
            mido.MetaMessage(
                "sequencer_specific", data=(1, 2, 3),
            ),
            mido.MetaMessage("end_of_track"),
        ])

        return mid

    def test_complete_inventory(self):
        mid = self.specimen()
        inv = inspect_midi(mid)

        self.assertEqual(inv.track_count, 2)
        self.assertEqual(inv.event_count, 17)
        self.assertEqual(inv.midi_format, 1)
        self.assertEqual(inv.timing_division, 480)
        self.assertEqual(inv.timing_mode, "ppqn")

        self.assertEqual(
            message_counts(inv)["set_tempo"], 3
        )
        self.assertEqual(
            message_counts(inv)["program_change"], 2
        )
        self.assertEqual(
            controller_counts(inv),
            {0: 1, 32: 1, 11: 1},
        )

    def test_event_identity_and_ticks(self):
        inv = inspect_midi(self.specimen())
        event = inv.tracks[1].events[6]

        self.assertEqual(event.identity, (1, 6))
        self.assertEqual(event.absolute_tick, 480)
        self.assertEqual(event.delta_ticks, 360)
        self.assertEqual(event.channel, 0)
        self.assertEqual(event.midi_port, 2)
        self.assertEqual(event.message_type, "note_on")
        self.assertEqual(event.value("velocity"), 0)

    def test_payload_preservation(self):
        inv = inspect_midi(self.specimen())
        events = list(iter_events(inv))

        sysex = next(
            e for e in events
            if e.message_type == "sysex"
        )

        self.assertEqual(
            sysex.value("data"), (125, 1, 2)
        )
        self.assertIsNone(sysex.channel)
        self.assertFalse(sysex.is_meta)

        seq = next(
            e for e in events
            if e.message_type == "sequencer_specific"
        )

        self.assertEqual(
            seq.value("data"), (1, 2, 3)
        )
        self.assertTrue(seq.is_meta)

    def test_no_invented_defaults(self):
        mid = mido.MidiFile(type=0)
        mid.add_track()

        inv = inspect_midi(mid)

        self.assertEqual(inv.event_count, 0)
        self.assertEqual(message_counts(inv), {})

    def test_chronological_order(self):
        inv = inspect_midi(self.specimen())
        events = chronological_events(inv)

        keys = [
            (
                e.absolute_tick,
                e.track_index,
                e.event_index,
            )
            for e in events
        ]

        self.assertEqual(keys, sorted(keys))
        self.assertEqual(len(events), inv.event_count)

    def test_format_two(self):
        mid = mido.MidiFile(type=2)
        mid.add_track()
        mid.add_track()

        inv = inspect_midi(mid)
        self.assertEqual(inv.track_count, 2)

        with self.assertRaises(ValueError):
            chronological_events(inv)

    def test_immutable_record(self):
        inv = inspect_midi(self.specimen())
        event = inv.tracks[0].events[0]

        with self.assertRaises(FrozenInstanceError):
            event.absolute_tick = 99

    def test_nonmutation(self):
        mid = self.specimen()
        before = [
            [msg.dict() for msg in track]
            for track in mid.tracks
        ]

        inspect_midi(mid)

        after = [
            [msg.dict() for msg in track]
            for track in mid.tracks
        ]

        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
