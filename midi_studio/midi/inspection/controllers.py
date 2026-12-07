"""Indexed histories of explicitly encoded MIDI controllers.

This module records controller declarations. It does not
emulate synthesizer behavior or interpret controller resets.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .models import MidiEvent
from .chronology import MidiChronology

from .instrumentation import (
    Route,
    EncodedValue,
    EventIdentity,
    EventKey,
    event_key,
)


@dataclass(frozen=True, slots=True)
class ControllerKey:
    route: Route
    controller: int

    def __post_init__(self):
        if not 0 <= self.controller <= 127:
            raise ValueError("Invalid controller number")

    @property
    def is_channel_mode(self) -> bool:
        return self.controller >= 120


@dataclass(frozen=True, slots=True)
class ControllerInstruction:
    event: MidiEvent
    key: ControllerKey
    previous: EncodedValue | None
    declared: EncodedValue

    @property
    def repeats_value(self) -> bool:
        return (
            self.previous is not None
            and self.previous.value == self.declared.value
        )

    @property
    def value_changed(self) -> bool:
        return not self.repeats_value


@dataclass(frozen=True, slots=True)
class ControllerHistory:
    key: ControllerKey
    instructions: tuple[ControllerInstruction, ...]
    ticks: tuple[int, ...]
    keys: tuple[EventKey, ...]

    @property
    def count(self) -> int:
        return len(self.instructions)

    @property
    def value_range(self) -> tuple[int, int] | None:
        if not self.instructions:
            return None

        values = [
            item.declared.value
            for item in self.instructions
        ]

        return min(values), max(values)

    @property
    def repeated_count(self) -> int:
        return sum(
            item.repeats_value
            for item in self.instructions
        )


@dataclass(frozen=True, slots=True)
class ControllerAmbiguity:
    key: ControllerKey
    tick: int
    identities: tuple[EventIdentity, ...]
    values: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class ControllerIndex:
    end_tick: int
    histories: Mapping[ControllerKey, ControllerHistory]

    route_keys: Mapping[
        Route, tuple[ControllerKey, ...]
    ]

    event_locations: Mapping[
        EventIdentity, EventKey
    ]

    ambiguities: tuple[ControllerAmbiguity, ...]

    def _validate_tick(self, tick: int):
        if not isinstance(tick, int):
            raise TypeError("Tick must be an integer")

        if not 0 <= tick <= self.end_tick:
            raise ValueError("Tick outside chronology")

    def history(
        self,
        key: ControllerKey,
    ) -> tuple[ControllerInstruction, ...]:

        history = self.histories.get(key)

        if history is None:
            return ()

        return history.instructions

    def last_declared_at(
        self,
        key: ControllerKey,
        tick: int,
    ) -> EncodedValue | None:
        """Last explicit declaration through this tick.

        This is not a reset-aware effective value.
        Channel-mode messages may also be queried as
        historical declarations, not persistent settings.
        """

        self._validate_tick(tick)

        history = self.histories.get(key)

        if history is None:
            return None

        index = bisect_right(
            history.ticks, tick
        ) - 1

        if index < 0:
            return None

        return history.instructions[index].declared

    def last_declared_at_event(
        self,
        key: ControllerKey,
        identity: EventIdentity,
        *,
        inclusive: bool = False,
    ) -> EncodedValue | None:

        location = self.event_locations[identity]

        history = self.histories.get(key)

        if history is None:
            return None

        search = (
            bisect_right if inclusive
            else bisect_left
        )

        index = search(
            history.keys, location
        ) - 1

        if index < 0:
            return None

        return history.instructions[index].declared

    def instructions_between(
        self,
        key: ControllerKey,
        start_tick: int,
        end_tick: int,
    ) -> tuple[ControllerInstruction, ...]:

        self._validate_tick(start_tick)
        self._validate_tick(end_tick)

        if end_tick < start_tick:
            raise ValueError("Invalid tick interval")

        history = self.histories.get(key)

        if history is None:
            return ()

        first = bisect_left(
            history.ticks, start_tick
        )

        last = bisect_right(
            history.ticks, end_tick
        )

        return history.instructions[first:last]

    def declared_values_at(
        self,
        route: Route,
        tick: int,
    ) -> Mapping[int, EncodedValue]:
        """Latest ordinary controller declarations.

        Excludes channel-mode commands (CC120-127).
        Does not apply resets or synthesizer defaults.
        """

        self._validate_tick(tick)

        values = {}

        for key in self.route_keys.get(route, ()):
            if key.is_channel_mode:
                continue

            value = self.last_declared_at(
                key, tick
            )

            if value is not None:
                values[key.controller] = value

        return MappingProxyType(values)


def build_controllers(
    chronology: MidiChronology,
) -> ControllerIndex:

    instructions = defaultdict(list)
    groups = defaultdict(list)
    locations = {}
    previous = {}

    for event in chronology.events:

        locations[event.identity] = event_key(event)

        if event.message_type != "control_change":
            continue

        if event.channel is None:
            raise ValueError(
                f"Missing controller channel: "
                f"{event.identity}"
            )

        controller = event.value("control")
        value = event.value("value")

        if (
            not isinstance(controller, int)
            or not 0 <= controller <= 127
            or not isinstance(value, int)
            or not 0 <= value <= 127
        ):
            raise ValueError(
                f"Invalid controller instruction: "
                f"{event.identity}"
            )

        route = Route(
            event.midi_port, event.channel
        )

        key = ControllerKey(route, controller)

        declared = EncodedValue(
            value=value,
            identity=event.identity,
            tick=event.absolute_tick,
        )

        item = ControllerInstruction(
            event=event,
            key=key,
            previous=previous.get(key),
            declared=declared,
        )

        instructions[key].append(item)

        groups[
            (key, event.absolute_tick)
        ].append(item)

        previous[key] = declared

    histories = {}
    route_keys = defaultdict(list)

    for key, items in instructions.items():

        histories[key] = ControllerHistory(
            key=key,
            instructions=tuple(items),
            ticks=tuple(
                item.event.absolute_tick
                for item in items
            ),
            keys=tuple(
                event_key(item.event)
                for item in items
            ),
        )

        route_keys[key.route].append(key)

    ambiguities = []

    for (key, tick), items in groups.items():

        final_by_track = {
            item.event.track_index:
                item.declared.value
            for item in items
        }

        if len(set(final_by_track.values())) > 1:

            ambiguities.append(
                ControllerAmbiguity(
                    key=key,
                    tick=tick,
                    identities=tuple(
                        item.event.identity
                        for item in items
                    ),
                    values=tuple(
                        item.declared.value
                        for item in items
                    ),
                )
            )

    return ControllerIndex(
        end_tick=chronology.end_tick,
        histories=MappingProxyType(histories),
        route_keys=MappingProxyType({
            route: tuple(
                sorted(
                    keys,
                    key=lambda k: k.controller,
                )
            )
            for route, keys in route_keys.items()
        }),
        event_locations=MappingProxyType(locations),
        ambiguities=tuple(ambiguities),
    )
