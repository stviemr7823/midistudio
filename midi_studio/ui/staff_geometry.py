"""Grand-staff pitch and interval geometry, independent of Qt and analysis."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
from typing import Sequence

import numpy as np

from midi_studio.midi.models import KeySig

# Positions count diatonic steps upward from the bottom staff line.
_SHARP = ((0, ''), (0, '♯'), (1, ''), (1, '♯'), (2, ''), (3, ''),
          (3, '♯'), (4, ''), (4, '♯'), (5, ''), (5, '♯'), (6, ''))
_FLAT = ((0, ''), (1, '♭'), (1, ''), (2, '♭'), (2, ''), (3, ''),
         (4, '♭'), (4, ''), (5, '♭'), (5, ''), (6, '♭'), (6, ''))
_FLAT_KEYS = frozenset(('F', 'Bb', 'Eb', 'Ab', 'Db', 'Gb', 'Cb',
                        'Dm', 'Gm', 'Cm', 'Fm', 'Bbm', 'Ebm', 'Abm'))


@dataclass(frozen=True, slots=True)
class StaffPitch:
    staff: str
    step: int
    accidental: str
    ledger_steps: tuple[int, ...]


@lru_cache(maxsize=256)
def staff_pitch(pitch: int, prefer_flats: bool = False) -> StaffPitch:
    """Map a MIDI pitch to a staff; C4 belongs to treble, B3 to bass.

    Natural notes have no symbol; chromatic notes carry explicit accidentals.
    No key signature is engraved and no accidental carry-over is implied.
    """
    if not 0 <= pitch <= 127:
        raise ValueError('Invalid MIDI pitch')
    octave, pc = divmod(pitch, 12)
    letter, accidental = (_FLAT if prefer_flats else _SHARP)[pc]
    absolute = octave * 7 + letter
    treble = pitch >= 60
    # MIDI octave index 5 is scientific octave 4 (C4 = MIDI 60).
    bottom = 5 * 7 + 2 if treble else 3 * 7 + 4  # E4 / G2
    step = absolute - bottom
    ledger = (tuple(range(-2, step - 1, -2)) if step < 0 else
              tuple(range(10, step + 1, 2)))
    return StaffPitch('treble' if treble else 'bass', step, accidental, ledger)


@dataclass(frozen=True, slots=True)
class StaffNote:
    channel: int
    pitch: int
    start_tick: int
    end_tick: int
    placement: StaffPitch

    def sounding_at(self, tick: float) -> bool:
        return self.start_tick <= tick < self.end_tick


@dataclass(frozen=True, slots=True)
class _IntervalNode:
    center: int
    by_start: tuple[StaffNote, ...]
    by_end: tuple[StaffNote, ...]
    left: _IntervalNode | None
    right: _IntervalNode | None


def _index(notes: tuple[StaffNote, ...]) -> _IntervalNode | None:
    if not notes:
        return None
    center = notes[len(notes) // 2].start_tick
    left, middle, right = [], [], []
    for note in notes:
        if note.end_tick < center:
            left.append(note)
        elif note.start_tick > center:
            right.append(note)
        else:
            middle.append(note)
    return _IntervalNode(center, tuple(middle),
                         tuple(sorted(middle, key=lambda n: n.end_tick, reverse=True)),
                         _index(tuple(left)), _index(tuple(right)))


def _query(node: _IntervalNode | None, lo: float, hi: float,
           visible: Sequence[bool], result: list[StaffNote]) -> None:
    if node is None:
        return
    if hi < node.center:
        for note in node.by_start:
            if note.start_tick > hi:
                break
            if visible[note.channel]:
                result.append(note)
        _query(node.left, lo, hi, visible, result)
    elif lo > node.center:
        for note in node.by_end:
            if note.end_tick < lo:
                break
            if visible[note.channel]:
                result.append(note)
        _query(node.right, lo, hi, visible, result)
    else:
        result.extend(n for n in node.by_start if visible[n.channel])
        _query(node.left, lo, hi, visible, result)
        _query(node.right, lo, hi, visible, result)


@dataclass(frozen=True, slots=True)
class StaffGeometry:
    notes: tuple[StaffNote, ...]
    _root: _IntervalNode | None

    def visible_notes(self, lower: float, upper: float,
                      visible: Sequence[bool]) -> tuple[StaffNote, ...]:
        """Closed interval intersection; sounding state is separately half-open."""
        if len(visible) != 16:
            raise ValueError('Expected 16 channel visibility flags')
        if upper < lower:
            return ()
        result: list[StaffNote] = []
        _query(self._root, lower, upper, visible, result)
        return tuple(sorted(result, key=lambda n: (n.start_tick, n.channel, n.pitch, n.end_tick)))


def build_staff_geometry(notes: np.ndarray,
                         key_signatures: Sequence[KeySig] = ()) -> StaffGeometry:
    """Use declared MIDI keys only, not unqualified inferred tonal estimates."""
    keys = sorted((k for k in key_signatures if not k.detected), key=lambda k: k.tick)
    ticks = [k.tick for k in keys]
    result = []
    for row in notes:
        channel, pitch = int(row['channel']), int(row['pitch'])
        if channel == 9 or not row['velocity']:
            continue
        start, duration = int(row['start_tick']), int(row['duration_ticks'])
        if not 0 <= channel < 16 or start < 0 or duration < 0:
            raise ValueError('Invalid note evidence')
        i = bisect_right(ticks, start) - 1
        flats = i >= 0 and keys[i].key in _FLAT_KEYS
        result.append(StaffNote(channel, pitch, start, start + duration,
                                staff_pitch(pitch, flats)))
    ordered = tuple(sorted(result, key=lambda n: (n.start_tick, n.channel, n.pitch, n.end_tick)))
    return StaffGeometry(ordered, _index(ordered))
