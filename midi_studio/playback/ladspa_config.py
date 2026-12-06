"""Versioned optional acoustic graph configuration; no native ownership."""
from dataclasses import dataclass
import math
from .fluid_ladspa import PLUGINS, REVERBS

# Conservative UI ranges, within installed descriptor limits.
RANGES = {
 'gverb': {'Roomsize (m)':(1,100), 'Reverb time (s)':(.1,10), 'Damping':(0,1), 'Input bandwidth':(0,1), 'Early reflection level (dB)':(-70,0), 'Tail level (dB)':(-70,0)},
 'plate': {'Reverb time':(.01,8.5), 'Damping':(0,1)},
 'tap_reverb': {'Decay [ms]':(0,10000), 'Wet Level [dB]':(-70,0), 'Reverb Type':(0,42)},
 'hp20': {'Cutoff Frequency':(10,100)},
 'eq': {p: ((-12,12) if 'gain' in p else (20,20000) if 'frequency' in p else (.1,4) if 'bandwidth' in p else (.1,1)) for p,_ in PLUGINS['eq'].controls},
 'sc4': {'RMS/peak':(0,1), 'Attack time (ms)':(1.5,400), 'Release time (ms)':(2,800), 'Threshold level (dB)':(-30,0), 'Ratio (1:n)':(1,20), 'Knee radius (dB)':(1,10), 'Makeup gain (dB)':(0,12)},
 'fast': {'Limit (dB)':(-20,0), 'Release time (s)':(.01,2)},
 'tap_limiter': {'Limit Level [dB]':(-30,0)},
 'dc': {},
}
ORDER=('dc','hp20','eq','sc4','fast','tap_limiter')

def number(value, low, high):
    if type(value) not in (int,float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'Expected finite number in [{low}, {high}]')
    return float(value)

@dataclass(frozen=True)
class EffectsConfig:
    chain: tuple = ()
    reverb: str | None = None
    controls: tuple = ()  # (plugin, port, value), immutable
    return_gain: float = 1.0  # linear additive gain, not MIDI CC91

    def __post_init__(self):
        if type(self.chain) is not tuple or any(type(k) is not str or k not in ORDER for k in self.chain):
            raise ValueError('Invalid insert chain')
        if len(set(self.chain)) != len(self.chain) or tuple(sorted(self.chain,key=ORDER.index)) != self.chain:
            raise ValueError('Duplicate or out-of-order insert')
        if 'fast' in self.chain and 'tap_limiter' in self.chain:
            raise ValueError('Select only one limiter')
        if self.reverb is not None and (type(self.reverb) is not str or self.reverb not in REVERBS):
            raise ValueError('Invalid reverb')
        number(self.return_gain,0,1)
        if type(self.controls) is not tuple: raise ValueError('Controls must be a tuple')
        seen=set()
        for item in self.controls:
            if type(item) is not tuple or len(item)!=3: raise ValueError('Invalid control')
            key,port,value=item
            if type(key) is not str or type(port) is not str or key not in (*self.chain,self.reverb): raise ValueError('Inactive plugin control')
            if port not in RANGES.get(key,{}): raise ValueError('Unsupported control: '+port)
            if (key,port) in seen: raise ValueError('Duplicate control')
            seen.add((key,port))
            number(value,*RANGES[key][port])
            if port=='Reverb Type' and value!=int(value): raise ValueError('Algorithm must be integral')

    def resolved(self,sample_rate):
        rate=number(sample_rate,8000,192000)
        result={k:dict(PLUGINS[k].controls) for k in (*self.chain,*((self.reverb,) if self.reverb else ()))}
        for key,port,value in self.controls: result[key][port]=value
        for key,ports in result.items():
            for port,value in ports.items():
                if 'frequency' in port.lower():
                    number(value,.0001*rate,(.45 if key=='hp20' else .49)*rate)
        return result

    def to_dict(self):
        return {'version':1,'chain':list(self.chain),'reverb':self.reverb,'controls':[list(x) for x in self.controls],'return_gain':self.return_gain}

    @classmethod
    def from_dict(cls,data):
        if type(data) is not dict or set(data)!={'version','chain','reverb','controls','return_gain'} or type(data['version']) is not int or data['version']!=1:
            raise ValueError('Unsupported effects configuration schema')
        if type(data['chain']) is not list or type(data['controls']) is not list or any(type(x) is not list for x in data['controls']): raise ValueError('Invalid configuration arrays')
        return cls(tuple(data['chain']),data['reverb'],tuple(tuple(x) for x in data['controls']),data['return_gain'])

    def apply(self,host,sample_rate,paths=None):
        controls=self.resolved(sample_rate)
        host.build(self.chain,self.reverb,paths,configuration=self,sample_rate=sample_rate)
