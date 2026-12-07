"""Compact, deterministic MIDI inspection reporting.

Describes encoded MIDI evidence without judging musical
quality or assuming synthesizer behavior.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .inventory import iter_events

from .instrumentation import Route

from .chronology import MusicalPosition

from .session import (
    MidiInspection,
    FileSummary,
    Observation,
)


CONTROLLER_NAMES = {
    0: "Bank select MSB",
    1: "Modulation",
    7: "Volume",
    10: "Pan",
    11: "Expression",
    32: "Bank select LSB",
    64: "Sustain pedal",
    65: "Portamento",
    66: "Sostenuto pedal",
    67: "Soft pedal",
    91: "Reverb send",
    93: "Chorus send",
    120: "All sound off",
    121: "Reset all controllers",
    122: "Local control",
    123: "All notes off",
    124: "Omni mode off",
    125: "Omni mode on",
    126: "Mono mode on",
    127: "Poly mode on",
}


OBSERVATION_LABELS = {
    "timing_conflict": (
        "caution",
        "Potential timing ambiguity",
    ),
    "instrumentation_conflict": (
        "caution",
        "Potential instrumentation ambiguity",
    ),
    "controller_conflict": (
        "caution",
        "Potential controller ambiguity",
    ),
    "performance_conflict": (
        "caution",
        "Potential performance ambiguity",
    ),
    "controller_reset": (
        "information",
        "Controller reset",
    ),
    "uninterpreted_sysex": (
        "limitation",
        "Uninterpreted System Exclusive instruction",
    ),
}


def controller_name(number: int) -> str:

    return CONTROLLER_NAMES.get(
        number, f"Controller {number}"
    )


@dataclass(frozen=True, slots=True)
class ControllerProfile:

    number: int
    name: str

    declarations: int
    changed_values: int
    repeated_values: int

    minimum: int
    maximum: int

    first_tick: int
    last_tick: int

    channel_mode: bool

    @property
    def varying(self) -> bool:

        return (
            not self.channel_mode
            and self.changed_values > 0
        )


@dataclass(frozen=True, slots=True)
class InstrumentProfile:

    declarations: int
    program_changes: int
    bank_changes: int

    programs: tuple[int, ...]

    initial_program: int | None
    final_program: int | None

    first_tick: int | None
    last_tick: int | None


@dataclass(frozen=True, slots=True)
class RouteProfile:

    route: Route
    track_indices: tuple[int, ...]

    note_onsets: int

    instrumentation: InstrumentProfile

    controllers: tuple[ControllerProfile, ...]

    pitchwheel_count: int
    aftertouch_count: int
    polytouch_count: int

    @property
    def display_channel(self) -> int:
        return self.route.channel + 1


@dataclass(frozen=True, slots=True)
class ReportObservation:

    classification: str
    title: str

    source: Observation

    position: MusicalPosition | None


@dataclass(frozen=True, slots=True)
class InspectionReport:

    summary: FileSummary

    routes: tuple[RouteProfile, ...]

    observations: tuple[ReportObservation, ...]

    limitations: tuple[str, ...]

    controller_declarations: int
    repeated_controller_values: int

    volume_varying_routes: int
    expression_varying_routes: int


def build_report(
    inspection: MidiInspection,
) -> InspectionReport:

    summary = inspection.summary()

    if not summary.chronology_available:

        return InspectionReport(
            summary=summary,
            routes=(),
            observations=(),
            limitations=(
                inspection.chronology_unavailable_reason
                or "Chronology unavailable",
            ),
            controller_declarations=sum(
                count
                for _, count in summary.controller_counts
            ),
            repeated_controller_values=0,
            volume_varying_routes=0,
            expression_varying_routes=0,
        )

    chronology = inspection.chronology
    instruments = inspection.instrumentation
    controllers = inspection.controllers
    performance = inspection.performance

    assert chronology is not None
    assert instruments is not None
    assert controllers is not None
    assert performance is not None

    track_sets = {
        route: set()
        for route in inspection.routes()
    }

    note_onsets = Counter()

    for event in iter_events(
        inspection.inventory
    ):

        if event.channel is None:
            continue

        route = Route(
            event.midi_port,
            event.channel,
        )

        track_sets[route].add(
            event.track_index
        )

        if (
            event.message_type == "note_on"
            and event.value("velocity", 0) > 0
        ):
            note_onsets[route] += 1

    route_profiles = []

    controller_total = 0
    repeated_total = 0

    volume_routes = 0
    expression_routes = 0

    for route in inspection.routes():

        transitions = instruments.history(route)

        declarations = [
            change
            for change in transitions
            if change.event.message_type
            == "program_change"
        ]

        programs = tuple(
            change.after.program.value
            for change in declarations
        )

        # Preserve the distinction between an initial
        # declaration and a subsequent change.
        program_changes = sum(
            first != second
            for first, second in zip(
                programs, programs[1:]
            )
        )

        activated_banks = [
            (
                (
                    change.after.active_msb.value
                    if change.after.active_msb
                    is not None else None
                ),
                (
                    change.after.active_lsb.value
                    if change.after.active_lsb
                    is not None else None
                ),
            )
            for change in declarations
        ]

        bank_changes = sum(
            first != second
            for first, second in zip(
                activated_banks,
                activated_banks[1:],
            )
        )

        instrumentation = InstrumentProfile(
            declarations=len(declarations),
            program_changes=program_changes,
            bank_changes=bank_changes,
            programs=tuple(
                dict.fromkeys(programs)
            ),
            initial_program=(
                programs[0] if programs else None
            ),
            final_program=(
                programs[-1] if programs else None
            ),
            first_tick=(
                declarations[0].event.absolute_tick
                if declarations else None
            ),
            last_tick=(
                declarations[-1].event.absolute_tick
                if declarations else None
            ),
        )

        controller_profiles = []

        for key in controllers.route_keys.get(
            route, ()
        ):

            history = controllers.histories[key]

            if not history.instructions:
                continue

            low, high = history.value_range

            repeated = history.repeated_count

            changed = sum(
                item.previous is not None
                and not item.repeats_value
                for item in history.instructions
            )

            profile = ControllerProfile(
                number=key.controller,
                name=controller_name(
                    key.controller
                ),
                declarations=history.count,
                changed_values=changed,
                repeated_values=repeated,
                minimum=low,
                maximum=high,
                first_tick=history.ticks[0],
                last_tick=history.ticks[-1],
                channel_mode=key.is_channel_mode,
            )

            controller_profiles.append(profile)

            controller_total += history.count
            repeated_total += repeated

            if profile.varying:

                if key.controller == 7:
                    volume_routes += 1

                if key.controller == 11:
                    expression_routes += 1

        performance_counts = Counter()

        for key, history in performance.histories.items():

            if key.route == route:

                performance_counts[key.kind] += (
                    len(history.events)
                )

        route_profiles.append(
            RouteProfile(
                route=route,
                track_indices=tuple(
                    sorted(track_sets[route])
                ),
                note_onsets=note_onsets[route],
                instrumentation=instrumentation,
                controllers=tuple(
                    controller_profiles
                ),
                pitchwheel_count=(
                    performance_counts["pitchwheel"]
                ),
                aftertouch_count=(
                    performance_counts["aftertouch"]
                ),
                polytouch_count=(
                    performance_counts["polytouch"]
                ),
            )
        )

    observations = []

    for item in inspection.observations():

        classification, title = (
            OBSERVATION_LABELS.get(
                item.category,
                ("information", item.category),
            )
        )

        observations.append(
            ReportObservation(
                classification=classification,
                title=title,
                source=item,
                position=chronology.position_at(
                    item.tick
                ),
            )
        )

    limitations = [
        "Encoded instrumentation may differ from "
        "the instrument selected for rendering.",

        "Unspecified controller values are not "
        "replaced with synthesizer defaults.",

        "Repeated values are not necessarily "
        "redundant instructions.",

        "Controller statistics describe declarations, "
        "not audible dynamics or effective device state.",
    ]

    if any(
        route.port is None
        for route in inspection.routes()
    ):
        limitations.append(
            "Unspecified MIDI ports remain distinct "
            "from explicitly declared port zero."
        )

    if any(
        item.classification == "caution"
        for item in observations
    ):
        limitations.append(
            "Simultaneous cross-track instructions "
            "may depend on execution order."
        )

    if performance.resets:
        limitations.append(
            "Controller reset interpretation is "
            "provisional and device-dependent."
        )

    if performance.sysex:
        limitations.append(
            "System Exclusive payloads have not "
            "been interpreted."
        )

    return InspectionReport(
        summary=summary,
        routes=tuple(route_profiles),
        observations=tuple(observations),
        limitations=tuple(limitations),
        controller_declarations=controller_total,
        repeated_controller_values=repeated_total,
        volume_varying_routes=volume_routes,
        expression_varying_routes=expression_routes,
    )
