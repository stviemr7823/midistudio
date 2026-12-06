"""Optional LADSPA graph builder. Borrowed synth pointer; no native ownership.
Use only on a quiescent synthesizer, on its owning thread. Caller must disable
native effects for a complete master chain and for alternative reverb.
"""
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
import ctypes as C
import math
import os

@dataclass(frozen=True)
class Plugin:
    library: str
    label: str
    controls: tuple
    inputs: tuple
    outputs: tuple

_RAW = {'boost': ('amp_1181.so', 'amp', (('Amps gain (dB)', 18),), ('Input',), ('Output',)),
 'dc': ('dc_remove_1207.so', 'dcRemove', (), ('Input',), ('Output',)),
 'eq': ('triple_para_1204.so',
        'triplePara',
        (('Low-shelving gain (dB)', -1),
         ('Low-shelving frequency (Hz)', 100),
         ('Low-shelving slope', 0.5),
         ('Band 1 gain (dB)', -2),
         ('Band 1 frequency (Hz)', 311),
         ('Band 1 bandwidth (octaves)', 1),
         ('Band 2 gain (dB)', 0),
         ('Band 2 frequency (Hz)', 1000),
         ('Band 2 bandwidth (octaves)', 1),
         ('Band 3 gain (dB)', 1.5),
         ('Band 3 frequency (Hz)', 2500),
         ('Band 3 bandwidth (octaves)', 1),
         ('High-shelving gain (dB)', 0),
         ('High-shelving frequency (Hz)', 8000),
         ('High-shelving slope', 0.5)),
        ('Input',),
        ('Output',)),
 'fast': ('fast_lookahead_limiter_1913.so',
          'fastLookaheadLimiter',
          (('Input gain (dB)', 0), ('Limit (dB)', -6), ('Release time (s)', 0.2)),
          ('Input 1', 'Input 2'),
          ('Output 1', 'Output 2')),
 'gverb': ('gverb_1216.so',
           'gverb',
           (('Roomsize (m)', 30),
            ('Reverb time (s)', 2.5),
            ('Damping', 0.5),
            ('Input bandwidth', 0.75),
            ('Dry signal level (dB)', -70),
            ('Early reflection level (dB)', -12),
            ('Tail level (dB)', -12)),
           ('Input',),
           ('Left output', 'Right output')),
 'hp20': ('highpass_iir_1890.so',
          'highpass_iir',
          (('Cutoff Frequency', 20), ('Stages(2 poles per stage)', 1)),
          ('Input',),
          ('Output',)),
 'hp40': ('highpass_iir_1890.so',
          'highpass_iir',
          (('Cutoff Frequency', 40), ('Stages(2 poles per stage)', 1)),
          ('Input',),
          ('Output',)),
 'mbeq_flat': ('mbeq_1197.so',
               'mbeq',
               (('50Hz gain (low shelving)', 0),
                ('100Hz gain', 0),
                ('156Hz gain', 0),
                ('220Hz gain', 0),
                ('311Hz gain', 0),
                ('440Hz gain', 0),
                ('622Hz gain', 0),
                ('880Hz gain', 0),
                ('1250Hz gain', 0),
                ('1750Hz gain', 0),
                ('2500Hz gain', 0),
                ('3500Hz gain', 0),
                ('5000Hz gain', 0),
                ('10000Hz gain', 0),
                ('20000Hz gain', 0)),
               ('Input',),
               ('Output',)),
 'mbeq_shape': ('mbeq_1197.so',
                'mbeq',
                (('50Hz gain (low shelving)', 0),
                 ('100Hz gain', 0),
                 ('156Hz gain', 0),
                 ('220Hz gain', 0),
                 ('311Hz gain', -2),
                 ('440Hz gain', 0),
                 ('622Hz gain', 0),
                 ('880Hz gain', 0),
                 ('1250Hz gain', 0),
                 ('1750Hz gain', 0),
                 ('2500Hz gain', 1.5),
                 ('3500Hz gain', 0),
                 ('5000Hz gain', 0),
                 ('10000Hz gain', 0),
                 ('20000Hz gain', 0)),
                ('Input',),
                ('Output',)),
 'plate': ('plate_1423.so',
           'plate',
           (('Reverb time', 2.5), ('Damping', 0.5), ('Dry/wet mix', 1)),
           ('Input',),
           ('Left output', 'Right output')),
 'sc4': ('sc4_1882.so',
         'sc4',
         (('RMS/peak', 0.7),
          ('Attack time (ms)', 15),
          ('Release time (ms)', 200),
          ('Threshold level (dB)', -18),
          ('Ratio (1:n)', 2),
          ('Knee radius (dB)', 3),
          ('Makeup gain (dB)', 0)),
         ('Left input', 'Right input'),
         ('Left output', 'Right output')),
 'tap_limiter': ('tap_limiter.so',
                 'tap_limiter',
                 (('Limit Level [dB]', -6), ('Output Volume [dB]', 0)),
                 ('Input',),
                 ('Output',)),
 'tap_reverb': ('tap_reverb.so',
                'tap_reverb',
                (('Decay [ms]', 2500),
                 ('Dry Level [dB]', -70),
                 ('Wet Level [dB]', -12),
                 ('Comb Filters', 1),
                 ('Allpass Filters', 1),
                 ('Bandpass Filter', 1),
                 ('Enhanced Stereo', 1),
                 ('Reverb Type', 0)),
                ('Input Left', 'Input Right'),
                ('Output Left', 'Output Right'))}
