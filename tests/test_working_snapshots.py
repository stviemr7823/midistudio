"""Working document identity and snapshot lifetime witnesses."""

import tempfile
import unittest
from pathlib import Path

import mido

from midi_studio.midi.working_copy import WorkingMidi
from midi_studio.midi.patch_edit import set_channel_patch


class WorkingSnapshotTests(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.root = Path(temp.name)
        self.source = self.root / "String Quartet.mid"

        midi = mido.MidiFile(type=0)
        track = midi.add_track("Violin")

        track.extend([
            mido.Message(
                "program_change",
                channel=2,
                program=40,
            ),
            mido.Message(
                "note_on",
                channel=2,
                note=72,
                velocity=80,
            ),
            mido.Message(
                "note_off",
                channel=2,
                note=72,
                time=480,
            ),
        ])

        midi.save(str(self.source))

        self.original = self.source.read_bytes()

        self.document = WorkingMidi(
            self.source,
            cache_root=self.root,
        )

        self.addCleanup(self.document.close)

    def directory(self, name):
        directory = self.root / name
        directory.mkdir()
        return directory

    def test_working_basename_preserved(self):
        self.assertEqual(
            self.document.working_path.name,
            self.source.name,
        )

        self.assertNotEqual(
            self.document.working_path,
            self.source,
        )

        self.assertEqual(
            self.document.working_path.read_bytes(),
            self.original,
        )

    def test_reserved_original_filename_safe(self):
        source = self.root / "original.mid"
        source.write_bytes(self.original)

        with WorkingMidi(source) as document:
            self.assertTrue(
                set_channel_patch(document, 2, 71)
            )

            self.assertTrue(document.revert())
            self.assertEqual(
                document.working_path.read_bytes(),
                self.original,
            )

        self.assertEqual(
            source.read_bytes(), self.original
        )

    def test_snapshot_preserves_basename(self):
        snapshot = self.document.snapshot(
            self.directory("render")
        )

        self.assertEqual(
            snapshot.name, self.source.name
        )

        self.assertEqual(
            snapshot.read_bytes(), self.original
        )

    def test_snapshot_unchanged_after_edit(self):
        snapshot = self.document.snapshot(
            self.directory("render")
        )

        set_channel_patch(self.document, 2, 71)

        self.assertEqual(
            snapshot.read_bytes(), self.original
        )

        self.assertNotEqual(
            snapshot.read_bytes(),
            self.document.working_path.read_bytes(),
        )

    def test_snapshot_survives_document_close(self):
        set_channel_patch(self.document, 2, 71)

        snapshot = self.document.snapshot(
            self.directory("render")
        )

        expected = snapshot.read_bytes()
        self.document.close()

        self.assertTrue(snapshot.is_file())
        self.assertEqual(
            snapshot.read_bytes(), expected
        )

        mido.MidiFile(str(snapshot))

    def test_distinct_revisions_are_independent(self):
        first = self.document.snapshot(
            self.directory("revision-0")
        )

        set_channel_patch(self.document, 2, 71)

        second = self.document.snapshot(
            self.directory("revision-1")
        )

        self.assertEqual(first.name, second.name)
        self.assertNotEqual(first, second)

        self.assertNotEqual(
            first.read_bytes(),
            second.read_bytes(),
        )

        self.document.revert()

        self.assertEqual(
            first.read_bytes(), self.original
        )

        self.assertNotEqual(
            second.read_bytes(), self.original
        )

    def test_snapshot_refuses_existing_file(self):
        directory = self.directory("render")
        snapshot = self.document.snapshot(directory)

        before = snapshot.read_bytes()

        set_channel_patch(self.document, 2, 71)

        with self.assertRaises(FileExistsError):
            self.document.snapshot(directory)

        self.assertEqual(
            snapshot.read_bytes(), before
        )

    def test_snapshot_refuses_original_directory(self):
        with self.assertRaises(ValueError):
            self.document.snapshot(self.root)

        self.assertEqual(
            self.source.read_bytes(), self.original
        )

    def test_snapshot_refuses_document_workspace(self):
        workspace = (
            self.document.working_path.parent.parent
        )

        for directory in (
            workspace,
            self.document.working_path.parent,
        ):
            with self.assertRaises(ValueError):
                self.document.snapshot(directory)

    def test_snapshot_refuses_missing_directory(self):
        with self.assertRaises(ValueError):
            self.document.snapshot(
                self.root / "missing"
            )

    def test_snapshot_does_not_change_revision(self):
        before = self.document.fingerprint

        self.document.snapshot(
            self.directory("render")
        )

        self.assertEqual(self.document.revision, 0)
        self.assertFalse(self.document.dirty)

        self.assertEqual(
            self.document.fingerprint, before
        )


if __name__ == "__main__":
    unittest.main()
