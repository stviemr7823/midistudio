"""Passage-based deterministic MIDI tempo transformations.

All intervals are half-open: [start_tick, end_tick).

Unrelated MIDI events retain their absolute musical positions.
No Qt, playback or language-model dependencies.
"""

from dataclasses import dataclass
from fractions import Fraction
from math import ceil, isfinite

import mido


DEFAULT_TEMPO = 500000

MIN_BPM = 20.0
MAX_BPM = 400.0

MAX_RAMP_POINTS = 256


@dataclass(frozen=True, slots=True)
class TempoEvent:
    tick: int
    tempo: int

    @property
    def bpm(self):
        return 60000000 / self.tempo


@dataclass(frozen=True, slots=True)
class TempoEditResult:
    start_tick: int
    end_tick: int
    original_events: tuple
    proposed_events: tuple

    @property
    def changed(self):
        return self.original_events != self.proposed_events


def _validate_midi(midi):
    if midi.type not in (0, 1):
        raise ValueError(
            "Tempo editing requires synchronous MIDI "
            "format 0 or 1"
        )

    if midi.ticks_per_beat <= 0:
        raise ValueError(
            "SMPTE timing is not supported"
        )

    if not midi.tracks:
        raise ValueError("MIDI has no tracks")


def composition_extent(midi):
    _validate_midi(midi)

    return max(
        (
            sum(message.time for message in track)
            for track in midi.tracks
        ),
        default=0,
    )


def _bounds(midi, start_tick, end_tick):
    _validate_midi(midi)

    if not all(
        isfinite(value)
        for value in (start_tick, end_tick)
    ):
        raise ValueError("Invalid musical interval")

    start = Fraction(start_tick)
    end = Fraction(end_tick)

    extent = composition_extent(midi)

    if not 0 <= start < end <= extent:
        raise ValueError(
            "Tempo selection outside composition"
        )

    # Preserve half-open membership for events
    # whose positions are integer MIDI ticks.

    start = ceil(start)
    end = ceil(end)

    if end <= start:
        raise ValueError(
            "Selection contains no MIDI ticks"
        )

    return start, end


def bpm_to_tempo(bpm):
    bpm = float(bpm)

    if (
        not isfinite(bpm)
        or not MIN_BPM <= bpm <= MAX_BPM
    ):
        raise ValueError(
            f"Tempo must be {MIN_BPM:g}"
            f"–{MAX_BPM:g} BPM"
        )

    return round(60000000 / bpm)


def tempo_events(midi):
    """Effective tempo map in deterministic event order.

    The last tempo event at a shared absolute tick
    prevails, using track order and event order.
    """

    _validate_midi(midi)

    effective = {0: DEFAULT_TEMPO}

    collected = []

    for track_index, track in enumerate(midi.tracks):
        tick = 0

        for event_index, message in enumerate(track):
            tick += message.time

            if message.type == "set_tempo":
                if not 1 <= message.tempo <= 0xFFFFFF:
                    raise ValueError(
                        "Invalid source tempo"
                    )

                collected.append((
                    tick,
                    track_index,
                    event_index,
                    message.tempo,
                ))

    for tick, _, _, tempo in sorted(collected):
        effective[tick] = tempo

    return tuple(
        TempoEvent(tick, tempo)
        for tick, tempo in sorted(effective.items())
    )


def prevailing_tempo(events, tick):
    tempo = DEFAULT_TEMPO

    for event in events:
        if event.tick > tick:
            break

        tempo = event.tempo

    return tempo


def _compact(events):
    """Remove redundant changes from an effective map."""

    result = []

    for event in events:
        if result and (
            result[-1].tempo == event.tempo
        ):
            continue

        result.append(event)

    return tuple(result)


def _prepare_result(
    midi,
    start,
    end,
    generated,
):
    original = tempo_events(midi)

    # Include the original prevailing state before
    # and after the edited interval.

    effective = {
        event.tick: event.tempo
        for event in original
        if not start <= event.tick < end
    }

    for event in generated:
        effective[event.tick] = event.tempo

    if end < composition_extent(midi):
        effective[end] = prevailing_tempo(
            original, end
        )

    proposed = tuple(
        TempoEvent(tick, tempo)
        for tick, tempo in sorted(effective.items())
    )

    # Effective-map equality ignores redundant
    # tempo events and avoids needless transactions.

    if _compact(original) == _compact(proposed):
        proposed = original

    return TempoEditResult(
        start,
        end,
        original,
        proposed,
    )