PLUGINS = MappingProxyType({k: Plugin(*v) for k,v in _RAW.items()})
REVERBS = frozenset(('gverb','plate','tap_reverb'))
# Observed at 44100 Hz; not a general latency compensation model.
LATENCY_44100 = MappingProxyType({'mbeq_flat':1024,'mbeq_shape':1024,'fast':220,'tap_limiter':551})
DEFAULT_DIRS = ('/usr/lib/ladspa','/usr/lib/x86_64-linux-gnu/ladspa','/usr/local/lib/ladspa','/opt/homebrew/lib/ladspa')

def discover(dirs=None):
    if dirs is None:
        dirs=tuple(d for d in os.environ.get("LADSPA_PATH", "").split(os.pathsep) if d)+DEFAULT_DIRS
    # File presence only, not proof of loadability.
    return {k: next((str(Path(d)/p.library) for d in dirs if (Path(d)/p.library).is_file()), None) for k,p in PLUGINS.items()}

class LadspaError(RuntimeError): pass

class Host:
    def __init__(self, lib, synth):
        P,I,S,F=C.c_void_p,C.c_int,C.c_char_p,C.c_float
        signatures={'get':('fluid_synth_get_ladspa_fx',P,(P,)),
          'add':('fluid_ladspa_add_effect',I,(P,S,S,S)), 'link':('fluid_ladspa_effect_link',I,(P,S,S,S)),
          'control':('fluid_ladspa_effect_set_control',I,(P,S,S,F)), 'mix':('fluid_ladspa_effect_set_mix',I,(P,S,I,F)),
          'buffer':('fluid_ladspa_add_buffer',I,(P,S)), 'check':('fluid_ladspa_check',I,(P,P,I)),
          'activate':('fluid_ladspa_activate',I,(P,)), 'deactivate':('fluid_ladspa_deactivate',I,(P,)),
          'active':('fluid_ladspa_is_active',I,(P,)), 'reset':('fluid_ladspa_reset',I,(P,))}
        self.f={}
        for key,(name,result,args) in signatures.items():
            fn=getattr(lib,name,None)
            if fn is None: raise LadspaError('Unavailable API: '+name)
            fn.restype=result; fn.argtypes=list(args); self.f[key]=fn
        if not synth: raise LadspaError('No synthesizer')
        self.fx=self.f['get'](synth)
        if not self.fx: raise LadspaError('LADSPA host unavailable or disabled')
    def call(self,key,*args):
        rc=self.f[key](self.fx,*args)
        if rc!=0: raise LadspaError(f'{key}: native result {rc}')
    def clear(self):
        if self.f['active'](self.fx): self.call('deactivate')
        self.call('reset')
    def build(self, chain=(), reverb=None, paths=None, *, configuration=None, sample_rate=None):
        chain=tuple(chain)
        if any(k not in PLUGINS or k in REVERBS for k in chain): raise ValueError('Invalid insert')
        if reverb is not None and reverb not in REVERBS: raise ValueError('Invalid reverb')
        paths=discover() if paths is None else paths
        for k in chain+((reverb,) if reverb else ()):
            if not paths.get(k): raise LadspaError('Plugin missing: '+k)
        overrides = {}
        return_gain = 1.0
        if configuration is not None:
            from .ladspa_config import EffectsConfig
            if not isinstance(configuration, EffectsConfig) or configuration.chain != chain or configuration.reverb != reverb:
                raise ValueError("Configuration does not match graph")
            overrides = configuration.resolved(sample_rate)
            return_gain = configuration.return_gain
        self.clear()
        if not chain and not reverb: return
        main=(b'Main:L',b'Main:R')
        def instance(key,name,src,dst,additive=False):
            p=PLUGINS[key]
            self.call('add',name,os.fsencode(paths[key]),p.label.encode())
            for port,value in overrides.get(key,dict(p.controls)).items(): self.call('control',name,port.encode(),value)
            for port,node in zip(p.inputs,src): self.call('link',name,port.encode(),node)
            for port,node in zip(p.outputs,dst): self.call('link',name,port.encode(),node)
            if additive: self.call('mix',name,1,return_gain)
        try:
            if reverb:
                instance(reverb,b'reverb',(b'Reverb:Send',)*len(PLUGINS[reverb].inputs),main,True)
            previous=main
            for j,key in enumerate(chain):
                dest=main if j==len(chain)-1 else tuple(f'buf_{j}_{i}'.encode() for i in range(2))
                if dest!=main:
                    for b in dest: self.call('buffer',b)
                if len(PLUGINS[key].inputs)==2:
                    instance(key,f'e{j}'.encode(),previous,dest)
                else:
                    for i in range(2): instance(key,f'e{j}_{i}'.encode(),(previous[i],),(dest[i],))
                previous=dest
            err=C.create_string_buffer(1024)
            if self.f['check'](self.fx,err,len(err))!=0: raise LadspaError(err.value.decode(errors='replace'))
            self.call('activate')
            if not self.f['active'](self.fx): raise LadspaError('Activation not confirmed')
        except Exception:
            self.clear()
            raise
