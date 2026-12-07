"""Unified, read-only MIDI inspection interface.

Provides deterministic evidence for graphical inspection
and future language-model-assisted MIDI operations.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import mido

from .models import MidiEvent, MidiInventory

from .inventory import (
    inspect_midi,
    inspect_file,
    message_counts,
    controller_counts,
    iter_events,
)

from .chronology import (
    MidiChronology,
    MusicalPosition,
    PositionedEvent,
    build_chronology,
)

from .instrumentation import (
    Route,
    InstrumentState,
    InstrumentationIndex,
    build_instrumentation,
)

from .controllers import (
    ControllerIndex,
    ControllerKey,
    ControllerInstruction,
    build_controllers,
)

from .performance_state import (
    PerformanceIndex,
    PerformanceKey,
    InterpretedValue,
    build_performance_state,
)


NOTE_TYPES = frozenset({
    "note_on",
    "note_off",
})

DEFAULT_EVENT_LIMIT = 100
MAX_EVENT_LIMIT = 1000

COMMON_CONTROLLERS = (
    7, 10, 11, 64, 66, 67, 91, 93
)


@dataclass(frozen=True, slots=True)
class FileSummary:

    midi_format: int
    timing_division: int
    timing_mode: str
    track_count: int
    event_count: int
    note_message_count: int
    non_note_message_count: int

    message_counts: tuple[tuple[str, int], ...]
    controller_counts: tuple[tuple[int, int], ...]

    route_count: int

    measures: int | None
    duration_seconds: float | None

    chronology_available: bool
    chronology_unavailable_reason: str | None


@dataclass(frozen=True, slots=True)
class Observation:

    category: str
    tick: int
    route: Route | None
    identities: tuple[tuple[int, int], ...]
    description: str


@dataclass(frozen=True, slots=True)
class EventPage:

    events: tuple[PositionedEvent, ...]
    total_matches: int
    offset: int
    limit: int

    @property
    def has_more(self) -> bool:
        return (
            self.offset + len(self.events)
            < self.total_matches
        )

    @property
    def next_offset(self) -> int | None:
        if not self.has_more:
            return None

        return self.offset + len(self.events)


@dataclass(frozen=True, slots=True)
class RouteState:

    route: Route
    position: MusicalPosition
    instrumentation: InstrumentState

    controllers: tuple[
        tuple[int, InterpretedValue], ...
    ]

    pitchwheel: InterpretedValue
    aftertouch: InterpretedValue

    polyphonic_pressure: tuple[
        tuple[int, InterpretedValue], ...
    ]

    observations: tuple[Observation, ...]

    @property
    def controller_values(self):
        return dict(self.controllers)


@dataclass(frozen=True, slots=True)
class MidiInspection:

    inventory: MidiInventory

    chronology: MidiChronology | None

    instrumentation: InstrumentationIndex | None

    controllers: ControllerIndex | None

    performance: PerformanceIndex | None

    known_routes: tuple[Route, ...]

    warnings: tuple[Observation, ...]

    chronology_unavailable_reason: str | None

    @classmethod
    def from_file(cls, path: str | Path):
        return cls.from_inventory(
            inspect_file(path)
        )

    @classmethod
    def from_midi(cls, mid: mido.MidiFile):
        return cls.from_inventory(
            inspect_midi(mid)
        )

    @classmethod
    def from_inventory(
        cls,
        inventory: MidiInventory,
    ):

        routes = {
            Route(event.midi_port, event.channel)
            for event in iter_events(inventory)
            if event.channel is not None
        }

        ordered_routes = tuple(
            sorted(
                routes,
                key=lambda route: (
                    -1 if route.port is None
                    else route.port,
                    route.channel,
                ),
            )
        )

        reason = None

        if inventory.midi_format not in (0, 1):
            reason = (
                "Independent or unsupported MIDI "
                "track timelines"
            )

        elif inventory.timing_division <= 0:
            reason = (
                "Shared musical positioning "
                "requires positive PPQN timing"
            )

        if reason is not None:

            return cls(
                inventory=inventory,
                chronology=None,
                instrumentation=None,
                controllers=None,
                performance=None,
                known_routes=ordered_routes,
                warnings=(),
                chronology_unavailable_reason=reason,
            )

        chronology = build_chronology(inventory)

        instrumentation = build_instrumentation(
            chronology
        )

        controllers = build_controllers(
            chronology
        )

        performance = build_performance_state(
            chronology, controllers
        )

        warnings = []

        for item in chronology.conflicts:

            warnings.append(
                Observation(
                    category="timing_conflict",
                    tick=item.tick,
                    route=None,
                    identities=item.identities,
                    description=(
                        f"Potential ordering ambiguity: "
                        f"{item.message_type}"
                    ),
                )
            )

        for item in instrumentation.ambiguities:

            warnings.append(
                Observation(
                    category="instrumentation_conflict",
                    tick=item.tick,
                    route=item.route,
                    identities=item.identities,
                    description=item.reason,
                )
            )

        for item in controllers.ambiguities:

            warnings.append(
                Observation(
                    category="controller_conflict",
                    tick=item.tick,
                    route=item.key.route,
                    identities=item.identities,
                    description=(
                        f"Cross-track controller "
                        f"{item.key.controller} ambiguity"
                    ),
                )
            )

        for item in performance.ambiguities:

            warnings.append(
                Observation(
                    category="performance_conflict",
                    tick=item.tick,
                    route=item.key.route,
                    identities=item.identities,
                    description=(
                        f"Cross-track {item.key.kind} "
                        f"ambiguity"
                    ),
                )
            )

        # Reset and SysEx boundaries may affect state
        # even when their meaning cannot be resolved.

        for route, history in performance.resets.items():

            for event in history.events:

                warnings.append(
                    Observation(
                        category="controller_reset",
                        tick=event.absolute_tick,
                        route=route,
                        identities=(event.identity,),
                        description=(
                            "Controller reset instruction"
                        ),
                    )
                )

        for port, history in performance.sysex.items():

            for event in history.events:

                warnings.append(
                    Observation(
                        category="uninterpreted_sysex",
                        tick=event.absolute_tick,
                        route=None,
                        identities=(event.identity,),
                        description=(
                            "Uninterpreted System Exclusive "
                            f"instruction; port={port}"
                        ),
                    )
                )

        return cls(
            inventory=inventory,
            chronology=chronology,
            instrumentation=instrumentation,
            controllers=controllers,
            performance=performance,
            known_routes=ordered_routes,
            warnings=tuple(
                sorted(
                    warnings,
                    key=lambda item: (
                        item.tick,
                        item.category,
                        item.identities,
                    ),
                )
            ),
            chronology_unavailable_reason=None,
        )

    def _require_chronology(self) -> MidiChronology:

        if self.chronology is None:
            raise ValueError(
                self.chronology_unavailable_reason
                or "Chronology unavailable"
            )

        return self.chronology

    def summary(self) -> FileSummary:

        counts = message_counts(self.inventory)

        notes = sum(
            counts[name] for name in NOTE_TYPES
        )

        chronology = self.chronology

        return FileSummary(
            midi_format=self.inventory.midi_format,
            timing_division=self.inventory.timing_division,
            timing_mode=self.inventory.timing_mode,
            track_count=self.inventory.track_count,
            event_count=self.inventory.event_count,
            note_message_count=notes,
            non_note_message_count=(
                self.inventory.event_count - notes
            ),
            message_counts=tuple(
                sorted(counts.items())
            ),
            controller_counts=tuple(
                sorted(
                    controller_counts(
                        self.inventory
                    ).items()
                )
            ),
            route_count=len(self.known_routes),
            measures=(
                chronology.measure_map.bar_count
                if chronology is not None
                else None
            ),
            duration_seconds=(
                chronology.position_at(
                    chronology.end_tick
                ).elapsed_seconds
                if chronology is not None
                else None
            ),
            chronology_available=(
                chronology is not None
            ),
            chronology_unavailable_reason=(
                self.chronology_unavailable_reason
            ),
        )

    def routes(self) -> tuple[Route, ...]:
        return self.known_routes

    def observations(
        self,
        route: Route | None = None,
        through_tick: int | None = None,
    ) -> tuple[Observation, ...]:

        return tuple(
            item for item in self.warnings
            if (
                route is None
                or item.route is None
                or item.route == route
            )
            and (
                through_tick is None
                or item.tick <= through_tick
            )
        )

    def tick_at_measure(
        self,
        measure: int,
        beat: int = 1,
        beat_fraction: Fraction = Fraction(0),
    ) -> int:

        chronology = self._require_chronology()

        measures = chronology.measure_map.measures

        if not 1 <= measure <= len(measures):
            raise ValueError("Measure outside file")

        record = measures[measure - 1]

        if not 1 <= beat <= record.numerator:
            raise ValueError("Invalid beat")

        fraction = Fraction(beat_fraction)

        if not 0 <= fraction < 1:
            raise ValueError("Invalid beat fraction")

        beat_length = Fraction(
            chronology.ticks_per_quarter * 4,
            record.denominator,
        )

        tick = (
            record.start_tick
            + (
                Fraction(beat - 1)
                + fraction
            ) * beat_length
        )

        if tick.denominator != 1:
            raise ValueError(
                "Position does not resolve to a MIDI tick"
            )

        result = int(tick)

        if result > chronology.end_tick:
            raise ValueError("Position outside file")

        if result >= record.end_tick:

            empty_measure = (
                record.start_tick == record.end_tick
                and result == record.start_tick
            )

            if not empty_measure:
                raise ValueError(
                    "Position outside occupied measure"
                )

        return result

    def state_at(
        self,
        route: Route,
        tick: int,
    ) -> RouteState:

        chronology = self._require_chronology()

        if route not in self.known_routes:
            raise ValueError("Unknown MIDI route")

        assert self.instrumentation is not None
        assert self.controllers is not None
        assert self.performance is not None

        position = chronology.position_at(tick)

        state = self.instrumentation.state_at(
            route, tick
        )

        numbers = set(COMMON_CONTROLLERS)

        numbers.update(
            key.controller
            for key in self.controllers.route_keys.get(
                route, ()
            )
            if not key.is_channel_mode
        )

        values = tuple(
            (
                number,
                self.performance.controller_at(
                    ControllerKey(route, number),
                    tick,
                ),
            )
            for number in sorted(numbers)
        )

        pressure_keys = sorted(
            (
                key
                for key in self.performance.histories
                if key.route == route
                and key.kind == "polytouch"
            ),
            key=lambda key: key.note,
        )

        pressure = tuple(
            (
                key.note,
                self.performance.performance_at(
                    key, tick
                ),
            )
            for key in pressure_keys
        )

        return RouteState(
            route=route,
            position=position,
            instrumentation=state,
            controllers=values,
            pitchwheel=(
                self.performance.performance_at(
                    PerformanceKey(
                        route, "pitchwheel"
                    ),
                    tick,
                )
            ),
            aftertouch=(
                self.performance.performance_at(
                    PerformanceKey(
                        route, "aftertouch"
                    ),
                    tick,
                )
            ),
            polyphonic_pressure=pressure,
            observations=self.observations(
                route, through_tick=tick
            ),
        )

    def state_at_measure(
        self,
        route: Route,
        measure: int,
        beat: int = 1,
        beat_fraction: Fraction = Fraction(0),
    ) -> RouteState:

        return self.state_at(
            route,
            self.tick_at_measure(
                measure, beat, beat_fraction
            ),
        )

    def events(
        self,
        *,
        start_tick: int = 0,
        end_tick: int | None = None,
        route: Route | None = None,
        track_index: int | None = None,
        message_types: tuple[str, ...] | None = None,
        controller: int | None = None,
        include_notes: bool = False,
        offset: int = 0,
        limit: int = DEFAULT_EVENT_LIMIT,
    ) -> EventPage:

        chronology = self._require_chronology()

        if end_tick is None:
            end_tick = chronology.end_tick

        if offset < 0:
            raise ValueError("Invalid offset")

        if not 1 <= limit <= MAX_EVENT_LIMIT:
            raise ValueError("Invalid event limit")

        if controller is not None:
            if not 0 <= controller <= 127:
                raise ValueError("Invalid controller")

        selected = []

        total_matches = 0

        for event in chronology.events_between(
            start_tick, end_tick
        ):

            if (
                not include_notes
                and event.message_type in NOTE_TYPES
            ):
                continue

            if (
                track_index is not None
                and event.track_index != track_index
            ):
                continue

            if (
                route is not None
                and (
                    event.channel != route.channel
                    or event.midi_port != route.port
                )
            ):
                continue

            if (
                message_types is not None
                and event.message_type
                not in message_types
            ):
                continue

            if controller is not None:

                if (
                    event.message_type != "control_change"
                    or event.value("control")
                    != controller
                ):
                    continue

            if (
                offset <= total_matches
                < offset + limit
            ):
                selected.append(
                    PositionedEvent(
                        event=event,
                        position=(
                            chronology.position_at(
                                event.absolute_tick
                            )
                        ),
                    )
                )

            total_matches += 1

        return EventPage(
            events=tuple(selected),
            total_matches=total_matches,
            offset=offset,
            limit=limit,
        )

    def controller_history(
        self,
        route: Route,
        controller: int,
        *,
        start_tick: int = 0,
        end_tick: int | None = None,
    ) -> tuple[ControllerInstruction, ...]:

        chronology = self._require_chronology()

        assert self.controllers is not None

        if end_tick is None:
            end_tick = chronology.end_tick

        return self.controllers.instructions_between(
            ControllerKey(route, controller),
            start_tick,
            end_tick,
        )
