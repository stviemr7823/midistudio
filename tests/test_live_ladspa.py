import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
from pathlib import Path
import tempfile
from midi_studio.playback.live_player import LiveFluidPlayer
from midi_studio.playback.ladspa_config import EffectsConfig

class LiveLadspaTests(unittest.TestCase):
    def setUp(self):
        with patch.object(LiveFluidPlayer, "_init_library"):
            self.p = LiveFluidPlayer()
        self.lib = self.p._lib = Mock()
        for name in ("fluid_settings_setstr", "fluid_settings_setnum", "fluid_settings_setint", "fluid_player_stop", "fluid_player_join"):
            getattr(self.lib, name).return_value = 0
        self.lib.new_fluid_settings.return_value = 11
        self.lib.new_fluid_synth.return_value = 22
        self.lib.fluid_synth_sfload.return_value = 1
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        sf = Path(self.tmp.name)/"test.sf2"; sf.touch()
        self.cfg = SimpleNamespace(soundfonts=[str(sf)], sample_rate=44100, polyphony=256, bank_mode="gm", gain=.2,
            reverb=SimpleNamespace(enabled=True, room_size=.5, damping=.5, width=.8, level=.5), chorus=SimpleNamespace(enabled=True))
        self.fx = EffectsConfig(chain=("hp20",), reverb="gverb")
        self.apply = patch("midi_studio.playback.fluid_effects.apply_effects").start()
        self.host = patch("midi_studio.playback.live_player.Host").start()
        self.discover = patch("midi_studio.playback.live_player.discover", return_value={"hp20":"hp.so", "gverb":"g.so"}).start()
        self.addCleanup(patch.stopall)
    def test_standard(self):
        self.assertTrue(self.p._ensure_synth(self.cfg))
        self.host.assert_not_called(); self.discover.assert_not_called()
        self.assertFalse(any(c.args[1]==b"synth.ladspa.active" for c in self.lib.fluid_settings_setint.call_args_list))
        self.assertIs(self.apply.call_args.args[2],self.cfg)
    def test_enabled_and_native_reverb_suppression(self):
        self.assertTrue(self.p._ensure_synth(self.cfg,self.fx))
        self.lib.fluid_settings_setint.assert_any_call(11,b"synth.ladspa.active",1)
        self.host.return_value.build.assert_called_once()
        self.assertFalse(self.apply.call_args.args[2].reverb.enabled)
        self.assertTrue(self.cfg.reverb.enabled)
        self.p.apply_synth_config(self.cfg)
        self.assertFalse(self.apply.call_args.args[2].reverb.enabled)
        self.assertIs(self.apply.call_args.args[2].chorus,self.cfg.chorus)
    def test_reuse_and_restore(self):
        self.assertTrue(self.p._ensure_synth(self.cfg,self.fx))
        self.assertTrue(self.p._ensure_synth(self.cfg,self.fx))
        self.host.assert_called_once()
        self.assertTrue(self.p._ensure_synth(self.cfg))
        self.lib.delete_fluid_synth.assert_called_once_with(22)
        self.assertTrue(self.apply.call_args.args[2].reverb.enabled)
    def test_missing_preflight(self):
        self.assertTrue(self.p._ensure_synth(self.cfg))
        self.discover.return_value={}
        self.assertFalse(self.p._ensure_synth(self.cfg,self.fx))
        self.lib.delete_fluid_synth.assert_not_called()
    def test_graph_failure_cleanup(self):
        self.host.return_value.build.side_effect=RuntimeError("native graph failure")
        self.assertFalse(self.p._ensure_synth(self.cfg,self.fx))
        self.lib.delete_fluid_synth.assert_called_once_with(22)
        self.lib.delete_fluid_settings.assert_called_once_with(11)
        self.lib.new_fluid_audio_driver.assert_not_called()
        self.assertIsNone(self.p._synth)
    def test_strict_native_failure(self):
        self.apply.side_effect=RuntimeError("native effect failure")
        self.assertFalse(self.p._ensure_synth(self.cfg,self.fx))
        self.host.assert_not_called()
        self.lib.delete_fluid_synth.assert_called_once_with(22)
