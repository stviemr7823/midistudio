import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mido
from midi_studio.midi.working_copy import WorkingMidi


class WorkingSaveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / 'original.mid'
        midi = mido.MidiFile(type=0)
        track = midi.add_track('Original')
        track.append(mido.Message('program_change', program=40))
        midi.save(self.source)
        self.original = self.source.read_bytes()
        self.doc = WorkingMidi(self.source, cache_root=self.root)
        self.addCleanup(self.doc.close)

    def edit(self, name='Edited'):
        self.doc.edit(lambda midi: setattr(midi.tracks[0][0], 'name', name))

    def test_clean_save_no_write(self):
        with patch('os.replace', side_effect=AssertionError('write')):
            self.assertFalse(self.doc.save(self.doc.plan_save()))

    def test_overwrite_requires_confirmation(self):
        self.edit()
        plan = self.doc.plan_save()
        self.assertTrue(plan.requires_overwrite)
        with self.assertRaises(FileExistsError):
            self.doc.save(plan)
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertTrue(self.doc.dirty)

    def test_save_and_revert_to_last_saved(self):
        self.edit()
        expected = self.doc.working_path.read_bytes()
        revision = self.doc.revision
        self.assertTrue(self.doc.save(self.doc.plan_save(), overwrite=True))
        self.assertEqual(self.source.read_bytes(), expected)
        self.assertFalse(self.doc.dirty)
        self.assertEqual(self.doc.revision, revision)
        self.edit('Second edit')
        self.assertTrue(self.doc.revert())
        self.assertEqual(self.doc.working_path.read_bytes(), expected)
        self.assertFalse(self.doc.dirty)

    def test_save_as_new(self):
        self.edit()
        target = self.root / 'new.mid'
        self.assertTrue(self.doc.save(self.doc.plan_save(target)))
        self.assertEqual(self.doc.source_path, target)
        self.assertEqual(self.doc.initial_source_path, self.source)
        self.assertEqual(target.read_bytes(), self.doc.working_path.read_bytes())
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertFalse(self.doc.dirty)
        self.assertFalse(self.doc.plan_save().externally_changed)

    def test_save_as_existing(self):
        target = self.root / 'other.mid'
        target.write_bytes(b'other')
        plan = self.doc.plan_save(target)
        with self.assertRaises(FileExistsError):
            self.doc.save(plan)
        self.assertEqual(target.read_bytes(), b'other')
        self.doc.save(plan, overwrite=True)
        self.assertEqual(target.read_bytes(), self.original)
        self.assertEqual(self.doc.source_path, target)

    def test_external_change_requires_fresh_plan(self):
        self.edit()
        plan = self.doc.plan_save()
        self.source.write_bytes(b'external')
        with self.assertRaises(RuntimeError):
            self.doc.save(plan, overwrite=True)
        self.assertEqual(self.source.read_bytes(), b'external')
        fresh = self.doc.plan_save()
        self.assertTrue(fresh.externally_changed)
        self.doc.save(fresh, overwrite=True)
        self.assertFalse(self.doc.dirty)

    def test_new_destination_appears(self):
        target = self.root / 'new.mid'
        plan = self.doc.plan_save(target)
        target.write_bytes(b'external')
        with self.assertRaises(RuntimeError):
            self.doc.save(plan)
        self.assertEqual(target.read_bytes(), b'external')

    def test_failed_replace_preserves_state(self):
        self.edit()
        content = self.doc.working_path.read_bytes()
        with patch('os.replace', side_effect=OSError('failure')):
            with self.assertRaises(OSError):
                self.doc.save(self.doc.plan_save(), overwrite=True)
        self.assertTrue(self.doc.dirty)
        self.assertEqual(self.doc.working_path.read_bytes(), content)
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertFalse(list(self.root.glob('.midistudio-save-*')))

    def test_stale_working_revision(self):
        plan = self.doc.plan_save()
        self.edit()
        with self.assertRaises(RuntimeError):
            self.doc.save(plan, overwrite=True)

    def test_reject_symlink_and_workspace(self):
        target = self.root / 'link.mid'
        target.symlink_to(self.source)
        with self.assertRaises(ValueError):
            self.doc.plan_save(target)
        with self.assertRaises(ValueError):
            self.doc.plan_save(self.doc.working_path)

    def test_revert_after_external_change(self):
        self.edit()
        self.doc.save(self.doc.plan_save(), overwrite=True)
        expected = self.doc.working_path.read_bytes()
        self.edit('New edit')
        self.source.write_bytes(b'external')
        self.doc.revert()
        self.assertEqual(self.doc.working_path.read_bytes(), expected)
        self.assertEqual(self.source.read_bytes(), b'external')
        self.assertTrue(self.doc.plan_save().externally_changed)
