import unittest
from pathlib import Path
import mido
from midi_studio.models import MidiDocument
from midi_studio.ui.analysis_panel import _overview_html


class MetadataOverviewTests(unittest.TestCase):
    def test_metadata_html_escaped_and_multiline(self):
        midi = mido.MidiFile(type=1)
        track = midi.add_track()
        track.append(mido.MetaMessage("text", text="Composer: <A & B>"))
        track.append(mido.MetaMessage("text", text="Comments: First\nSecond"))
        doc = MidiDocument(Path("test.mid"), midi, 1, 480, 0, 0)
        html = _overview_html(doc)
        self.assertIn("<h3>Observations</h3>", html)
        self.assertIn("Composer: &lt;A &amp; B&gt;", html)
        self.assertIn("First<br>Second", html)
        self.assertNotIn("<A & B>", html)
        self.assertNotIn("Arranger:", html)
