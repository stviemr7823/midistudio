"""Isolated sample-clock file renderer for optional acoustic effects."""
import ctypes as C
import ctypes.util
import json
import math
import os
import sys
from pathlib import Path
from dataclasses import replace
import mido
from midi_studio.audio.models import SynthConfig, ReverbConfig, ChorusConfig
from midi_studio.playback.fluid_effects import bind_effects, apply_effects
from midi_studio.playback.fluid_ladspa import Host, discover
from midi_studio.playback.ladspa_config import EffectsConfig


def render(spec):
    raw = dict(spec['synth'])
    raw['reverb'] = ReverbConfig(**raw['reverb'])
    raw['chorus'] = ChorusConfig(**raw['chorus'])
    cfg = SynthConfig(**raw)
    fx = EffectsConfig.from_dict(spec['effects'])
    fx.resolved(cfg.sample_rate)
    paths = discover()
    for key in (*fx.chain, fx.reverb):
        if key and not paths.get(key):
            raise RuntimeError(f'Missing plugin: {key}')
    if fx.reverb:
        cfg = replace(cfg, reverb=replace(cfg.reverb, enabled=False))
    libname = ctypes.util.find_library('fluidsynth')
    if not libname:
        raise RuntimeError('libfluidsynth unavailable')
    lib = C.CDLL(libname)
    P,I,D,S = C.c_void_p,C.c_int,C.c_double,C.c_char_p
    def bind(n,r,*a):
        f=getattr(lib,n); f.restype=r; f.argtypes=list(a); return f
    def check(rc):
        if rc != 0: raise RuntimeError(f'Native operation failed: {rc}')
    def ptr(p):
        if not p: raise RuntimeError('Native allocation failed')
        return p
    new=bind('new_fluid_settings',P); ds=bind('delete_fluid_settings',None,P)
    si=bind('fluid_settings_setint',I,P,S,I); sn=bind('fluid_settings_setnum',I,P,S,D); ss=bind('fluid_settings_setstr',I,P,S,S)
    ns=bind('new_fluid_synth',P,P); de=bind('delete_fluid_synth',None,P); load=bind('fluid_synth_sfload',I,P,S,I)
    np_=bind('new_fluid_player',P,P); dp=bind('delete_fluid_player',None,P)
    add=bind('fluid_player_add',I,P,S); play=bind('fluid_player_play',I,P); status=bind('fluid_player_get_status',I,P); stop=bind('fluid_player_stop',I,P); join=bind('fluid_player_join',I,P)
    nr=bind('new_fluid_file_renderer',P,P); dr=bind('delete_fluid_file_renderer',None,P); process=bind('fluid_file_renderer_process_block',I,P)
    interp=bind('fluid_synth_set_interp_method',I,P,I,I)
    bind_effects(lib)
    duration=mido.MidiFile(spec['midi']).length
    if not math.isfinite(duration) or duration < 0: raise ValueError('Invalid MIDI duration')
    period=64; rate=cfg.sample_rate
    limit=math.ceil((duration+30)*rate/period)
    s=ptr(new()); synth=player=renderer=None; blocks=0
    try:
        for k,v in {'synth.reverb.active':int(cfg.reverb.enabled),'synth.chorus.active':int(cfg.chorus.enabled),'synth.ladspa.active':1,'audio.period-size':period,'synth.polyphony':cfg.polyphony,'synth.min-note-length':cfg.min_note_length_ms,'synth.midi-channels':cfg.midi_channels,'synth.dynamic-sample-loading':int(cfg.dynamic_sample_loading)}.items(): check(si(s,k.encode(),v))
        for k,v in {'synth.sample-rate':rate,'synth.gain':cfg.gain}.items(): check(sn(s,k.encode(),v))
        for k,v in {'audio.file.name':spec['temporary'],'audio.file.type':spec['type'],'audio.file.format':spec['format'],'audio.file.endian':spec['endian'],'player.timing-source':'sample','synth.midi-bank-select':cfg.bank_mode}.items(): check(ss(s,k.encode(),os.fsencode(v)))
        synth=ptr(ns(s))
        if not cfg.soundfonts: raise ValueError('No SoundFonts')
        for sf in cfg.soundfonts:
            if load(synth,os.fsencode(sf),1)<0: raise RuntimeError(f'SoundFont load failed: {sf}')
        apply_effects(lib,synth,cfg)
        if spec['interp'] is not None: check(interp(synth,-1,spec['interp']))
        fx.apply(Host(lib,synth),rate,paths)
        if any(k in fx.chain for k in ('fast','tap_limiter')) and (cfg.reverb.enabled or cfg.chorus.enabled):
            print('Warning: native effects may bypass LADSPA limiting.',flush=True)
        player=ptr(np_(synth)); check(add(player,os.fsencode(spec['midi'])))
        renderer=ptr(nr(synth)); check(play(player))
        while status(player)==1:
            check(process(renderer)); blocks+=1
            if blocks>limit: raise RuntimeError('MIDI player exceeded duration bound')
            if blocks % 8192 == 0: print(f'Rendered {blocks*period/rate:.1f} seconds',flush=True)
        if status(player)!=3: raise RuntimeError(f'Unexpected player status {status(player)}')
        for _ in range(math.ceil(6*rate/period)): check(process(renderer))
    finally:
        if player: stop(player); join(player)
        if renderer: dr(renderer)
        if player: dp(player)
        if synth: de(synth)
        ds(s)
    if Path(spec['temporary']).stat().st_size == 0: raise RuntimeError('Empty audio output')
    os.replace(spec['temporary'],spec['output'])
    print('LADSPA render complete',flush=True)

if __name__=='__main__':
    render(json.loads(Path(sys.argv[1]).read_text()))
