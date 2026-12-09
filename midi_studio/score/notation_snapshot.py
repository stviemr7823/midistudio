"""Exact, duration-independent harmonic excerpts from existing MIDI note evidence."""
from fractions import Fraction as F
from midi_studio.score.notation import NotatedEvent, NotatedMeasure, NotatedStaff, NotationExcerpt
from midi_studio.score.notation_extract import spell, MAJOR, MINOR


def extract_harmonic_snapshot(document, *, measure, beat=1, channels=None, prevailing_key=None):
    """One-based measure and denominator-note beat (Fraction allowed); zero-based channels.

    Notes sound on [start_tick, end_tick). No quantization or pedal inference.
    Duplicate MIDI pitches collapse, but octave doublings remain. Silence is valid.
    """
    mp = document.measure_map
    if mp is None or document.ticks_per_beat <= 0 or mp.ticks_per_beat != document.ticks_per_beat:
        raise ValueError('Valid measure map required')
    if not isinstance(measure, int) or not 1 <= measure <= mp.bar_count:
        raise ValueError('Invalid measure')
    m = mp.measures[measure-1]
    beat = F(str(beat))
    tick = m.start_tick + (beat-1)*F(4*mp.ticks_per_beat, m.denominator)
    if not m.start_tick <= tick < m.end_tick:
        raise ValueError('Beat outside occupied measure')
    allowed = set(range(16)) - {9} if channels is None else set(channels)
    if not allowed <= (set(range(16)) - {9}):
        raise ValueError('Invalid pitched channel')
    pitches = set()
    for row in document.notes:
        if int(row['channel']) not in allowed:
            continue
        start, duration, pitch = (int(row[k]) for k in ('start_tick','duration_ticks','pitch'))
        if start < 0 or duration < 0 or not 0 <= pitch <= 127:
            raise ValueError('Invalid MIDI note')
        if start <= tick < start+duration:
            pitches.add(pitch)
    keys = sorted((k for k in document.key_signatures if not k.detected and k.tick <= tick),key=lambda k:k.tick)
    key = prevailing_key if prevailing_key is not None else (keys[-1].key if keys else 'C')
    table = MINOR if key.endswith('m') else MAJOR
    if key not in table:
        raise ValueError(f'Unknown key {key}')
    fifths = table.index(key)-7
    staves = []
    for clef, subset in [('treble', [p for p in pitches if p>=60]), ('bass',[p for p in pitches if p<60])]:
        # A synthetic one-quarter container: the snapshot renderer hides meter and stems.
        events = (NotatedEvent(F(0),F(1),tuple(spell(p,fifths) for p in sorted(subset))),) if subset else ()
        staves.append(NotatedStaff(clef,(NotatedMeasure(measure,events,(1,4),fifths),)))
    title = f'Measure {measure}, beat {beat} — ' + ('sounding pitches' if pitches else 'silence')
    return NotationExcerpt(tuple(staves),title,grand_staff=True,harmonic_snapshot=True)
