"""Read-only graphical projection of MIDI inspection evidence.

No Qt dependency. Aggregation affects presentation only.
Original MIDI instructions remain individually retrievable.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
from typing import Mapping

from .models import MidiEvent
from .instrumentation import Route
from .chronology import MusicalPosition
from .session import MidiInspection, Observation


EventIdentity = tuple[int, int]


GLOBAL_FAMILIES = {
    "set_tempo": "tempo",
    "time_signature": "meter",
    "key_signature": "key_signature",
    "marker": "marker",
    "cue_marker": "marker",
    "sysex": "sysex",
}


CHANNEL_FAMILIES = {
    "program_change": "program",
    "pitchwheel": "pitch_bend",
    "aftertouch": "channel_pressure",
    "polytouch": "key_pressure",
}


CONTROLLER_FAMILIES = {
    0: "bank",
    32: "bank",

    1: "modulation",

    7: "volume",
    39: "volume",

    10: "pan",
    42: "pan",

    11: "expression",
    43: "expression",

    64: "sustain",
    65: "portamento",
    66: "sostenuto",
    67: "soft_pedal",

    91: "reverb",
    93: "chorus",

    120: "channel_mode",
    121: "reset",
    122: "channel_mode",
    123: "channel_mode",
    124: "channel_mode",
    125: "channel_mode",
    126: "channel_mode",
    127: "channel_mode",
}


@dataclass(frozen=True, slots=True)
class MapLane:

    kind: str
    route: Route | None = None

    @property
    def label(self) -> str:

        if self.route is not None:

            channel = self.route.channel + 1

            port = (
                "unspecified"
                if self.route.port is None
                else str(self.route.port)
            )

            return f"Channel {channel} · Port {port}"

        return {
            "tempo": "Tempo",
            "meter": "Meter",
            "structure": "Structure",
            "observations": "Observations",
        }.get(self.kind, self.kind)


@dataclass(frozen=True, slots=True)
class MapEvent:

    lane: MapLane
    family: str
    event: MidiEvent

    @property
    def tick(self) -> int:
        return self.event.absolute_tick

    @property
    def identity(self) -> EventIdentity:
        return self.event.identity


@dataclass(frozen=True, slots=True)
class MapTempoSegment:

    start_tick: int
    end_tick: int

    tempo_us: int
    identity: EventIdentity | None

    @property
    def bpm(self) -> float:
        return 60_000_000 / self.tempo_us

    @property
    def implicit(self) -> bool:
        return self.identity is None


@dataclass(frozen=True, slots=True)
class MapMeasure:

    number: int

    start_tick: Fraction
    end_tick: Fraction

    numerator: int
    denominator: int


@dataclass(frozen=True, slots=True)
class MapCell:

    lane: MapLane
    family: str
    column: int

    events: tuple[MapEvent, ...]

    @property
    def count(self) -> int:
        return len(self.events)

    @property
    def first_tick(self) -> int:
        return self.events[0].tick

    @property
    def last_tick(self) -> int:
        return self.events[-1].tick

    @property
    def aggregated(self) -> bool:
        return self.count > 1


@dataclass(frozen=True, slots=True)
class EventMap:

    inspection: MidiInspection

    end_tick: int

    lanes: tuple[MapLane, ...]

    measures: tuple[MapMeasure, ...]

    tempos: tuple[MapTempoSegment, ...]

    events: tuple[MapEvent, ...]
    ticks: tuple[int, ...]

    by_identity: Mapping[
        EventIdentity, MapEvent
    ]

    observations: tuple[Observation, ...]

    def position_at(
        self,
        tick: int,
    ) -> MusicalPosition:

        chronology = self.inspection.chronology

        assert chronology is not None

        return chronology.position_at(tick)

    def event(
        self,
        identity: EventIdentity,
    ) -> MapEvent:

        return self.by_identity[identity]

    def events_between(
        self,
        start_tick: int,
        end_tick: int,
        *,
        lanes: tuple[MapLane, ...] | None = None,
        families: tuple[str, ...] | None = None,
    ) -> tuple[MapEvent, ...]:

        if not 0 <= start_tick <= end_tick <= self.end_tick:

            raise ValueError(
                "Invalid Event Map interval"
            )

        first = bisect_left(
            self.ticks, start_tick
        )

        last = bisect_right(
            self.ticks, end_tick
        )

        lane_filter = (
            None if lanes is None
            else frozenset(lanes)
        )

        family_filter = (
            None if families is None
            else frozenset(families)
        )

        return tuple(
            item for item in self.events[first:last]

            if (
                lane_filter is None
                or item.lane in lane_filter
            )

            and (
                family_filter is None
                or item.family in family_filter
            )
        )

    def cells(
        self,
        start_tick: int,
        end_tick: int,
        columns: int,
        *,
        lanes: tuple[MapLane, ...] | None = None,
        families: tuple[str, ...] | None = None,
    ) -> tuple[MapCell, ...]:
        """Group overlapping graphical markers.

        Each event belongs to exactly one cell.
        Events are never removed from the projection.
        """

        if (
            not isinstance(columns, int)
            or columns < 1
        ):
            raise ValueError(
                "Invalid graphical resolution"
            )

        selected = self.events_between(
            start_tick,
            end_tick,
            lanes=lanes,
            families=families,
        )

        span = end_tick - start_tick

        groups = defaultdict(list)

        for item in selected:

            if span == 0:
                column = 0

            else:

                column = min(
                    columns - 1,
                    (
                        (item.tick - start_tick)
                        * columns
                    ) // span,
                )

            groups[
                (item.lane, item.family, column)
            ].append(item)

        lane_order = {
            lane: index
            for index, lane in enumerate(self.lanes)
        }

        ordered = sorted(
            groups,
            key=lambda key: (
                lane_order[key[0]],
                key[2],
                key[1],
            ),
        )

        return tuple(
            MapCell(
                lane=lane,
                family=family,
                column=column,
                events=tuple(
                    groups[(lane, family, column)]
                ),
            )
            for lane, family, column in ordered
        )

    def observations_between(
        self,
        start_tick: int,
        end_tick: int,
    ) -> tuple[Observation, ...]:

        if not 0 <= start_tick <= end_tick <= self.end_tick:

            raise ValueError(
                "Invalid observation interval"
            )

        return tuple(
            item for item in self.observations

            if start_tick <= item.tick <= end_tick
        )


def classify_event(
    event: MidiEvent,
) -> str | None:

    family = GLOBAL_FAMILIES.get(
        event.message_type
    )

    if family is not None:
        return family

    family = CHANNEL_FAMILIES.get(
        event.message_type
    )

    if family is not None:
        return family

    if event.message_type == "control_change":

        return CONTROLLER_FAMILIES.get(
            event.value("control"),
            "other_controller",
        )

    return None


def build_event_map(
    inspection: MidiInspection,
) -> EventMap:

    chronology = inspection.chronology

    if chronology is None:

        raise ValueError(
            inspection.chronology_unavailable_reason
            or "Event Map chronology unavailable"
        )

    tempo_lane = MapLane("tempo")
    meter_lane = MapLane("meter")
    structure_lane = MapLane("structure")
    observation_lane = MapLane("observations")

    route_lanes = {
        route: MapLane("channel", route)
        for route in inspection.routes()
    }

    lanes = (
        tempo_lane,
        meter_lane,
        structure_lane,
        *route_lanes.values(),
        observation_lane,
    )

    events = []

    for event in chronology.events:

        family = classify_event(event)

        if family is None:
            continue

        if family == "tempo":
            lane = tempo_lane

        elif family == "meter":
            lane = meter_lane

        elif family in (
            "key_signature",
            "marker",
            "sysex",
        ):
            lane = structure_lane

        elif event.channel is not None:

            route = Route(
                event.midi_port,
                event.channel,
            )

            lane = route_lanes[route]

        else:
            continue

        events.append(
            MapEvent(
                lane=lane,
                family=family,
                event=event,
            )
        )

    tempos = []

    for i, segment in enumerate(
        chronology.tempo_segments
    ):

        next_tick = (
            chronology.tempo_segments[i + 1].tick

            if i + 1 < len(
                chronology.tempo_segments
            )

            else chronology.end_tick
        )

        tempos.append(
            MapTempoSegment(
                start_tick=segment.tick,
                end_tick=next_tick,
                tempo_us=segment.tempo_us,
                identity=segment.identity,
            )
        )

    measures = tuple(
        MapMeasure(
            number=index + 1,
            start_tick=Fraction(
                measure.start_tick
            ),
            end_tick=Fraction(
                measure.end_tick
            ),
            numerator=measure.numerator,
            denominator=measure.denominator,
        )
        for index, measure in enumerate(
            chronology.measure_map.measures
        )
    )

    return EventMap(
        inspection=inspection,
        end_tick=chronology.end_tick,
        lanes=lanes,
        measures=measures,
        tempos=tuple(tempos),
        events=tuple(events),
        ticks=tuple(
            item.tick for item in events
        ),
        by_identity=MappingProxyType({
            item.identity: item
            for item in events
        }),
        observations=inspection.observations(),
    )