def plan_set_tempo(
    midi,
    start_tick,
    end_tick,
    bpm,
):
    start, end = _bounds(
        midi, start_tick, end_tick
    )

    return _prepare_result(
        midi,
        start,
        end,
        [TempoEvent(
            start,
            bpm_to_tempo(bpm),
        )],
    )


def plan_scale_tempo(
    midi,
    start_tick,
    end_tick,
    factor,
):
    start, end = _bounds(
        midi, start_tick, end_tick
    )

    factor = float(factor)

    if not isfinite(factor) or factor <= 0:
        raise ValueError("Invalid tempo scale")

    original = tempo_events(midi)

    if factor == 1.0:
        return TempoEditResult(
            start,
            end,
            original,
            original,
        )

    original_start = prevailing_tempo(
        original, start
    )

    def scaled(tempo):
        return bpm_to_tempo(
            60000000 / tempo * factor
        )

    generated = [
        TempoEvent(
            start,
            scaled(original_start),
        )
    ]

    generated.extend(
        TempoEvent(
            event.tick,
            scaled(event.tempo),
        )
        for event in original
        if start < event.tick < end
    )

    return _prepare_result(
        midi, start, end, generated
    )


def plan_tempo_ramp(
    midi,
    start_tick,
    end_tick,
    start_bpm,
    end_bpm,
):
    start, end = _bounds(
        midi, start_tick, end_tick
    )

    first = bpm_to_tempo(start_bpm)
    final = bpm_to_tempo(end_bpm)

    length = end - start

    if length == 1:
        if first != final:
            raise ValueError(
                "Selection too short for tempo ramp"
            )

        return plan_set_tempo(
            midi,
            start,
            end,
            start_bpm,
        )

    # Include both endpoints within the half-open
    # interval, with a separate restoration at end.

    distance = length - 1

    nominal_step = max(
        1,
        midi.ticks_per_beat // 8,
    )

    intervals = min(
        MAX_RAMP_POINTS - 1,
        max(
            1,
            ceil(distance / nominal_step),
        ),
    )

    generated = []

    for index in range(intervals + 1):
        offset = round(
            distance * index / intervals
        )

        ratio = offset / distance

        bpm = (
            float(start_bpm)
            + (
                float(end_bpm)
                - float(start_bpm)
            ) * ratio
        )

        generated.append(
            TempoEvent(
                start + offset,
                bpm_to_tempo(bpm),
            )
        )

    return _prepare_result(
        midi,
        start,
        end,
        _compact(generated),
    )


def apply_tempo_plan(midi, plan):
    """Apply a preview plan to an in-memory MIDI candidate.

    Reject a plan whose original effective tempo map
    no longer matches the candidate.

    WorkingMidi remains responsible for publication,
    validation, revision ownership and history.
    """

    if not isinstance(plan, TempoEditResult):
        raise TypeError("Invalid tempo edit plan")

    start, end = _bounds(
        midi,
        plan.start_tick,
        plan.end_tick,
    )

    original = tempo_events(midi)

    if original != plan.original_events:
        raise RuntimeError(
            "Tempo plan no longer matches source"
        )

    if not plan.changed:
        return False

    generated = [
        event
        for event in plan.proposed_events
        if start <= event.tick < end
    ]

    # Preserve any existing tempo event at the
    # interval's end instead of replacing it.

    existing_end = any(
        event.tick == end
        for event in original
    )

    restoration = [
        event
        for event in plan.proposed_events
        if event.tick == end
    ]

    if restoration and not existing_end:
        generated.extend(restoration)

    # Remove only tempo events inside the
    # selected interval. Preserve absolute ticks
    # for every other message.

    tracks = []

    for track in midi.tracks:
        entries = []
        tick = 0

        for index, message in enumerate(track):
            tick += message.time

            if (
                message.type == "set_tempo"
                and start <= tick < end
            ):
                continue

            entries.append((
                tick,
                index,
                message,
            ))

        tracks.append(entries)

    # Place the new global tempo events in the
    # conductor track, before other events sharing
    # the same tick.

    for event in generated:
        tracks[0].append((
            event.tick,
            -1,
            mido.MetaMessage(
                "set_tempo",
                tempo=event.tempo,
                time=0,
            ),
        ))

    # Tempo insertion may extend the conductor
    # beyond its previous end-of-track marker.

    if generated:
        latest = max(
            event.tick for event in generated
        )

        tracks[0] = [
            (
                max(tick, latest)
                if message.type == "end_of_track"
                else tick,
                index,
                message,
            )
            for tick, index, message in tracks[0]
        ]

    candidates = []

    for entries in tracks:
        previous = 0

        rebuilt = mido.MidiTrack()

        for tick, _, message in sorted(
            entries,
            key=lambda entry: (
                entry[0], entry[1]
            ),
        ):
            rebuilt.append(
                message.copy(
                    time=tick - previous
                )
            )

            previous = tick

        candidates.append(rebuilt)

    # Validate the effective tempo result before
    # replacing the candidate's tracks.

    verification = mido.MidiFile(
        type=midi.type,
        ticks_per_beat=midi.ticks_per_beat,
        tracks=candidates,
    )

    if _compact(
        tempo_events(verification)
    ) != _compact(
        plan.proposed_events
    ):
        raise RuntimeError(
            "Tempo transformation verification failed"
        )

    midi.tracks[:] = candidates

    return True


