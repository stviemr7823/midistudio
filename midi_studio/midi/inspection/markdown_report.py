"""Musician-oriented Markdown presentation of MIDI evidence.

Consumes the deterministic inspection report without
performing additional analysis or importing UI equipment.
"""

from __future__ import annotations

from .report import InspectionReport
from .instrumentation import Route


def _escape(value: object) -> str:
    """Render arbitrary text as inert Markdown content."""

    text = str(value)

    text = text.replace("\r", " ").replace("\n", " ")

    text = text.replace("\\", "\\\\")

    for character in (
        "`", "*", "_", "[", "]", "<", ">",
        "|", "#", "!", "~", "&",
    ):
        text = text.replace(
            character, "\\" + character
        )

    return text


def _number(value) -> str:

    if value is None:
        return "Unavailable"

    return f"{value:,}"


def _duration(seconds: float | None) -> str:

    if seconds is None:
        return "Unavailable"

    milliseconds = round(seconds * 1000)

    minutes, remainder = divmod(
        milliseconds, 60000
    )

    whole_seconds, fraction = divmod(
        remainder, 1000
    )

    return (
        f"{minutes}:{whole_seconds:02d}"
        f".{fraction:03d}"
    )


def _port(route: Route) -> str:

    if route.port is None:
        return "Unspecified"

    return str(route.port)


def _route(route: Route | None) -> str:

    if route is None:
        return "File-level"

    return (
        f"Channel {route.channel + 1}, "
        f"port {_port(route)}"
    )


def _table(lines, headers, rows):

    lines.append(
        "| " + " | ".join(
            _escape(value)
            for value in headers
        ) + " |"
    )

    lines.append(
        "| " + " | ".join(
            "---" for _ in headers
        ) + " |"
    )

    for row in rows:

        lines.append(
            "| " + " | ".join(
                _escape(value)
                for value in row
            ) + " |"
        )

    lines.append("")


