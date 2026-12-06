import unittest
from unittest.mock import Mock
from midi_studio.playback.fluid_ladspa import Host, PLUGINS, LadspaError, discover

class Tests(unittest.TestCase):
    def setUp(self):
        self.lib=Mock(); self.lib.fluid_synth_get_ladspa_fx.return_value=1
        self.h=Host(self.lib,2)
        self.active=False
        for k,f in self.h.f.items():
            if k!='get': f.return_value=0
        self.h.f['active'].side_effect=lambda *a: self.active
        def activate(*a): self.active=True; return 0
        def deactivate(*a): self.active=False; return 0
        self.h.f['activate'].side_effect=activate
        self.h.f['deactivate'].side_effect=deactivate
        self.paths={k:'/test/'+v.library for k,v in PLUGINS.items()}
    def test_missing(self):
        with self.assertRaises(LadspaError): self.h.build(['dc'],paths={})
        self.h.f['reset'].assert_not_called()
    def test_invalid(self):
        with self.assertRaises(ValueError): self.h.build(['gverb'],paths=self.paths)
    def test_serial(self):
        self.h.build(['dc','fast'],paths=self.paths)
        self.assertEqual(self.h.f['add'].call_count,3)
        self.assertEqual(self.h.f['buffer'].call_count,2)
        self.assertTrue(self.active)
    def test_reverb(self):
        self.h.build(reverb='tap_reverb',paths=self.paths)
        self.h.f['mix'].assert_called_once_with(1,b'reverb',1,1.0)
    def test_cleanup(self):
        self.h.f['link'].return_value=-1
        with self.assertRaises(LadspaError): self.h.build(['dc'],paths=self.paths)
        self.assertEqual(self.h.f['reset'].call_count,2)
        self.assertFalse(self.active)
    def test_bypass(self):
        self.h.build(['dc'],paths=self.paths); self.h.build(paths=self.paths)
        self.assertFalse(self.active)
    def test_discovery(self): self.assertTrue(all(v is None for v in discover(()).values()))
