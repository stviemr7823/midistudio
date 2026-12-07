import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from midi_studio.audio.patch_assignments import (
    PatchAssignment,
    PatchAssignments,
)

from midi_studio.audio.patch_storage import (
    patch_path,
    load_assignments,
    save_assignments,
    missing_soundfonts,
)


class PatchStorageTests(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.root = Path(temp.name)
        self.midi = self.root / "composition.mid"
        self.font = self.root / "Grand Piano.sf2"

        self.midi.write_bytes(b"original MIDI specimen")
        self.font.touch()

        self.registry = PatchAssignments((
            PatchAssignment(0, str(self.font), 0, 0),
            PatchAssignment(1, str(self.font), 0, 40),
        ))

    def test_sidecar_name(self):
        self.assertEqual(
            patch_path(self.midi).name,
            "composition.mid.patches.json",
        )

    def test_suffix_collision_avoided(self):
        self.assertNotEqual(
            patch_path(self.midi),
            patch_path(self.midi.with_suffix(".midi")),
        )

    def test_missing_configuration(self):
        self.assertEqual(
            load_assignments(self.midi),
            PatchAssignments(),
        )

    def test_round_trip(self):
        save_assignments(self.midi, self.registry)

        self.assertEqual(
            load_assignments(self.midi),
            self.registry,
        )

    def test_original_midi_unchanged(self):
        before = self.midi.read_bytes()

        save_assignments(self.midi, self.registry)

        self.assertEqual(self.midi.read_bytes(), before)

    def test_replace_assignments(self):
        save_assignments(self.midi, self.registry)

        changed = self.registry.clear(1)
        save_assignments(self.midi, changed)

        self.assertEqual(
            load_assignments(self.midi), changed
        )

    def test_clear_saved_assignments(self):
        save_assignments(self.midi, self.registry)
        save_assignments(self.midi, PatchAssignments())

        self.assertFalse(patch_path(self.midi).exists())

    def test_empty_registry_without_sidecar(self):
        save_assignments(self.midi, PatchAssignments())

        self.assertFalse(patch_path(self.midi).exists())

    def test_save_as(self):
        target = self.root / "another.mid"

        save_assignments(self.midi, self.registry)
        save_assignments(target, self.registry)

        self.assertEqual(
            load_assignments(target), self.registry
        )
        self.assertEqual(
            load_assignments(self.midi), self.registry
        )

    def test_composition_isolation(self):
        target = self.root / "another.mid"

        save_assignments(self.midi, self.registry)

        self.assertEqual(
            load_assignments(target), PatchAssignments()
        )

    def test_malformed_json(self):
        path = patch_path(self.midi)
        path.write_text("{invalid", encoding="utf-8")

        with self.assertRaises(ValueError):
            load_assignments(self.midi)

        self.assertEqual(
            path.read_text(), "{invalid"
        )

    def test_unsupported_version(self):
        patch_path(self.midi).write_text(json.dumps({
            "version": 99,
            "assignments": [],
        }))

        with self.assertRaises(ValueError):
            load_assignments(self.midi)

    def test_invalid_path_type(self):
        data = self.registry.to_dict()
        data["assignments"][0]["soundfont"] = None

        patch_path(self.midi).write_text(json.dumps(data))

        with self.assertRaises(ValueError):
            load_assignments(self.midi)

    def test_missing_soundfont_preserved(self):
        save_assignments(self.midi, self.registry)
        self.font.unlink()

        restored = load_assignments(self.midi)

        self.assertEqual(restored, self.registry)
        self.assertEqual(
            missing_soundfonts(restored),
            (str(self.font),),
        )

    def test_available_soundfonts(self):
        self.assertEqual(
            missing_soundfonts(self.registry), ()
        )

    def test_atomic_replacement_failure(self):
        save_assignments(self.midi, self.registry)
        original = patch_path(self.midi).read_bytes()

        with patch(
            "midi_studio.audio.patch_storage.os.replace",
            side_effect=OSError("Simulated write failure"),
        ):
            with self.assertRaises(OSError):
                save_assignments(
                    self.midi, self.registry.clear(1)
                )

        self.assertEqual(
            patch_path(self.midi).read_bytes(), original
        )

        self.assertFalse(
            list(self.root.glob("*.tmp"))
        )


if __name__ == "__main__":
    unittest.main()