def render_inspection_markdown(
    report: InspectionReport,
) -> str:

    summary = report.summary

    lines = [
        "# MIDI Inspection",
        "",
        "This report describes the instructions "
        "encoded in the MIDI document. "
        "It is separate from musical analysis "
        "and does not require a language model.",
        "",
        "## File structure",
        "",
    ]

    _table(
        lines,
        ("Property", "Value"),
        (
            ("MIDI format", summary.midi_format),
            ("Timing mode", summary.timing_mode),
            ("Timing division", summary.timing_division),
            ("Tracks", _number(summary.track_count)),
            (
                "Port/channel combinations",
                _number(summary.route_count),
            ),
            ("Measures", _number(summary.measures)),
            (
                "Duration",
                _duration(summary.duration_seconds),
            ),
            (
                "Total messages",
                _number(summary.event_count),
            ),
            (
                "Note messages",
                _number(summary.note_message_count),
            ),
            (
                "Non-note messages",
                _number(summary.non_note_message_count),
            ),
        ),
    )

    if not summary.chronology_available:

        lines.extend([
            "Musical positioning and combined "
            "channel-state interpretation are "
            "unavailable for this document.",
            "",
        ])

    lines.extend([
        "## Instrumentation",
        "",
    ])

    if report.routes:

        lines.extend([
            "Program numbers are shown as encoded "
            "MIDI values (0–127). They are not "
            "necessarily the instruments selected "
            "for playback.",
            "",
        ])

        rows = []

        for profile in report.routes:

            instrument = profile.instrumentation

            programs = (
                ", ".join(
                    str(program)
                    for program in instrument.programs
                )
                if instrument.programs
                else "Not specified"
            )

            rows.append((
                profile.display_channel,
                _port(profile.route),
                programs,
                instrument.declarations,
                instrument.program_changes,
                instrument.bank_changes,
            ))

        _table(
            lines,
            (
                "Channel",
                "Port",
                "Programs",
                "Declarations",
                "Program changes",
                "Bank changes",
            ),
            rows,
        )

        lines.extend([
            "Program changes count differences "
            "between successive program declarations, "
            "excluding the first declaration.",
            "",
            "Bank changes compare successive "
            "activated bank declarations, which may "
            "contain incomplete bank information.",
            "",
        ])

    elif summary.chronology_available:

        lines.extend([
            "No channel instrumentation evidence "
            "was found.",
            "",
        ])

    else:

        lines.extend([
            "Combined instrumentation histories "
            "are unavailable.",
            "",
        ])

    lines.extend([
        "## Performance preparation",
        "",
    ])

    preparation = [
        (
            "Controller declarations",
            _number(report.controller_declarations),
        ),
    ]

    if summary.chronology_available:

        preparation.extend([
            (
                "Repeated controller values",
                _number(
                    report.repeated_controller_values
                ),
            ),
            (
                "Routes with varying volume",
                report.volume_varying_routes,
            ),
            (
                "Routes with varying expression",
                report.expression_varying_routes,
            ),
            (
                "Note onsets",
                _number(sum(
                    route.note_onsets
                    for route in report.routes
                )),
            ),
        ])

    counts = dict(summary.message_counts)

    preparation.extend([
        (
            "Pitch bend instructions",
            _number(counts.get("pitchwheel", 0)),
        ),
        (
            "Channel pressure instructions",
            _number(counts.get("aftertouch", 0)),
        ),
        (
            "Polyphonic pressure instructions",
            _number(counts.get("polytouch", 0)),
        ),
    ])

    _table(
        lines,
        ("Characteristic", "Count"),
        preparation,
    )

    if summary.chronology_available:

        lines.extend([
            "Varying controller values may occur "
            "during initialization or throughout "
            "the composition. They do not by "
            "themselves establish audible dynamics.",
            "",
        ])

    lines.extend([
        "### Controller inventory",
        "",
    ])

    if summary.controller_counts:

        from .report import controller_name

        _table(
            lines,
            ("CC", "Instruction", "Declarations"),
            (
                (
                    number,
                    controller_name(number),
                    _number(count),
                )
                for number, count
                in summary.controller_counts
            ),
        )

    else:

        lines.extend([
            "No controller instructions were found.",
            "",
        ])

    lines.extend([
        "### Channel performance characteristics",
        "",
    ])

    if report.routes:

        for profile in report.routes:

            lines.extend([
                f"#### {_route(profile.route)}",
                "",
                f"Note onsets: "
                f"{profile.note_onsets:,}",
                "",
            ])

            if profile.controllers:

                _table(
                    lines,
                    (
                        "CC",
                        "Instruction",
                        "Declarations",
                        "Value changes",
                        "Range",
                    ),
                    (
                        (
                            controller.number,
                            controller.name,
                            _number(
                                controller.declarations
                            ),
                            (
                                "—"
                                if controller.channel_mode
                                else _number(
                                    controller.changed_values
                                )
                            ),
                            (
                                f"{controller.minimum}"
                                f"–{controller.maximum}"
                            ),
                        )
                        for controller
                        in profile.controllers
                    ),
                )

            else:

                lines.extend([
                    "No controller declarations.",
                    "",
                ])

            pressure = []

            for name, count in (
                (
                    "Pitch bend",
                    profile.pitchwheel_count,
                ),
                (
                    "Channel pressure",
                    profile.aftertouch_count,
                ),
                (
                    "Polyphonic pressure",
                    profile.polytouch_count,
                ),
            ):

                if count:
                    pressure.append(
                        f"{name}: {count:,}"
                    )

            if pressure:

                lines.extend([
                    "; ".join(pressure),
                    "",
                ])

    elif summary.chronology_available:

        lines.extend([
            "No channel performance histories.",
            "",
        ])

    else:

        lines.extend([
            "Combined channel performance "
            "histories are unavailable.",
            "",
        ])

    lines.extend([
        "## Observations",
        "",
    ])

    if report.observations:

        for observation in report.observations:

            position = observation.position

            if position is None:

                location = (
                    f"Tick {observation.source.tick}"
                )

            else:

                if position.beat_fraction == 1:

                    location = (
                        f"Measure {position.measure}, "
                        f"end of beat {position.beat}"
                    )

                else:

                    location = (
                        f"Measure {position.measure}, "
                        f"beat {position.beat}"
                    )

                    if position.beat_fraction:

                        location += (
                            f" + {position.beat_fraction}"
                        )

            classification = (
                observation.classification.capitalize()
            )

            lines.extend([
                f"**{_escape(classification)} — "
                f"{_escape(observation.title)}**",
                "",
                f"{_escape(location)}; "
                f"{_route(observation.source.route)}.",
                "",
                _escape(
                    observation.source.description
                ),
                "",
            ])

    elif summary.chronology_available:

        lines.extend([
            "No additional observations were "
            "identified by the current inspector.",
            "",
        ])

    else:

        lines.extend([
            "Chronology-dependent observations "
            "are unavailable.",
            "",
        ])

    lines.extend([
        "## Interpretation notes",
        "",
    ])

    for limitation in report.limitations:

        lines.append(
            "- " + _escape(limitation)
        )

    lines.append("")

    return "\n".join(lines)
