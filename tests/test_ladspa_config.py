import json, unittest
from unittest.mock import Mock
from midi_studio.playback.ladspa_config import EffectsConfig
from midi_studio.playback.fluid_ladspa import Host, PLUGINS

class ConfigTests(unittest.TestCase):
    def test_default(self):
        self.assertEqual(EffectsConfig().resolved(44100),{})
    def test_roundtrip(self):
        c=EffectsConfig(('hp20','eq','fast'),'plate',(('hp20','Cutoff Frequency',35),),.5)
        self.assertEqual(c,EffectsConfig.from_dict(json.loads(json.dumps(c.to_dict()))))
    def test_invalid(self):
        for args in [dict(chain=('fast','eq')),dict(chain=('fast','tap_limiter')),dict(chain=('eq','eq')),dict(chain=('boost',)),dict(reverb='invalid'),dict(return_gain=float('nan')),dict(chain=('fast',),controls=(('fast','Limit (dB)',3),)),dict(reverb='plate',controls=(('plate','Dry/wet mix',.5),)),dict(reverb='tap_reverb',controls=(('tap_reverb','Reverb Type',1.5),))]:
            with self.subTest(args=args),self.assertRaises(ValueError): EffectsConfig(**args)
    def test_rate(self):
        c=EffectsConfig(('eq',),controls=(('eq','Band 1 frequency (Hz)',18000),))
        with self.assertRaises(ValueError): c.resolved(32000)
        self.assertEqual(c.resolved(44100)['eq']['Band 1 frequency (Hz)'],18000)
    def test_schema(self):
        with self.assertRaises(ValueError): EffectsConfig.from_dict({'version':2})
    def test_graph(self):
        lib=Mock(); lib.fluid_synth_get_ladspa_fx.return_value=1
        h=Host(lib,2)
        for k,f in h.f.items():
            if k!='get': f.return_value=0
        h.f['active'].side_effect=[0,1]
        c=EffectsConfig(('hp20',),'plate',(('hp20','Cutoff Frequency',35),),.5)
        c.apply(h,44100,{k:'/test/'+v.library for k,v in PLUGINS.items()})
        h.f['mix'].assert_called_once_with(1,b'reverb',1,.5)
        for name in (b'e0_0',b'e0_1'): h.f['control'].assert_any_call(1,name,b'Cutoff Frequency',35)
    def test_preflight(self):
        lib=Mock(); lib.fluid_synth_get_ladspa_fx.return_value=1
        h=Host(lib,2)
        c=EffectsConfig(('eq',),controls=(('eq','Band 1 frequency (Hz)',18000),))
        with self.assertRaises(ValueError): c.apply(h,32000)
        h.f['reset'].assert_not_called()
