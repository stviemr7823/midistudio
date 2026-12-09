"""Bounded single-channel transcription for analytical viewing."""
from fractions import Fraction as F
from collections import defaultdict
from statistics import median
from midi_studio.score.notation import (NotatedPitch, NotatedEvent, NotatedMeasure,
    NotatedStaff, NotationExcerpt, DURATIONS, key_defaults)

class UnsupportedPassage(ValueError):
    pass

VALUES = tuple(sorted(set(DURATIONS) | {d*F(3,2) for d in DURATIONS if d*F(3,2)<=4}, reverse=True))
REST_VALUES = VALUES + (F(1,16),)
MAJOR = 'Cb Gb Db Ab Eb Bb F C G D A E B F# C#'.split()
MINOR = 'Abm Ebm Bbm Fm Cm Gm Dm Am Em Bm F#m C#m G#m D#m A#m'.split()

def spell(pitch, fifths):
    candidates = [NotatedPitch(s,o,a) for o in range(pitch//12-2,pitch//12+1)
                  for s in 'CDEFGAB' for a in (-1,0,1)
                  if NotatedPitch(s,o,a).midi_pitch == pitch]
    defaults = key_defaults(fifths)
    return min(candidates,key=lambda p:(p.accidental != defaults.get(p.step,0),
        abs(p.accidental), p.accidental == (1 if fifths<0 else -1), p.step))

def extract_notation(document, *, channel, start_measure, end_measure, tolerance=F(1,32), rhythmic=False, allow_silent=False):
    """One-based inclusive measures, zero-based MIDI channel. Reject unsupported material."""
    mp=document.measure_map
    if mp is None or document.ticks_per_beat<=0 or mp.ticks_per_beat != document.ticks_per_beat:
        raise ValueError('Valid measure map required')
    if not 0<=channel<=15 or channel==9 or not 1<=start_measure<=end_measure<=mp.bar_count:
        raise ValueError('Invalid pitched channel or measure range')
    if end_measure-start_measure>=16 or not 0<=tolerance<=F(1,32):
        raise ValueError('Maximum 16 measures; tolerance 0 to 1/32 quarter note')
    tpb=document.ticks_per_beat
    notes=[(int(n['start_tick']),int(n['start_tick'])+int(n['duration_ticks']),int(n['pitch']))
           for n in document.notes if int(n['channel'])==channel]
    selected=mp.measures[start_measure-1:end_measure]
    keys=sorted((k for k in document.key_signatures if not k.detected),key=lambda k:k.tick)
    def snap(t):
        q=F(round(t*16),16)
        if abs(q-t)>tolerance:
            raise UnsupportedPassage(f'Off-grid boundary: {t}')
        return q
    measures=[]; pitches=[]
    for m in selected:
        try:
            if m.partial: raise UnsupportedPassage('Partial measure')
            if any(m.start_tick<k.tick<m.end_tick for k in keys):
                raise UnsupportedPassage('Mid-measure key change')
            key=next((k.key for k in reversed(keys) if k.tick<=m.start_tick),'C')
            table=MINOR if key.endswith('m') else MAJOR
            if key not in table: raise UnsupportedPassage(f'Unknown key {key}')
            fifths=table.index(key)-7
            groups=defaultdict(list)
            for a,b,p in notes:
                if a>=m.end_tick or b<=m.start_tick: continue
                if a<m.start_tick or b>m.end_tick or b<=a:
                    raise UnsupportedPassage('Cross-bar or invalid note lifetime')
                x,y=snap(F(a-m.start_tick,tpb)),snap(F(b-m.start_tick,tpb))
                if y<=x: raise UnsupportedPassage("Collapsed note lifetime")
                if not rhythmic and y-x not in VALUES: raise UnsupportedPassage(f'Unsupported duration {y-x}')
                groups[x,y].append(p)
            events=[]; cursor=F(0)
            def rests(until):
                nonlocal cursor
                while cursor<until:
                    d=next((v for v in REST_VALUES if v<=until-cursor),None)
                    if d is None: raise UnsupportedPassage(f'Unsupported rest gap: {until-cursor} quarter notes at {cursor}')
                    events.append(NotatedEvent(cursor,d)); cursor+=d
            ordered=sorted(groups.items())
            capacity=F(m.numerator*4,m.denominator)
            for i, ((x,y), ps) in enumerate(ordered):
                if rhythmic:
                    boundary=ordered[i+1][0][0] if i+1<len(ordered) else capacity
                    if y>boundary: raise UnsupportedPassage('Independent overlapping voices')
                    sounding=y-x
                    span=boundary-x
                    # Extend only to a conventional metrical slot, never across another onset.
                    # Short detached values need at least 25% occupancy; long isolated
                    # notes require 75% occupancy to avoid swallowing genuine rests.
                    regular_previous = i>0 and x-ordered[i-1][0][0]==span
                    threshold=F(1,4) if (i+1<len(ordered) or regular_previous) and span<=F(1,2) else F(3,4)
                    if (span in VALUES and span>=F(1,4) and x%min(span,F(1,2))==0
                            and sounding>=span*threshold):
                        y=boundary
                    if y-x not in VALUES:
                        raise UnsupportedPassage(f'Unsupported duration {y-x}')
                if x<cursor: raise UnsupportedPassage('Independent overlapping voices')
                if len(set(ps))!=len(ps): raise UnsupportedPassage('Duplicate simultaneous pitch')
                rests(x)
                events.append(NotatedEvent(x,y-x,tuple(spell(p,fifths) for p in sorted(ps))))
                pitches.extend(ps); cursor=y
            rests(F(m.numerator*4,m.denominator))
            measures.append(NotatedMeasure(m.index+1,tuple(events),(m.numerator,m.denominator),fifths))
        except ValueError as exc:
            raise UnsupportedPassage(f'Measure {m.index+1}: {exc}') from exc
    if not pitches and not allow_silent: raise UnsupportedPassage('No pitched notes in selected range')
    clef='bass' if pitches and median(pitches)<60 else 'treble'
    summary=getattr(document,'channels',{}).get(channel)
    label=summary.display_name if summary else f'Channel {channel+1}'
    return NotationExcerpt((NotatedStaff(clef,tuple(measures),label),),f'Measures {start_measure}–{end_measure} (' + ('inferred rhythm)' if rhythmic else 'MIDI transcription)'))



def extract_multi_part_notation(document, *, channels, start_measure, end_measure,
                                tolerance=F(1,32), rhythmic=True):
    """Aligned independent channel staves; reject the entire excerpt on failure."""
    channels=tuple(channels)
    if not 1<=len(channels)<=16 or len(set(channels))!=len(channels):
        raise ValueError('Select 1–16 distinct channels')
    staves=[]
    for channel in channels:
        try:
            part=extract_notation(document, channel=channel, start_measure=start_measure,
                end_measure=end_measure, tolerance=tolerance, rhythmic=rhythmic, allow_silent=True)
        except ValueError as exc:
            raise UnsupportedPassage(f'Channel {channel+1}: {exc}') from exc
        staves.extend(part.staves)
    return NotationExcerpt(tuple(staves), part.title)
