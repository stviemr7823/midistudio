"""Deterministic reconstruction of encoded MIDI instrumentation.

This module describes MIDI instructions, not actual synthesizer
or SoundFont state. Unspecified values remain unspecified.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Mapping

from .models import MidiEvent
from .chronology import MidiChronology


EventIdentity = tuple[int, int]
EventKey = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Route:
    port: int | None
    channel: int


@dataclass(frozen=True, slots=True)
class EncodedValue:
    value: int
    identity: EventIdentity
    tick: int


@dataclass(frozen=True, slots=True)
class InstrumentState:
    route: Route
    program: EncodedValue | None = None

    pending_msb: EncodedValue | None = None
    pending_lsb: EncodedValue | None = None

    active_msb: EncodedValue | None = None
    active_lsb: EncodedValue | None = None

    @property
    def pending_bank(self) -> int | None:
        if self.pending_msb is None:
            return None

        if self.pending_lsb is None:
            return None

        return (
            self.pending_msb.value * 128
            + self.pending_lsb.value
        )

    @property
    def active_bank(self) -> int | None:
        if self.active_msb is None:
            return None

        if self.active_lsb is None:
            return None

        return (
            self.active_msb.value * 128
            + self.active_lsb.value
        )


@dataclass(frozen=True, slots=True)
class InstrumentTransition:
    event: MidiEvent
    before: InstrumentState
    after: InstrumentState

    @property
    def key(self) -> EventKey:
        return event_key(self.event)


@dataclass(frozen=True, slots=True)
class InstrumentAmbiguity:
    route: Route
    tick: int
    identities: tuple[EventIdentity, ...]
    reason: str


@dataclass(frozen=True, slots=True)
class InstrumentHistory:
    route: Route
    transitions: tuple[InstrumentTransition, ...]
    keys: tuple[EventKey, ...]
    ticks: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class InstrumentationIndex:
    end_tick: int
    histories: Mapping[Route, InstrumentHistory]

    event_locations: Mapping[
        EventIdentity, EventKey
    ]

    ambiguities: tuple[InstrumentAmbiguity, ...]

    def _validate_tick(self, tick: int):
        if not isinstance(tick, int):
            raise TypeError("Tick must be an integer")

        if not 0 <= tick <= self.end_tick:
            raise ValueError("Tick outside chronology")

    def state_at(
        self,
        route: Route,
        tick: int,
    ) -> InstrumentState:
        """State after all instructions at the given tick."""

        self._validate_tick(tick)

        history = self.histories.get(route)

        if history is None:
            return InstrumentState(route)

        index = bisect_right(
            history.ticks, tick
        ) - 1

        if index < 0:
            return InstrumentState(route)

        return history.transitions[index].after

    def state_at_event(
        self,
        route: Route,
        identity: EventIdentity,
        *,
        inclusive: bool = False,
    ) -> InstrumentState:
        """State before or after a particular parsed event.

        Simultaneous cross-track events follow the
        deterministic chronology ordering.
        """

        key = self.event_locations[identity]

        history = self.histories.get(route)

        if history is None:
            return InstrumentState(route)

        search = (
            bisect_right if inclusive
            else bisect_left
        )

        index = search(history.keys, key) - 1

        if index < 0:
            return InstrumentState(route)

        return history.transitions[index].after

    def history(
        self,
        route: Route,
    ) -> tuple[InstrumentTransition, ...]:

        history = self.histories.get(route)

        if history is None:
            return ()

        return history.transitions

    def ambiguity_history(
        self,
        route: Route,
        tick: int,
    ) -> tuple[InstrumentAmbiguity, ...]:
        """Earlier ordering warnings, not a certainty model."""

        self._validate_tick(tick)

        return tuple(
            item for item in self.ambiguities
            if item.route == route
            and item.tick <= tick
        )


def event_key(event: MidiEvent) -> EventKey:
    return (
        event.absolute_tick,
        event.track_index,
        event.event_index,
    )


def instruction_kind(event: MidiEvent) -> str | None:

    if event.message_type == "program_change":
        return "program"

    if event.message_type == "control_change":
        control = event.value("control")

        if control == 0:
            return "bank_msb"

        if control == 32:
            return "bank_lsb"

    return None


def apply_instruction(
    state: InstrumentState,
    event: MidiEvent,
    kind: str,
) -> InstrumentState:

    field = (
        "program" if kind == "program"
        else "value"
    )

    value = event.value(field)

    if (
        not isinstance(value, int)
        or not 0 <= value <= 127
    ):
        raise ValueError(
            f"Invalid instrumentation value: "
            f"{event.identity}"
        )

    encoded = EncodedValue(
        value=value,
        identity=event.identity,
        tick=event.absolute_tick,
    )

    if kind == "bank_msb":
        return replace(
            state, pending_msb=encoded
        )

    if kind == "bank_lsb":
        return replace(
            state, pending_lsb=encoded
        )

    if kind == "program":
        return replace(
            state,
            program=encoded,
            active_msb=state.pending_msb,
            active_lsb=state.pending_lsb,
        )

    raise ValueError(f"Unknown instruction: {kind}")


def build_instrumentation(
    chronology: MidiChronology,
) -> InstrumentationIndex:

    states = {}
    transitions = defaultdict(list)
    locations = {}

    groups = defaultdict(list)

    for event in chronology.events:
        locations[event.identity] = event_key(event)

        if event.channel is None:
            continue

        route = Route(
            port=event.midi_port,
            channel=event.channel,
        )

        before = states.setdefault(
            route, InstrumentState(route)
        )

        kind = instruction_kind(event)

        if kind is None:
            continue

        after = apply_instruction(
            before, event, kind
        )

        transitions[route].append(
            InstrumentTransition(
                event=event,
                before=before,
                after=after,
            )
        )

        states[route] = after

        groups[
            (route, event.absolute_tick)
        ].append((event, kind))

    ambiguities = []

    for (route, tick), group in groups.items():

        tracks = {
            event.track_index
            for event, _ in group
        }

        if len(tracks) < 2:
            continue

        # Conservative warnings for cross-track ordering.
        # These identify potential dependencies, rather
        # than enumerating every possible interleaving.

        reasons = set()

        for i, (first, first_kind) in enumerate(group):
            for second, second_kind in group[i + 1:]:

                if first.track_index == second.track_index:
                    continue

                if first_kind == second_kind:

                    field = (
                        "program"
                        if first_kind == "program"
                        else "value"
                    )

                    if first.value(field) != second.value(field):
                        reasons.add(
                            f"cross_track_{first_kind}"
                        )

                elif "program" in (
                    first_kind, second_kind
                ):
                    reasons.add(
                        "cross_track_bank_program_order"
                    )

        for reason in sorted(reasons):
            ambiguities.append(
                InstrumentAmbiguity(
                    route=route,
                    tick=tick,
                    identities=tuple(
                        event.identity
                        for event, _ in group
                    ),
                    reason=reason,
                )
            )

    histories = {}

    for route in states:
        changes = tuple(transitions[route])

        histories[route] = InstrumentHistory(
            route=route,
            transitions=changes,
            keys=tuple(
                change.key for change in changes
            ),
            ticks=tuple(
                change.event.absolute_tick
                for change in changes
            ),
        )

    return InstrumentationIndex(
        end_tick=chronology.end_tick,
        histories=MappingProxyType(histories),
        event_locations=MappingProxyType(locations),
        ambiguities=tuple(ambiguities),
    )
