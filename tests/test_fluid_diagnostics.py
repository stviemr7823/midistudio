import unittest
from unittest.mock import Mock, patch
from midi_studio.playback.live_player import LiveFluidPlayer

class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        with patch.object(LiveFluidPlayer, "_init_library"):
            self.player = LiveFluidPlayer()

    def test_uninitialized(self):
        self.player._lib = Mock()
        result = self.player.diagnostics_snapshot()
        self.assertFalse(result["active"])
        self.assertIsNone(result["voices"])
        self.player._lib.assert_not_called()
        self.assertEqual(self.player._lib.mock_calls, [])

    def test_snapshot(self):
        p = self.player
        p._lib = Mock()
        p._synth = 22
        p._driver = 33
        p._synth_identity = (("a.sf2",), 44100, "gm", "alsa", 512, 4)
        p._loaded_sfs = ["a.sf2"]
        p._loaded_sf_ids = [1]
        for name, value in [("cpu_load", 4.5), ("active_voice_count", 12), ("polyphony", 256), ("gain", .2)]:
            getattr(p._lib, "fluid_synth_get_" + name).return_value = value
        result = p.diagnostics_snapshot()
        self.assertEqual(result["voices"], 12)
        self.assertEqual(result["soundfonts"], (("a.sf2", 1),))
        self.assertEqual(result["cpu_load"], 4.5)
        self.assertEqual(result["gain"], .2)
        self.assertEqual(result["polyphony"], 256)
        self.assertEqual(result["driver"], "alsa")
        self.assertEqual(result["sample_rate"], 44100)
        self.assertEqual(len(p._lib.mock_calls), 4)
        p._synth = None
        self.assertIsNone(p.diagnostics_snapshot()["voices"])
        self.assertEqual(len(p._lib.mock_calls), 4)

    def test_missing_optional_getters(self):
        self.player._lib = object()
        self.player._synth = 22
        self.assertIsNone(self.player.diagnostics_snapshot()["gain"])
        self.player._synth = None
