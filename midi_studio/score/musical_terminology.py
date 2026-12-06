"""Conservative musician-facing labels; no inference or evidence mutation."""
from fractions import Fraction
from math import isfinite

TEMPO_BANDS = ((40, 'Grave'), (60, 'Largo'), (66, 'Larghetto'),
               (76, 'Adagio'), (108, 'Andante'), (120, 'Moderato'),
               (132, 'Allegretto'), (168, 'Allegro'), (176, 'Vivace'),
               (float('inf'), 'Presto'))


def meter_description(n, d):
    """Conventional grouping only, not a recovered conducting pattern."""
    if type(n) is not int or type(d) is not int or n <= 0 or d <= 0 or d & (d-1):
        raise ValueError('Invalid meter')
    if n in (2, 3, 4):
        return 'simple ' + {2:'duple', 3:'triple', 4:'quadruple'}[n]
    if n in (6, 9, 12) and d in (4, 8, 16):
        return 'compound ' + {6:'duple', 9:'triple', 12:'quadruple'}[n]
    return None


def conventional_beat(n, d):
    kind = meter_description(n, d)
    if kind is None:
        return None
    return Fraction(12 if kind.startswith('compound') else 4, d)


# All values expressed in quarter-note units, never absolute ticks.
_BASE = tuple((Fraction(4, 2**i), name) for i, name in enumerate(
    ('whole', 'half', 'quarter', 'eighth', 'sixteenth', 'thirty-second', 'sixty-fourth')))
_VALUES = {base * factor: prefix + name + ' note' + suffix
           for base, name in _BASE
           for factor, prefix, suffix in ((Fraction(1), '', ''),
               (Fraction(3,2), 'dotted ', ''), (Fraction(7,4), 'double-dotted ', ''),
               (Fraction(2,3), '', ' triplet'))}


def note_value(ticks, ppqn, *, relative_tolerance=0):
    """Label a measured duration/spacing, not an inferred written note.

    Exact by default. Optional tolerance is relative to candidate value.
    Abstain when no unique nearest candidate qualifies.
    """
    if type(ppqn) is not int or ppqn <= 0:
        raise ValueError('Invalid PPQN')
    q = Fraction(ticks) / ppqn
    tol = Fraction(str(relative_tolerance))
    if q <= 0 or not 0 <= tol <= Fraction(1, 10):
        raise ValueError('Invalid duration or tolerance')
    if q in _VALUES:
        return _VALUES[q]
    matches = sorted((abs(q-v)/v, label) for v,label in _VALUES.items()
                     if abs(q-v)/v <= tol)
    if not matches or (len(matches)>1 and matches[0][0] == matches[1][0]):
        return None
    return 'approximately ' + matches[0][1]


def tempo_description(quarter_bpm, meters):
    """Return conventional pulse and editorial designation, or None."""
    rate = float(quarter_bpm)
    if not isfinite(rate) or rate <= 0:
        raise ValueError('Invalid tempo')
    beats = {conventional_beat(n,d) for n,d in meters}
    if len(beats) != 1 or None in beats:
        return None
    beat = beats.pop()
    bpm = rate / float(beat)
    label = 'Prestissimo' if bpm > 200 else next(label for upper,label in TEMPO_BANDS if bpm < upper)
    return {'designation': label, 'beat_quarters': beat, 'beat_bpm': bpm,
            'qualification': 'approximate tempo range, not a score marking'}


def melodic_interval(semitones):
    """Unspelled MIDI intervals: retain enharmonic ambiguity."""
    if type(semitones) is not int:
        raise ValueError('Expected integer semitones')
    if semitones == 0:
        return 'repeated pitch'
    size = abs(semitones)
    names = {1:'semitone', 2:'whole tone', 3:'minor third or augmented second',
             4:'major third or diminished fourth', 5:'perfect fourth or augmented third',
             6:'tritone', 7:'perfect fifth or diminished sixth',
             8:'minor sixth or augmented fifth', 9:'major sixth or diminished seventh',
             10:'minor seventh or augmented sixth', 11:'major seventh or diminished octave',
             12:'octave'}
    label = names.get(size)
    if label is None:
        octaves, remainder = divmod(size,12)
        label = f'{octaves} octave' + ('s' if octaves != 1 else '')
        if remainder:
            label += f' plus {remainder} semitone' + ('s' if remainder != 1 else '')
    return ('ascending ' if semitones > 0 else 'descending ') + label
