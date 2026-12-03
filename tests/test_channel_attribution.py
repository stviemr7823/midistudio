import tempfile
import unittest
import wave

from pathlib import Path

import mido
import numpy as np

from midi_studio.midi.channel_isolation import (
    inventory,isolate,verify,event_records,
)

from midi_studio.audio.channel_attribution import (
    select_channels,measure_source,comparison,
)


class ChannelAttributionTests(unittest.TestCase):

    def setUp(self):

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

        self.mid = mido.MidiFile(
            type=1,ticks_per_beat=480
        )

        self.mid.tracks.append(mido.MidiTrack([
            mido.MetaMessage(
                "set_tempo",tempo=500000,time=0
            ),
            mido.MetaMessage(
                "set_tempo",tempo=750000,time=480
            ),
            mido.MetaMessage(
                "end_of_track",time=1440
            ),
        ]))

        for channel in (0,1):

            self.mid.tracks.append(mido.MidiTrack([
                mido.Message(
                    "program_change",
                    channel=channel,
                    program=40+channel,
                    time=0,
                ),
                mido.Message(
                    "control_change",
                    channel=channel,
                    control=64,value=127,time=0,
                ),
                mido.Message(
                    "note_on",
                    channel=channel,
                    note=60+channel,
                    velocity=80,time=120,
                ),
                mido.Message(
                    "pitchwheel",
                    channel=channel,
                    pitch=100,time=240,
                ),
                mido.Message(
                    "note_on",
                    channel=channel,
                    note=60+channel,
                    velocity=0,time=120,
                ),
                mido.Message(
                    "control_change",
                    channel=channel,
                    control=64,value=0,time=480,
                ),
                mido.MetaMessage(
                    "end_of_track",time=960
                ),
            ]))

    def test_inventory(self):

        result = inventory(self.mid)

        self.assertEqual(sorted(result),[0,1])
        self.assertEqual(
            result[0]["note_on_count"],1
        )

    def test_roundtrip(self):

        path = self.root/"roundtrip.mid"

        isolate(self.mid).save(path)

        verify(
            self.mid,mido.MidiFile(path)
        )

    def test_isolation(self):

        original = event_records(self.mid)

        for channel in (0,1):

            derived = isolate(self.mid,channel)

            verify(self.mid,derived,channel)

            notes = [
                message
                for _,_,message in event_records(derived)
                if message.type in ("note_on","note_off")
            ]

            self.assertEqual(len(notes),2)

            self.assertTrue(all(
                message.channel==channel
                for message in notes
            ))

        self.assertEqual(
            original,event_records(self.mid)
        )

    def test_retained_controller_events(self):

        derived = isolate(self.mid,0)

        expected = [
            record
            for record in event_records(self.mid)
            if record[2].type not in (
                "note_on","note_off"
            )
        ]

        actual = [
            record
            for record in event_records(derived)
            if record[2].type not in (
                "note_on","note_off"
            )
        ]

        self.assertEqual(expected,actual)

    def test_changed_event_rejected(self):

        derived = isolate(self.mid,0)

        derived.tracks[1][2].velocity = 17

        with self.assertRaises(ValueError):
            verify(self.mid,derived,0)

    def test_invalid_channel(self):

        for channel in (-1,16,4,True):

            with self.subTest(channel=channel):
                with self.assertRaises(ValueError):
                    isolate(self.mid,channel)

    def test_selection(self):

        _,channels = select_channels(self.mid)

        self.assertEqual(channels,[0,1])

        _,channels = select_channels(
            self.mid,[1]
        )

        self.assertEqual(channels,[1])

    def test_invalid_selection(self):

        for selection in (
            [],[0,0],[8],[True]
        ):

            with self.subTest(selection=selection):
                with self.assertRaises(ValueError):
                    select_channels(
                        self.mid,selection
                    )

    def test_passage_measurement(self):

        path = self.root/"fixture.wav"

        samples = np.full(
            (8192,2),8192,dtype="<i2"
        )

        with wave.open(str(path),"wb") as wf:

            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(44100)
            wf.writeframes(samples.tobytes())

        result = measure_source(
            path,1024,6144,44100
        )

        self.assertEqual(
            result["levels"]["rms"],.25
        )

        self.assertEqual(
            result["levels"]["energy"],
            5120*2*.25**2,
        )

        self.assertGreater(
            result["spectrum"]["window_count"],0
        )

    def test_waveform_reconstruction(self):

        a = np.full((137,2),.125)
        b = np.full((137,2),-.0625)

        result = comparison(a+b,a+b)

        self.assertEqual(
            result["relative_rms_error"],0
        )

        self.assertTrue(
            result["exact_sample_match"]
        )


if __name__=="__main__":
    unittest.main()
