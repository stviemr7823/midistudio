import unittest
from pathlib import Path
import mido
from midi_studio.models import MidiDocument
from midi_studio.engine.midi_brief import metadata_observation_lines, to_brief


def document():
    midi = mido.MidiFile(type=1)
    midi.add_track()
    return MidiDocument(Path("test.mid"), midi, 1, 480, 0, 0)


class MetadataObservationTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(metadata_observation_lines(document()),
                         ["No descriptive MIDI metadata supplied."])

    def test_fields_and_unknown_text(self):
        doc = document()
        doc.raw_midi.tracks[0].extend([
            mido.MetaMessage("track_name", name="Quartet"),
            mido.MetaMessage("copyright", text="2026 Example"),
            mido.MetaMessage("text", text="Composer: Example"),
            mido.MetaMessage("text", text="Arranger: A"),
            mido.MetaMessage("text", text="Date: 2026"),
            mido.MetaMessage("text", text="Comments: First\nSecond"),
            mido.MetaMessage("text", text="Unclassified"),
            mido.MetaMessage("lyrics", text="Not metadata"),
        ])
        doc.raw_midi.add_track("Violin")
        self.assertEqual(metadata_observation_lines(doc), [
            "Title (sequence name): Quartet", "Composer: Example", "Arranger: A",
            "Copyright: 2026 Example", "Date: 2026", "Comments: First\nSecond",
            "Additional text: Unclassified"])

    def test_technical_brief_retains_observations(self):
        doc = document()
        doc.raw_midi.tracks[0].append(mido.MetaMessage("text", text="Composer: Example"))
        doc.form_observations = ["Existing observation"]
        brief = to_brief(doc).split("\nOBSERVATIONS", 1)[1]
        self.assertIn("Composer: Example", brief)
        self.assertIn("Existing observation", brief)
        self.assertLess(brief.index("Composer:"), brief.index("Existing observation"))

    def test_missing_raw_midi(self):
        doc = document()
        doc.raw_midi = None
        self.assertEqual(metadata_observation_lines(doc),
                         ["No descriptive MIDI metadata available."])
