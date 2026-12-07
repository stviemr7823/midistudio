"""Conservative interpretation of MIDI performance state.

Retains explicit declarations and identifies intervening
reset or uninterpreted SysEx instructions.

This is not a synthesizer emulation.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .models import MidiEvent
from .chronology import MidiChronology

from .instrumentation import (
    Route,
    EncodedValue,
    EventKey,
    EventIdentity,
    event_key,
)

from .controllers import (
    ControllerIndex,
    ControllerKey,
    build_controllers,
)


# Conservative inspection policy:
# These controllers are not invalidated by CC121 under
# the ordinary reset interpretation used here.
#
# This does not guarantee device-specific behavior.
RESET_PRESERVED_CONTROLLERS = frozenset({
    0, 32,       # Bank selection
    7, 39,       # Channel volume
    10, 42,      # Pan
    91, 93,      # Reverb and chorus sends
})


@dataclass(frozen=True, slots=True)
class InterpretedValue:
    status: str
    declared: EncodedValue | None
    boundary: MidiEvent | None = None

    @property
    def value(self) -> int | None:
        if (
            self.status == "encoded"
            and self.declared is not None
        ):
            return self.declared.value

        return None


@dataclass(frozen=True, slots=True)
class EventHistory:
    events: tuple[MidiEvent, ...]
    keys: tuple[EventKey, ...]

    def through(
        self,
        key: EventKey,
    ) -> MidiEvent | None:

        index = bisect_right(
            self.keys, key
        ) - 1

        if index < 0:
            return None

        return self.events[index]


@dataclass(frozen=True, slots=True)
class PerformanceKey:
    route: Route
    kind: str
    note: int | None = None

    def __post_init__(self):

        if self.kind not in (
            "pitchwheel",
            "aftertouch",
            "polytouch",
        ):
            raise ValueError(
                "Unknown performance instruction"
            )

        if self.kind == "polytouch":

            if (
                not isinstance(self.note, int)
                or not 0 <= self.note <= 127
            ):
                raise ValueError(
                    "Polyphonic pressure requires a note"
                )

        elif self.note is not None:
            raise ValueError(
                "Note only applies to polyphonic pressure"
            )


@dataclass(frozen=True, slots=True)
class PerformanceAmbiguity:
    key: PerformanceKey
    tick: int
    identities: tuple[EventIdentity, ...]
    values: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class PerformanceIndex:
    end_tick: int

    controllers: ControllerIndex

    histories: Mapping[
        PerformanceKey, EventHistory
    ]

    resets: Mapping[
        Route, EventHistory
    ]

    sysex: Mapping[
        int | None, EventHistory
    ]

    event_locations: Mapping[
        EventIdentity, EventKey
    ]

    ambiguities: tuple[PerformanceAmbiguity, ...]

    def _tick_key(self, tick: int) -> EventKey:

        if not isinstance(tick, int):
            raise TypeError("Tick must be an integer")

        if not 0 <= tick <= self.end_tick:
            raise ValueError("Tick outside chronology")

        return tick, float("inf"), float("inf")

    def _boundary(
        self,
        route: Route,
        key: EventKey,
        *,
        reset_sensitive: bool,
    ) -> tuple[str, MidiEvent] | None:

        candidates = []

        if reset_sensitive:
            history = self.resets.get(route)

            if history is not None:
                reset = history.through(key)

                if reset is not None:
                    candidates.append(
                        ("reset_uncertain", reset)
                    )

        # An unspecified SysEx port may refer to a
        # default or otherwise unresolved destination.
        # Treat it conservatively as a possible boundary.
        ports = {route.port, None}

        for port in ports:
            history = self.sysex.get(port)

            if history is None:
                continue

            event = history.through(key)

            if event is not None:
                candidates.append(
                    ("sysex_uncertain", event)
                )

        if not candidates:
            return None

        return max(
            candidates,
            key=lambda item: event_key(item[1]),
        )

    def _interpret(
        self,
        route: Route,
        declared: EncodedValue | None,
        key: EventKey,
        *,
        reset_sensitive: bool,
    ) -> InterpretedValue:

        boundary = self._boundary(
            route,
            key,
            reset_sensitive=reset_sensitive,
        )

        if boundary is not None:

            status, event = boundary

            if (
                declared is None
                or event_key(event)
                > self.event_locations[declared.identity]
            ):
                return InterpretedValue(
                    status=status,
                    declared=declared,
                    boundary=event,
                )

        if declared is None:
            return InterpretedValue(
                status="unspecified",
                declared=None,
            )

        return InterpretedValue(
            status="encoded",
            declared=declared,
        )

    def controller_at(
        self,
        key: ControllerKey,
        tick: int,
    ) -> InterpretedValue:

        position = self._tick_key(tick)

        if key.is_channel_mode:
            raise ValueError(
                "Channel-mode commands are not settings"
            )

        declared = self.controllers.last_declared_at(
            key, tick
        )

        return self._interpret(
            key.route,
            declared,
            position,
            reset_sensitive=(
                key.controller
                not in RESET_PRESERVED_CONTROLLERS
            ),
        )

    def last_performance_at(
        self,
        key: PerformanceKey,
        tick: int,
    ) -> EncodedValue | None:

        position = self._tick_key(tick)

        history = self.histories.get(key)

        if history is None:
            return None

        event = history.through(position)

        if event is None:
            return None

        field = (
            "pitch"
            if key.kind == "pitchwheel"
            else "value"
        )

        return EncodedValue(
            value=event.value(field),
            identity=event.identity,
            tick=event.absolute_tick,
        )

    def performance_at(
        self,
        key: PerformanceKey,
        tick: int,
    ) -> InterpretedValue:

        position = self._tick_key(tick)

        declared = self.last_performance_at(
            key, tick
        )

        return self._interpret(
            key.route,
            declared,
            position,
            reset_sensitive=True,
        )

    def history(
        self,
        key: PerformanceKey,
    ) -> tuple[MidiEvent, ...]:

        history = self.histories.get(key)

        if history is None:
            return ()

        return history.events


def make_history(events) -> EventHistory:

    events = tuple(events)

    return EventHistory(
        events=events,
        keys=tuple(
            event_key(event)
            for event in events
        ),
    )


def build_performance_state(
    chronology: MidiChronology,
    controllers: ControllerIndex | None = None,
) -> PerformanceIndex:

    if controllers is None:
        controllers = build_controllers(chronology)

    locations = {}
    histories = defaultdict(list)
    resets = defaultdict(list)
    sysex = defaultdict(list)
    groups = defaultdict(list)

    for event in chronology.events:

        locations[event.identity] = event_key(event)

        if event.message_type == "sysex":
            sysex[event.midi_port].append(event)
            continue

        if event.channel is None:
            continue

        route = Route(
            event.midi_port,
            event.channel,
        )

        if (
            event.message_type == "control_change"
            and event.value("control") == 121
        ):
            resets[route].append(event)
            continue

        if event.message_type not in (
            "pitchwheel",
            "aftertouch",
            "polytouch",
        ):
            continue

        note = (
            event.value("note")
            if event.message_type == "polytouch"
            else None
        )

        key = PerformanceKey(
            route,
            event.message_type,
            note,
        )

        field = (
            "pitch"
            if event.message_type == "pitchwheel"
            else "value"
        )

        value = event.value(field)

        low, high = (
            (-8192, 8191)
            if field == "pitch"
            else (0, 127)
        )

        if (
            not isinstance(value, int)
            or not low <= value <= high
        ):
            raise ValueError(
                f"Invalid performance value: "
                f"{event.identity}"
            )

        histories[key].append(event)

        groups[
            (key, event.absolute_tick)
        ].append((event, value))

    ambiguities = []

    for (key, tick), group in groups.items():

        final_by_track = {
            event.track_index: value
            for event, value in group
        }

        if len(set(final_by_track.values())) > 1:

            ambiguities.append(
                PerformanceAmbiguity(
                    key=key,
                    tick=tick,
                    identities=tuple(
                        event.identity
                        for event, _ in group
                    ),
                    values=tuple(
                        value for _, value in group
                    ),
                )
            )

    return PerformanceIndex(
        end_tick=chronology.end_tick,
        controllers=controllers,
        histories=MappingProxyType({
            key: make_history(events)
            for key, events in histories.items()
        }),
        resets=MappingProxyType({
            route: make_history(events)
            for route, events in resets.items()
        }),
        sysex=MappingProxyType({
            port: make_history(events)
            for port, events in sysex.items()
        }),
        event_locations=MappingProxyType(locations),
        ambiguities=tuple(ambiguities),
    )
