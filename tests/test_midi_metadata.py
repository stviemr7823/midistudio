import tempfile
import unittest
from pathlib import Path

import mido
from midi_studio.midi.metadata import read_metadata, update_metadata, edit_metadata
from midi_studio.midi.working_copy import WorkingMidi


def specimen():
    midi = mido.MidiFile(type=1)
    midi.add_track().extend([
        mido.MetaMessage('track_name', name='Suite'),
        mido.MetaMessage('copyright', text='1998', time=4),
        mido.MetaMessage('text', text='Composer: Example', time=9),
        mido.MetaMessage('text', text='Unclassified text', time=2),
        mido.MetaMessage('marker', text='A', time=3),
        mido.MetaMessage('end_of_track', time=7)])
    midi.add_track().extend([
        mido.MetaMessage('track_name', name='Violin'),
        mido.MetaMessage('lyrics', text='Sing', time=8),
        mido.Message('note_on', note=60, velocity=80, time=2),
        mido.Message('note_off', note=60, time=40)])
    return midi


def musical_events(midi):
    result = []
    for track in midi.tracks:
        tick = 0
        events = []
        for msg in track:
            tick += msg.time
            if msg.type in ('marker', 'lyrics', 'note_on', 'note_off', 'end_of_track') or (msg.type == 'text' and msg.text == 'Unclassified text'):
                events.append((tick, msg.copy(time=0)))
        result.append(events)
    return result


class MetadataTests(unittest.TestCase):
    def test_empty(self):
        midi = mido.MidiFile(); midi.add_track()
        self.assertEqual(read_metadata(midi).composer, '')

    def test_read(self):
        meta = read_metadata(specimen())
        self.assertEqual((meta.title, meta.copyright, meta.composer), ('Suite', '1998', 'Example'))
        self.assertEqual(meta.additional_text, ('Unclassified text',))

    def test_edit_and_timing(self):
        midi = specimen(); before = musical_events(midi)
        update_metadata(midi, {'title': 'Sonata', 'composer': '', 'copyright': '2000', 'arranger': 'A', 'date': '2001', 'comments': 'one\ntwo'})
        meta = read_metadata(midi)
        self.assertEqual((meta.title, meta.composer, meta.arranger, meta.date, meta.comments, meta.copyright), ('Sonata', '', 'A', '2001', 'one\ntwo', '2000'))
        self.assertEqual(midi.tracks[1][0].name, 'Violin')
        self.assertEqual(musical_events(midi), before)

    def test_duplicate_policy(self):
        midi = specimen()
        midi.tracks[1].insert(1, mido.MetaMessage('text', text='Composer: Other'))
        self.assertIn('composer: Other', read_metadata(midi).additional_text)
        update_metadata(midi, {'composer': 'New'})
        self.assertEqual(read_metadata(midi).composer, 'New')
        self.assertNotIn('composer: Other', read_metadata(midi).additional_text)

    def test_invalid_atomic(self):
        midi = specimen(); before = repr(midi.tracks)
        for changes in ({'title': 'New', 'composer': '\u2603'}, {'unknown': 'x'}, {'date': 12}):
            with self.assertRaises(ValueError): update_metadata(midi, changes)
            self.assertEqual(repr(midi.tracks), before)

    def test_type_two(self):
        midi = specimen(); midi.type = 2
        self.assertEqual(read_metadata(midi).title, '')
        with self.assertRaises(ValueError): update_metadata(midi, {'title': 'New'})

    def test_working_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'piece.mid'; specimen().save(source)
            original = source.read_bytes()
            with WorkingMidi(source) as doc:
                self.assertFalse(edit_metadata(doc, {'composer': 'Example'}))
                self.assertEqual(doc.revision, 0)
                with self.assertRaises(ValueError): edit_metadata(doc, {'title': '\u2603'})
                self.assertEqual(doc.fingerprint, __import__('hashlib').sha256(original).hexdigest())
                self.assertTrue(edit_metadata(doc, {'composer': 'Bach', 'comments': 'Study'}))
                self.assertEqual(doc.revision, 1)
                self.assertTrue(doc.dirty)
                self.assertEqual(read_metadata(mido.MidiFile(doc.working_path)).composer, 'Bach')
                self.assertEqual(read_metadata(mido.MidiFile(doc.working_path)).comments, 'Study')
                self.assertFalse(edit_metadata(doc, {'composer': 'Bach'}))
                self.assertEqual(doc.revision, 1)
                self.assertEqual(source.read_bytes(), original)
                self.assertTrue(doc.revert())
                self.assertEqual(doc.working_path.read_bytes(), original)