def set_passage_tempo(
    midi,
    start_tick,
    end_tick,
    bpm,
):
    return apply_tempo_plan(
        midi,
        plan_set_tempo(
            midi,
            start_tick,
            end_tick,
            bpm,
        ),
    )


def scale_passage_tempo(
    midi,
    start_tick,
    end_tick,
    factor,
):
    return apply_tempo_plan(
        midi,
        plan_scale_tempo(
            midi,
            start_tick,
            end_tick,
            factor,
        ),
    )


def ramp_passage_tempo(
    midi,
    start_tick,
    end_tick,
    start_bpm,
    end_bpm,
):
    return apply_tempo_plan(
        midi,
        plan_tempo_ramp(
            midi,
            start_tick,
            end_tick,
            start_bpm,
            end_bpm,
        ),
    )


def plan_tempo_contour(
    midi,
    start_tick,
    end_tick,
    points,
):
    """Replace a passage with a bounded drawn contour.

    Control points use absolute MIDI ticks and BPM.
    Repeated positions retain the last drawn value.
    Linear interpolation occurs in BPM.

    The first and last drawn values extend to the
    selected passage boundaries.
    """

    from bisect import bisect_right

    start, end = _bounds(
        midi, start_tick, end_tick
    )

    controls = {}

    for tick, bpm in points:
        if not isfinite(tick):
            raise ValueError(
                "Invalid contour position"
            )

        bpm_to_tempo(bpm)

        position = min(
            end - 1,
            max(start, round(tick)),
        )

        controls[position] = float(bpm)

    if not controls:
        raise ValueError("Empty tempo contour")

    positions = sorted(controls)

    controls.setdefault(
        start, controls[positions[0]]
    )

    controls.setdefault(
        end - 1, controls[positions[-1]]
    )

    positions = sorted(controls)

    # Bound the number of generated events.
    # Keep drawn control points when possible.

    if len(positions) > MAX_RAMP_POINTS:
        indexes = {
            round(
                i * (len(positions) - 1)
                / (MAX_RAMP_POINTS - 1)
            )
            for i in range(MAX_RAMP_POINTS)
        }

        positions = [
            positions[i]
            for i in sorted(indexes)
        ]

    remaining = (
        MAX_RAMP_POINTS - len(positions)
    )

    ticks = set(positions)

    distance = end - start - 1

    nominal_step = max(
        1, midi.ticks_per_beat // 8
    )

    if distance > 0 and remaining > 0:
        intervals = min(
            remaining + 1,
            max(
                1,
                ceil(distance / nominal_step),
            ),
        )

        ticks.update(
            start + round(
                distance * i / intervals
            )
            for i in range(1, intervals)
        )

    generated = []

    for tick in sorted(ticks):
        index = max(
            0,
            bisect_right(
                positions, tick
            ) - 1,
        )

        a = positions[index]

        if index + 1 == len(positions):
            bpm = controls[a]

        else:
            b = positions[index + 1]

            ratio = (
                (tick - a) / (b - a)
                if b > a else 0
            )

            bpm = (
                controls[a]
                + (
                    controls[b] - controls[a]
                ) * ratio
            )

        generated.append(
            TempoEvent(
                tick, bpm_to_tempo(bpm)
            )
        )

    return _prepare_result(
        midi,
        start,
        end,
        _compact(generated),
    )
