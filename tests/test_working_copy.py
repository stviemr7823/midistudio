"""Independent working MIDI document witnesses."""

import tempfile
import unittest
from pathlib import Path

import mido

from midi_studio.midi.working_copy import WorkingMidi


class WorkingMidiTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "composition.mid"

        midi = mido.MidiFile(type=1)
        track = midi.add_track("Instrument")

        track.append(mido.Message(
            "program_change", channel=2, program=40
        ))
        track.append(mido.Message(
            "note_on", channel=2, note=60,
            velocity=80, time=0
        ))
        track.append(mido.Message(
            "note_off", channel=2, note=60,
            velocity=0, time=480
        ))
        midi.save(str(self.source))

        self.original = self.source.read_bytes()

    def working(self):
        document = WorkingMidi(
            self.source, cache_root=self.root
        )
        self.addCleanup(document.close)
        return document

    @staticmethod
    def change_program(midi):
        for track in midi.tracks:
            for message in track:
                if message.type == "program_change":
                    message.program = 71

    def test_initial_exact_copy(self):
        document = self.working()

        self.assertEqual(
            document.working_path.read_bytes(), self.original
        )
        self.assertEqual(document.source_path, self.source)
        self.assertNotEqual(document.working_path, self.source)
        self.assertEqual(document.revision, 0)
        self.assertFalse(document.dirty)

    def test_edit_commits_independently(self):
        document = self.working()
        before = document.fingerprint

        self.assertTrue(document.edit(self.change_program))
        self.assertTrue(document.dirty)
        self.assertEqual(document.revision, 1)
        self.assertNotEqual(document.fingerprint, before)
        self.assertEqual(self.source.read_bytes(), self.original)

        midi = mido.MidiFile(str(document.working_path))
        programs = [
            msg.program
            for track in midi.tracks
            for msg in track
            if msg.type == "program_change"
        ]
        self.assertEqual(programs, [71])

    def test_rejected_transformation_preserves_revision(self):
        document = self.working()

        def broken(midi):
            self.change_program(midi)
            raise ValueError("Rejected transformation")

        with self.assertRaises(ValueError):
            document.edit(broken)

        self.assertEqual(document.revision, 0)
        self.assertFalse(document.dirty)
        self.assertEqual(
            document.working_path.read_bytes(), self.original
        )

    def test_candidate_validator_rejection(self):
        document = self.working()

        def reject(candidate):
            self.assertTrue(candidate.is_file())
            mido.MidiFile(str(candidate))
            raise ValueError("Candidate rejected")

        with self.assertRaises(ValueError):
            document.edit(self.change_program, validate=reject)

        self.assertEqual(document.revision, 0)
        self.assertFalse(document.dirty)

    def test_candidate_validator_acceptance(self):
        document = self.working()
        calls = []

        def accept(candidate):
            calls.append(candidate.read_bytes())

        self.assertTrue(
            document.edit(self.change_program, validate=accept)
        )

        self.assertEqual(len(calls), 1)
        self.assertEqual(
            calls[0], document.working_path.read_bytes()
        )

    def test_identical_edit_does_not_advance_revision(self):
        document = self.working()
        self.assertFalse(document.edit(lambda midi: None))
        self.assertEqual(document.revision, 0)

        document.edit(self.change_program)

        self.assertFalse(document.edit(self.change_program))
        self.assertEqual(document.revision, 1)

    def test_revert_restores_exact_content(self):
        document = self.working()
        document.edit(self.change_program)

        self.assertTrue(document.revert())
        self.assertEqual(document.revision, 2)
        self.assertFalse(document.dirty)
        self.assertEqual(
            document.working_path.read_bytes(), self.original
        )

        self.assertFalse(document.revert())
        self.assertEqual(document.revision, 2)

    def test_revert_independent_of_external_source_changes(self):
        document = self.working()
        document.edit(self.change_program)

        self.source.write_bytes(b"Externally changed")

        document.revert()

        self.assertEqual(
            document.working_path.read_bytes(), self.original
        )
        self.assertEqual(
            self.source.read_bytes(), b"Externally changed"
        )

    def test_export_preserves_original(self):
        document = self.working()
        document.edit(self.change_program)
        target = self.root / "edited.mid"

        self.assertEqual(document.export(target), target)
        self.assertEqual(
            target.read_bytes(),
            document.working_path.read_bytes(),
        )
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_export_refuses_source(self):
        document = self.working()

        with self.assertRaises(ValueError):
            document.export(self.source)

        self.assertEqual(self.source.read_bytes(), self.original)

    def test_export_refuses_existing_file(self):
        document = self.working()
        target = self.root / "existing.mid"
        target.write_bytes(b"Existing content")

        with self.assertRaises(FileExistsError):
            document.export(target)

        self.assertEqual(target.read_bytes(), b"Existing content")

    def test_multiple_working_documents_are_independent(self):
        first = self.working()
        second = self.working()

        first.edit(self.change_program)

        self.assertNotEqual(
            first.working_path, second.working_path
        )
        self.assertTrue(first.dirty)
        self.assertFalse(second.dirty)
        self.assertEqual(second.revision, 0)

    def test_close_releases_workspace(self):
        document = self.working()
        workspace = document.working_path.parent

        document.close()
        document.close()

        self.assertFalse(workspace.exists())

        with self.assertRaises(RuntimeError):
            document.edit(self.change_program)

        self.assertEqual(self.source.read_bytes(), self.original)

    def test_context_manager_cleanup(self):
        with WorkingMidi(
            self.source, cache_root=self.root
        ) as document:
            workspace = document.working_path.parent

        self.assertFalse(workspace.exists())

    def test_invalid_midi_rejected_without_workspace_leak(self):
        invalid = self.root / "invalid.mid"
        invalid.write_bytes(b"Not a MIDI file")

        before = set(self.root.iterdir())

        with self.assertRaises(Exception):
            WorkingMidi(invalid, cache_root=self.root)

        self.assertEqual(before, set(self.root.iterdir()))


if __name__ == "__main__":
    unittest.main()
