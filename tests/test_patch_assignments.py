import json
import unittest
from pathlib import Path

from midi_studio.audio.patch_assignments import (
    PatchAssignment,
    PatchAssignments,
)


class PatchAssignmentTests(unittest.TestCase):

    def setUp(self):
        self.piano = str(Path("piano.sf2").resolve())
        self.orchestra = str(Path("orchestra.sf2").resolve())

        self.a = PatchAssignment(0, self.piano, 0, 0)
        self.b = PatchAssignment(1, self.orchestra, 0, 40)
        self.c = PatchAssignment(2, self.orchestra, 0, 42)

        self.registry = PatchAssignments(
            (self.c, self.a, self.b)
        )

    def test_empty_registry(self):
        empty = PatchAssignments()
        self.assertIsNone(empty.get(0))
        self.assertEqual(empty.resolve({}), ())

    def test_channel_lookup(self):
        self.assertEqual(self.registry.get(0), self.a)
        self.assertEqual(self.registry.get(1), self.b)
        self.assertIsNone(self.registry.get(3))

    def test_replacement(self):
        changed = self.registry.assign(
            PatchAssignment(0, self.orchestra, 0, 6)
        )
        self.assertEqual(changed.get(0).program, 6)
        self.assertEqual(self.registry.get(0), self.a)
        self.assertEqual(len(changed.entries), 3)

    def test_clear(self):
        changed = self.registry.clear(1)
        self.assertIsNone(changed.get(1))
        self.assertEqual(changed.get(0), self.a)
        self.assertEqual(self.registry.get(1), self.b)

    def test_required_soundfonts(self):
        self.assertEqual(
            self.registry.required_soundfonts(
                [self.orchestra, self.orchestra]
            ),
            (self.orchestra, self.piano),
        )

    def test_native_resolution(self):
        self.assertEqual(
            self.registry.resolve({
                self.piano: 9,
                self.orchestra: 4,
            }),
            ((0, 9, 0, 0),
             (1, 4, 0, 40),
             (2, 4, 0, 42)),
        )

    def test_native_identifiers_are_not_persistent(self):
        first = self.registry.resolve({
            self.piano: 9, self.orchestra: 4
        })
        second = self.registry.resolve({
            self.piano: 3, self.orchestra: 7
        })
        self.assertNotEqual(first, second)

    def test_missing_soundfont(self):
        with self.assertRaises(ValueError):
            self.registry.resolve({self.piano: 9})

    def test_failed_native_load(self):
        with self.assertRaises(ValueError):
            self.registry.resolve({
                self.piano: -1,
                self.orchestra: 4,
            })

    def test_duplicate_channels(self):
        with self.assertRaises(ValueError):
            PatchAssignments((self.a, self.a))

    def test_invalid_values(self):
        for ch, bank, program in [
            (-1, 0, 0), (16, 0, 0),
            (0, -1, 0), (0, 16384, 0),
            (0, 0, -1), (0, 0, 128),
            (True, 0, 0),
        ]:
            with self.subTest(
                ch=ch, bank=bank, program=program
            ):
                with self.assertRaises(ValueError):
                    PatchAssignment(
                        ch, self.piano, bank, program
                    )

    def test_serialization(self):
        raw = json.loads(json.dumps(
            self.registry.to_dict()
        ))
        restored = PatchAssignments.from_dict(raw)
        self.assertEqual(restored, self.registry)

    def test_unsupported_version(self):
        with self.assertRaises(ValueError):
            PatchAssignments.from_dict({
                "version": 2,
                "assignments": [],
            })

    def test_percussion_bank(self):
        assignment = PatchAssignment(
            9, self.orchestra, 128, 0
        )
        self.assertEqual(assignment.bank, 128)


if __name__ == "__main__":
    unittest.main()
