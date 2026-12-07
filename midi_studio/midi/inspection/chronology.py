"""Deterministic chronological interpretation of MIDI evidence."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction

from midi_studio.midi.measure_map import (
    MeasureMap,
    build_measure_map,
)

from midi_studio.midi.source import (
    build_tempo_timeline,
)

from .models import MidiEvent, MidiInventory
from .inventory import chronological_events


@dataclass(frozen=True, slots=True)
class TimingConflict:
    tick: int
    message_type: str
    identities: tuple[tuple[int, int], ...]
    values: tuple


@dataclass(frozen=True, slots=True)
class TempoSegment:
    tick: int
    elapsed_seconds: float
    tempo_us: int
    identity: tuple[int, int] | None


@dataclass(frozen=True, slots=True)
class MeterDeclaration:
    tick: int
    numerator: int
    denominator: int
    identity: tuple[int, int] | None


@dataclass(frozen=True, slots=True)
class MusicalPosition:
    tick: int
    elapsed_seconds: float
    measure: int
    beat: int
    beat_fraction: Fraction
    tempo_us: int
    tempo_identity: tuple[int, int] | None
    numerator: int
    denominator: int
    meter_identity: tuple[int, int] | None

    @property
    def bpm(self) -> float:
        return 60_000_000 / self.tempo_us

    @property
    def tempo_is_default(self) -> bool:
        return self.tempo_identity is None

    @property
    def meter_is_default(self) -> bool:
        return self.meter_identity is None


@dataclass(frozen=True, slots=True)
class PositionedEvent:
    event: MidiEvent
    position: MusicalPosition


@dataclass(frozen=True, slots=True)
class MidiChronology:
    ticks_per_quarter: int
    end_tick: int
    events: tuple[MidiEvent, ...]
    event_ticks: tuple[int, ...]
    tempo_segments: tuple[TempoSegment, ...]
    tempo_ticks: tuple[int, ...]
    meter_declarations: tuple[MeterDeclaration, ...]
    meter_ticks: tuple[int, ...]
    measure_map: MeasureMap
    conflicts: tuple[TimingConflict, ...]

    def position_at(self, tick: int) -> MusicalPosition:
        """Return the prevailing timing at an absolute tick."""

        if not isinstance(tick, int):
            raise TypeError("Tick must be an integer")

        if not 0 <= tick <= self.end_tick:
            raise ValueError("Tick outside chronology")

        ti = bisect_right(self.tempo_ticks, tick) - 1
        tempo = self.tempo_segments[ti]

        elapsed = (
            tempo.elapsed_seconds
            + (tick - tempo.tick)
            * tempo.tempo_us
            / (self.ticks_per_quarter * 1_000_000)
        )

        bar_index = self.measure_map.tick_to_bar(tick)
        measure = self.measure_map.measures[bar_index]

        # At a nonempty terminal endpoint, attribute
        # the position to the last occupied measure.
        # A declaration at that endpoint remains in
        # the inventory and meter declaration history.
        if tick == self.end_tick and tick > 0:
            mi = bisect_left(self.meter_ticks, tick) - 1
        else:
            mi = bisect_right(self.meter_ticks, tick) - 1

        meter = self.meter_declarations[mi]

        beat_length = Fraction(
            self.ticks_per_quarter * 4,
            measure.denominator,
        )

        offset = Fraction(tick) - measure.start_tick
        beat_offset = offset / beat_length

        _, beat = self.measure_map.tick_to_bar_beat(tick)

        # At the terminal endpoint, retain the existing
        # MeasureMap convention. Fraction 1 indicates
        # the end of the final occupied beat.
        fraction = beat_offset - (beat - 1)

        return MusicalPosition(
            tick=tick,
            elapsed_seconds=elapsed,
            measure=bar_index + 1,
            beat=beat,
            beat_fraction=fraction,
            tempo_us=tempo.tempo_us,
            tempo_identity=tempo.identity,
            numerator=measure.numerator,
            denominator=measure.denominator,
            meter_identity=meter.identity,
        )

    def events_between(
        self,
        start_tick: int,
        end_tick: int,
    ) -> tuple[MidiEvent, ...]:
        """Return events in the inclusive tick interval."""

        if not 0 <= start_tick <= end_tick <= self.end_tick:
            raise ValueError("Invalid tick interval")

        first = bisect_left(
            self.event_ticks, start_tick
        )

        last = bisect_right(
            self.event_ticks, end_tick
        )

        return self.events[first:last]

    def positioned_events(
        self,
        start_tick: int,
        end_tick: int,
    ) -> tuple[PositionedEvent, ...]:

        return tuple(
            PositionedEvent(
                event=event,
                position=self.position_at(
                    event.absolute_tick
                ),
            )
            for event in self.events_between(
                start_tick, end_tick
            )
        )


def build_chronology(
    inventory: MidiInventory,
) -> MidiChronology:
    """Build a shared PPQN chronology without altering evidence."""

    if inventory.midi_format not in (0, 1):
        raise ValueError(
            "Shared chronology requires MIDI format 0 or 1"
        )

    if inventory.timing_division <= 0:
        raise ValueError(
            "Musical chronology requires positive PPQN timing"
        )

    tpb = inventory.timing_division
    events = chronological_events(inventory)

    end_tick = max(
        (track.end_tick for track in inventory.tracks),
        default=0,
    )

    tempos = defaultdict(list)
    meters = defaultdict(list)

    for event in events:
        if event.message_type == "set_tempo":
            value = event.value("tempo")

            if not isinstance(value, int) or value <= 0:
                raise ValueError(
                    f"Invalid tempo at {event.identity}"
                )

            tempos[event.absolute_tick].append(
                (event, value)
            )

        elif event.message_type == "time_signature":
            numerator = event.value("numerator")
            denominator = event.value("denominator")

            if (
                not isinstance(numerator, int)
                or not isinstance(denominator, int)
                or numerator <= 0
                or denominator <= 0
                or denominator & (denominator - 1)
            ):
                raise ValueError(
                    f"Invalid meter at {event.identity}"
                )

            meters[event.absolute_tick].append(
                (event, (numerator, denominator))
            )

    conflicts = []

    for message_type, declarations in (
        ("set_tempo", tempos),
        ("time_signature", meters),
    ):
        for tick, group in sorted(
            declarations.items()
        ):
            values = tuple(
                value for _, value in group
            )

            # Within a track, event ordering is known.
            # Only disagreement between final declarations
            # from different tracks constitutes ambiguity.
            final_by_track = {
                event.track_index: value
                for event, value in group
            }

            if len(set(final_by_track.values())) > 1:
                conflicts.append(
                    TimingConflict(
                        tick=tick,
                        message_type=message_type,
                        identities=tuple(
                            e.identity for e, _ in group
                        ),
                        values=values,
                    )
                )

    # Same-tick conflicts use the last event in the
    # deterministic track/event ordering. This is an
    # inspection convention, not guaranteed device order.
    tempo_winners = {
        tick: group[-1]
        for tick, group in tempos.items()
    }

    raw_tempos = [
        (tick, value)
        for tick, (_, value) in sorted(
            tempo_winners.items()
        )
    ]

    timeline = build_tempo_timeline(
        raw_tempos, tpb
    )

    tempo_segments = tuple(
        TempoSegment(
            tick=point.tick,
            elapsed_seconds=point.time_sec,
            tempo_us=point.tempo_us,
            identity=(
                tempo_winners[point.tick][0].identity
                if point.tick in tempo_winners
                else None
            ),
        )
        for point in timeline
    )

    meter_records = {
        0: MeterDeclaration(0, 4, 4, None)
    }

    for tick, group in sorted(meters.items()):
        event, value = group[-1]

        meter_records[tick] = MeterDeclaration(
            tick=tick,
            numerator=value[0],
            denominator=value[1],
            identity=event.identity,
        )

    meter_declarations = tuple(
        declaration
        for _, declaration in sorted(
            meter_records.items()
        )
    )

    measure_map = build_measure_map(
        tpb,
        end_tick,
        (
            (
                declaration.tick,
                declaration.numerator,
                declaration.denominator,
            )
            for declaration in meter_declarations
        ),
    )

    return MidiChronology(
        ticks_per_quarter=tpb,
        end_tick=end_tick,
        events=events,
        event_ticks=tuple(
            e.absolute_tick for e in events
        ),
        tempo_segments=tempo_segments,
        tempo_ticks=tuple(
            t.tick for t in tempo_segments
        ),
        meter_declarations=meter_declarations,
        meter_ticks=tuple(
            m.tick for m in meter_declarations
        ),
        measure_map=measure_map,
        conflicts=tuple(
            sorted(
                conflicts,
                key=lambda c: (
                    c.tick, c.message_type
                ),
            )
        ),
    )
