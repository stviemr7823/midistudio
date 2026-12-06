import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from midi_studio.playback.fluid_capabilities import discover, GROUPS

class CapabilityTests(unittest.TestCase):
    def test_no_library(self):
        c = discover(None)
        self.assertIsNone(c.version)
        self.assertFalse(any(c.supports(g) for g in GROUPS))

    def test_complete_library(self):
        functions = {n: Mock() for names in GROUPS.values() for n in names}
        version = Mock(return_value=b"2.4.8")
        c = discover(SimpleNamespace(fluid_version_str=version, **functions))
        self.assertEqual(c.version, "2.4.8")
        self.assertTrue(all(c.supports(g) for g in GROUPS))
        for fn in functions.values():
            fn.assert_not_called()

    def test_partial_group(self):
        names = GROUPS["reverb_groups"]
        c = discover(SimpleNamespace(**{n: Mock() for n in names[:-1]}))
        self.assertFalse(c.supports("reverb_groups"))
        self.assertEqual(c.report()["groups"]["reverb_groups"]["missing"], [names[-1]])

    def test_missing_version(self):
        self.assertIsNone(discover(SimpleNamespace()).version)

    def test_null_version(self):
        self.assertIsNone(discover(SimpleNamespace(fluid_version_str=Mock(return_value=None))).version)
