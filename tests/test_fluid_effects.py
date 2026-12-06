import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock
from midi_studio.playback.fluid_effects import apply_effects, bind_effects, names
import ctypes as C

class EffectTests(unittest.TestCase):
    def setUp(self):
        self.config = NS(reverb=NS(enabled=True, room_size=.5, damping=.3, width=80., level=.4), chorus=NS(enabled=False, voices=3, level=.2, speed_hz=.3, depth_ms=5.))
        self.lib = NS(**{n:Mock(return_value=0) for e in ("reverb","chorus") for n in names(e)})
    def test_modern(self):
        apply_effects(self.lib, 22, self.config)
        for e, vals in (("reverb", [.5,.3,80.,.4,1]), ("chorus", [3,.2,.3,5.,0,0])):
            for n,v in zip(names(e),vals):
                getattr(self.lib,n).assert_called_once_with(22,-1,v)
    def test_signatures(self):
        bind_effects(self.lib)
        self.assertEqual(self.lib.fluid_synth_set_chorus_group_nr.argtypes,[C.c_void_p,C.c_int,C.c_int])
        self.assertEqual(self.lib.fluid_synth_set_reverb_group_width.restype,C.c_int)
    def test_legacy(self):
        del self.lib.fluid_synth_reverb_on
        self.lib.fluid_synth_set_reverb=Mock(return_value=0)
        self.lib.fluid_synth_set_reverb_on=Mock()
        apply_effects(self.lib,22,self.config)
        self.lib.fluid_synth_set_reverb.assert_called_once_with(22,.5,.3,80.,.4)
        self.lib.fluid_synth_set_reverb_on.assert_called_once_with(22,1)
        self.lib.fluid_synth_set_reverb_group_roomsize.assert_not_called()
    def test_native_failure(self):
        self.lib.fluid_synth_set_reverb_group_damp.return_value=-1
        with self.assertRaisesRegex(RuntimeError,"partially applied"):
            apply_effects(self.lib,22,self.config)
        self.lib.fluid_synth_set_reverb_group_width.assert_not_called()
        self.lib.fluid_synth_chorus_on.assert_called_once_with(22,-1,0)
    def test_missing_api(self):
        with self.assertRaisesRegex(RuntimeError,"unavailable"):
            apply_effects(NS(),22,self.config)
