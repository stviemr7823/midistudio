"""Shared, immutable attack evidence; no quantization or voice assignment."""
from dataclasses import dataclass
from fractions import Fraction
from collections import defaultdict

from midi_studio.score.musical_terminology import note_value


@dataclass(frozen=True, slots=True)
class AttackNote:
    source_index: int
    channel: int
    pitch: int
    velocity: int
    start_tick: int
    duration_ticks: int
    measure: int

    @property
    def end_tick(self):
        return self.start_tick + self.duration_ticks


@dataclass(frozen=True, slots=True)
class AttackGroup:
    start_tick: int
    notes: tuple[AttackNote, ...]

    @property
    def measure(self):
        return self.notes[0].measure


@dataclass(frozen=True, slots=True)
class AttackSpacing:
    start_tick: int
    end_tick: int
    start_measure: int
    end_measure: int
    note_value: str | None

    @property
    def ticks(self):
        return self.end_tick - self.start_tick

    @property
    def crosses_barline(self):
        return self.start_measure != self.end_measure


@dataclass(frozen=True, slots=True)
class ChannelAttacks:
    channel: int
    exact: tuple[AttackGroup, ...]
    approximate: tuple[AttackGroup, ...]
    exact_spacing: tuple[AttackSpacing, ...]
    approximate_spacing: tuple[AttackSpacing, ...]


@dataclass(frozen=True, slots=True)
class AttackRepresentation:
    ppqn: int
    tolerance_ticks: Fraction
    channels: tuple[ChannelAttacks, ...]
    excluded_indices: tuple[int, ...]
    source_note_count: int


def _group(rows, tolerance):
    groups = []
    for row in rows:
        # Anchor tolerance to first onset; never chain nearby attacks.
        # Do not absorb an attack across a measure boundary.
        if (not groups or row.start_tick - groups[-1][0].start_tick > tolerance
                or row.measure != groups[-1][0].measure):
            groups.append([])
        groups[-1].append(row)
    return tuple(AttackGroup(g[0].start_tick, tuple(g)) for g in groups)


def _spacing(groups, ppqn, tolerance):
    return tuple(AttackSpacing(a.start_tick, b.start_tick, a.measure, b.measure,
        note_value(b.start_tick-a.start_tick, ppqn, relative_tolerance=tolerance))
        for a,b in zip(groups, groups[1:]))


def build_attack_representation(notes, mapping, *, group_tolerance=Fraction(3,50),
                                value_tolerance=Fraction(1,10)):
    """Use extracted note array and existing MeasureMap, not a MIDI file.

    Note IDs are input row indices. Exclude percussion and zero-duration
    notes from pitched evidence explicitly. Both grouping views retain all
    admitted notes. Spacing measures successive group anchors, not written
    note values or uninterrupted melodic motion. No sustain pedal inference.
    """
    ppqn = mapping.ticks_per_beat
    group_tolerance = Fraction(str(group_tolerance))
    value_tolerance = Fraction(str(value_tolerance))
    if ppqn <= 0 or not 0 <= group_tolerance <= Fraction(1,10) or not 0 <= value_tolerance <= Fraction(1,10):
        raise ValueError('Invalid timing policy')
    tolerance = ppqn * group_tolerance
    by = defaultdict(list)
    excluded = []
    for i, row in enumerate(notes):
        ch,p,v,t,d = (int(row[k]) for k in ('channel','pitch','velocity','start_tick','duration_ticks'))
        if t < 0 or d < 0 or not 0 <= ch <= 15 or not 0 <= p <= 127:
            raise ValueError('Invalid note evidence')
        if ch == 9 or d == 0:
            excluded.append(i)
            continue
        if not mapping.measures:
            raise ValueError('No measure map for pitched notes')
        by[ch].append(AttackNote(i,ch,p,v,t,d,mapping.tick_to_bar(t)+1))
    channels = []
    for ch, rows in sorted(by.items()):
        rows.sort(key=lambda r:(r.start_tick,r.pitch,r.source_index))
        exact = _group(rows, 0)
        approximate = _group(rows, tolerance)
        channels.append(ChannelAttacks(ch,exact,approximate,
            _spacing(exact,ppqn,0),_spacing(approximate,ppqn,value_tolerance)))
    return AttackRepresentation(ppqn,tolerance,tuple(channels),tuple(excluded),len(notes))
