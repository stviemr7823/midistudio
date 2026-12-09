"""Minimal immutable musical notation structures."""

from dataclasses import dataclass
from fractions import Fraction

STEPS = "CDEFGAB"

DURATIONS = (
    Fraction(4),
    Fraction(2),
    Fraction(1),
    Fraction(1, 2),
    Fraction(1, 4),
    Fraction(1, 8),
)


@dataclass(frozen=True)
class NotatedPitch:
    step: str
    octave: int
    accidental: int = 0

    def __post_init__(self):
        if self.step not in tuple(STEPS):
            raise ValueError("Invalid pitch step")
        if self.accidental not in (-1, 0, 1):
            raise ValueError("Unsupported accidental")

    @property
    def diatonic_index(self):
        return self.octave * 7 + STEPS.index(self.step)

    @property
    def midi_pitch(self):
        semitones = (0, 2, 4, 5, 7, 9, 11)
        return (
            (self.octave + 1) * 12
            + semitones[STEPS.index(self.step)]
            + self.accidental
        )


@dataclass(frozen=True)
class NotatedEvent:
    onset: Fraction
    duration: Fraction
    pitches: tuple[NotatedPitch, ...] = ()
    fermata: bool = False

    @property
    def base_duration(self):
        return self.duration if self.duration in DURATIONS or (self.is_rest and self.duration == Fraction(1, 16)) else self.duration * Fraction(2, 3)

    @property
    def dotted(self):
        return self.duration != self.base_duration

    def __post_init__(self):
        if self.onset < 0:
            raise ValueError("Negative onset")
        if (self.base_duration not in DURATIONS
                and not (self.is_rest and self.duration == Fraction(1, 16))) or self.duration > 4:
            raise ValueError("Unsupported duration")

    @property
    def is_rest(self):
        return not self.pitches


@dataclass(frozen=True)
class NotatedMeasure:
    number: int
    events: tuple[NotatedEvent, ...]
    time_signature: tuple[int, int] = (4, 4)
    key_signature: int = 0

    @property
    def capacity(self):
        numerator, denominator = self.time_signature
        return Fraction(numerator * 4, denominator)

    def __post_init__(self):
        if self.number < 1:
            raise ValueError("Invalid measure number")

        if not -7 <= self.key_signature <= 7:
            raise ValueError("Invalid key signature")
        n, d = self.time_signature
        if n <= 0 or d not in (1, 2, 4, 8, 16):
            raise ValueError("Unsupported meter")

        previous_end = Fraction(0)

        for event in self.events:
            if event.onset < previous_end:
                raise ValueError("Overlapping events")
            previous_end = event.onset + event.duration
            if previous_end > self.capacity:
                raise ValueError("Measure overflow")


@dataclass(frozen=True)
class NotatedStaff:
    clef: str
    measures: tuple[NotatedMeasure, ...]
    label: str = ""

    def __post_init__(self):
        if self.clef not in ("treble", "bass", "alto"):
            raise ValueError("Unsupported clef")


@dataclass(frozen=True)
class NotationExcerpt:
    staves: tuple[NotatedStaff, ...]
    title: str = ""
    grand_staff: bool = False
    harmonic_snapshot: bool = False

    def __post_init__(self):
        if self.grand_staff and (len(self.staves) != 2 or
                tuple(s.clef for s in self.staves) != ("treble", "bass")):
            raise ValueError("Grand staff requires treble and bass")


def staff_position(pitch: NotatedPitch, clef: str) -> int:
    """Diatonic steps above the bottom staff line."""
    references = {
        "treble": NotatedPitch("E", 4),
        "bass": NotatedPitch("G", 2),
        "alto": NotatedPitch("F", 3),
    }
    return (
        pitch.diatonic_index
        - references[clef].diatonic_index
    )


def ledger_positions(position: int) -> tuple[int, ...]:
    if position < 0:
        return tuple(range(-2, position - 1, -2))
    if position > 8:
        return tuple(range(10, position + 1, 2))
    return ()


def accidental_marks(measure):
    """Accidentals to print, respecting the measure key signature."""
    state = {}
    output = []
    for event in measure.events:
        marks = {}
        for pitch in event.pitches:
            key = (pitch.step, pitch.octave)
            if pitch.accidental != state.get(key, key_defaults(measure.key_signature).get(pitch.step, 0)):
                marks[pitch] = pitch.accidental
            state[key] = pitch.accidental
        output.append(marks)
    return tuple(output)


def measure_layout(excerpt):
    """Shared columns; reserve space for dense rhythmic material."""
    count = max((len(s.measures) for s in excerpt.staves), default=0)
    result = []
    for i in range(count):
        measures = [s.measures[i] for s in excerpt.staves if i < len(s.measures)]
        changed = i > 0 and any(
            (s.measures[i].time_signature, s.measures[i].key_signature) != (s.measures[i-1].time_signature, s.measures[i-1].key_signature)
            for s in excerpt.staves if i < len(s.measures))
        inset = 92 + 12 * max(abs(s.measures[i].key_signature) + abs(s.measures[i-1].key_signature) for s in excerpt.staves if i < len(s.measures)) if changed else 44
        positions = sorted({e.onset / m.capacity for m in measures for e in m.events})
        gaps = [b-a for a,b in zip(positions, positions[1:])]
        gap = min(gaps, default=Fraction(1))
        # A minimum 42 logical pixels between distinct onsets.
        span = max(48, int(42 / gap + 0.999999))
        result.append((inset, span, inset + span + 24))
    return tuple(result)


def key_defaults(fifths):
    order = "FCGDAEB" if fifths > 0 else "BEADGCF"
    return {step: (1 if fifths > 0 else -1) for step in order[:abs(fifths)]}


def beam_groups(measure):
    """Adjacent, equal short values within a metrical beat; no partial beams."""
    n, d = measure.time_signature
    beat = Fraction(12 if d == 8 and n >= 6 and n % 3 == 0 else 4, d)
    groups, current = [], []
    for i, e in enumerate(measure.events):
        eligible = not e.is_rest and not e.dotted and e.duration <= Fraction(1, 2) and e.onset + e.duration <= (e.onset // beat + 1) * beat
        if current:
            prev = measure.events[current[-1]]
            if not eligible or prev.duration != e.duration or prev.onset + prev.duration != e.onset or prev.onset // beat != e.onset // beat:
                if len(current) > 1:
                    groups.append(tuple(current))
                current = []
        if eligible:
            current.append(i)
    if len(current) > 1:
        groups.append(tuple(current))
    return tuple(groups)
