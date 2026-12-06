"""Render evidence-based symbolic musical measurements.

The brief describes admitted MIDI information without
claiming acoustic dynamics, independent musical voices,
or formal structure that has not been established.
"""

from __future__ import annotations

from midi_studio.engine.gm_spec import midi_note_name
from midi_studio.engine.melodic_measurement import MelodicStatus
from midi_studio.models import MidiDocument
from midi_studio.midi.metadata import read_metadata


def metadata_observation_lines(doc):
    """Describe supplied metadata, never infer attribution."""
    midi = getattr(doc, "raw_midi", None)
    if midi is None:
        return ["No descriptive MIDI metadata available."]
    metadata = read_metadata(midi)
    fields = (
        ("Title (sequence name)", metadata.title),
        ("Composer", metadata.composer),
        ("Arranger", metadata.arranger),
        ("Copyright", metadata.copyright),
        ("Date", metadata.date),
        ("Comments", metadata.comments),
    )
    lines = [f"{label}: {value}" for label, value in fields if value.strip()]
    lines.extend(f"Additional text: {value}" for value in metadata.additional_text if value.strip())
    return lines or ["No descriptive MIDI metadata supplied."]


def _append_activity(lines, activity, indent="  "):
    if activity is None:
        lines.append(
            f"{indent}Symbolic activity not measured."
        )
        return

    lines.append(
        f"{indent}Peak simultaneous notes: "
        f"{activity.peak_polyphony}"
    )

    lines.append(
        f"{indent}Mean active polyphony: "
        f"{activity.mean_polyphony:.2f}"
    )

    if activity.active_ticks > 0:
        lines.append(
            f"{indent}Polyphonic activity: "
            f"{activity.polyphonic_fraction:.1%}"
        )

    lines.append(
        f"{indent}Onset positions: "
        f"{activity.onset_group_count}, "
        f"{activity.simultaneous_onset_count} "
        "with multiple note onsets"
    )

    if activity.zero_duration_count:
        lines.append(
            f"{indent}Zero-duration notes: "
            f"{activity.zero_duration_count}"
        )


def _append_melodic(lines, summary, indent="    "):
    """Render qualified pitch transitions and their coverage."""

    if summary.is_percussion:
        lines.append(
            f"{indent}Melodic pitch analysis not applicable."
        )
        return

    melodic = summary.melodic

    if melodic is None:
        lines.append(
            f"{indent}Melodic movement not measured."
        )
        return

    if melodic.status == MelodicStatus.PERCUSSION:
        lines.append(
            f"{indent}Melodic pitch analysis not applicable."
        )
        return

    if melodic.available:
        if melodic.status == MelodicStatus.PARTIAL:
            lines.append(
                f"{indent}Partial melodic measurement "
                "— qualified passages only."
            )
        else:
            lines.append(
                f"{indent}Complete qualified melodic measurement."
            )

        lines.append(
            f"{indent}Qualified pitch transitions: "
            f"{melodic.interval_count}/"
            f"{melodic.candidate_transition_count} "
            f"({melodic.transition_coverage:.1%})"
        )

        lines.append(
            f"{indent}Note coverage: "
            f"{melodic.participating_note_count}/"
            f"{melodic.note_count} "
            f"({melodic.note_coverage:.1%})"
        )

        lines.append(
            f"{indent}Qualified runs: "
            f"{melodic.qualified_run_count}, "
            f"longest {melodic.longest_run_notes} notes"
        )

        # Retain the established label for compatibility.
        # The qualification and coverage above define
        # the scope of these interval measurements.
        lines.append(
            f"{indent}Melodic intervals: "
            f"mean {melodic.mean_interval:.2f} st, "
            f"maximum {melodic.max_interval} st "
            f"({melodic.interval_count} transitions)"
        )

        lines.append(
            f"{indent}Interval distribution: "
            f"{melodic.stepwise_fraction:.1%} steps, "
            f"{melodic.repeated_fraction:.1%} repeated, "
            f"{melodic.leap_fraction:.1%} leaps"
        )

        lines.append(
            f"{indent}Direction: "
            f"{melodic.ascending_count} ascending, "
            f"{melodic.descending_count} descending, "
            f"{melodic.repeated_count} repeated"
        )

    elif melodic.status == MelodicStatus.POLYPHONIC:
        lines.append(
            f"{indent}Melodic measurement withheld "
            "— overlapping notes."
        )

        if melodic.candidate_transition_count:
            lines.append(
                f"{indent}Qualified pitch transitions: "
                f"0/{melodic.candidate_transition_count} "
                "(0.0%)"
            )
        else:
            lines.append(
                f"{indent}No consecutive onset-group "
                "transitions."
            )

    else:
        lines.append(
            f"{indent}Insufficient melodic evidence."
        )

    if melodic.overlapping_note_count:
        lines.append(
            f"{indent}Notes involved in overlaps: "
            f"{melodic.overlapping_note_count}/"
            f"{melodic.note_count}"
        )

    if melodic.excluded_zero_duration_count:
        lines.append(
            f"{indent}Zero-duration notes excluded "
            f"from melodic measurement: "
            f"{melodic.excluded_zero_duration_count}"
        )


def _section_pitch_range(doc, section):
    """Return the range of non-percussion notes in a section.

    Existing section summaries retain all note-event counts.
    Percussion key numbers must not be interpreted as pitches.
    """

    try:
        bounds = (
            section.bars
            .replace("–", "-")
            .replace("—", "-")
            .split("-")
        )

        first = int(bounds[0].strip())
        last = int(bounds[-1].strip())

    except (ValueError, AttributeError, IndexError):
        return "Unavailable"

    if len(doc.notes) == 0:
        return "—"

    notes = doc.notes[
        (doc.notes["bar"] >= first - 1)
        & (doc.notes["bar"] <= last - 1)
    ]

    pitched_channels = {
        channel
        for channel, summary in doc.channels.items()
        if not summary.is_percussion
    }

    pitches = [
        int(note["pitch"])
        for note in notes
        if int(note["channel"]) in pitched_channels
    ]

    if not pitches:
        return "—"

    return (
        f"{midi_note_name(min(pitches))}–"
        f"{midi_note_name(max(pitches))}"
    )


def to_brief(doc: MidiDocument) -> str:
    lines: list[str] = [
        f"MUSICAL BRIEF — {(getattr(doc, 'display_path', None) or doc.filepath).name}",
        "=" * 54,
        "",
        "OVERVIEW",
        f"  Duration      : {doc.duration_seconds:.1f}s "
        f"({doc.duration_bars} bars)",
        f"  MIDI format   : type {doc.format} "
        f"({doc.ticks_per_beat} ticks/beat)",
    ]

    if doc.tempo_map:
        bpms = list(dict.fromkeys(
            t.bpm for t in doc.tempo_map
        ))

        if len(bpms) == 1:
            lines.append(
                f"  Tempo         : {bpms[0]} BPM — constant"
            )

        elif len(bpms) <= 6:
            lines.append(
                "  Tempo         : Variable — "
                + ", ".join(str(b) for b in bpms)
                + " BPM"
            )

        else:
            lines.append(
                f"  Tempo         : Variable "
                f"({len(bpms)} distinct values, "
                f"{min(bpms)}–{max(bpms)} BPM)"
            )

    if doc.time_signatures:
        sigs = list(dict.fromkeys(
            t.signature for t in doc.time_signatures
        ))

        meter = (
            sigs[0]
            if len(sigs) == 1
            else "Mixed — " + " and ".join(sigs)
        )

        lines.append(f"  Meter         : {meter}")

    if doc.key_signatures:
        keys = list(dict.fromkeys(
            k.key for k in doc.key_signatures
        ))

        if len(keys) == 1:
            k0 = doc.key_signatures[0]

            suffix = ""

            if k0.detected and k0.confidence is not None:
                suffix = (
                    f" (detected, confidence {k0.confidence})"
                )

            elif k0.detected:
                suffix = " (detected)"

            lines.append(
                f"  Key           : {keys[0]}{suffix}"
            )

        else:
            extra = "..." if len(keys) > 6 else ""

            lines.append(
                "  Key signatures: "
                + ", ".join(keys[:6])
                + extra
            )

    lines.append(
        f"\nINSTRUMENTATION — "
        f"{len(doc.channels)} active MIDI channel(s)"
    )

    for ch, summary in sorted(doc.channels.items()):
        missing_tag = (
            " [PATCH MISSING]"
            if summary.patch_missing
            else ""
        )

        lines.append(
            f"  Ch {ch + 1:2d}  "
            f"{summary.display_name}{missing_tag}:"
        )

        if summary.is_percussion:
            lines.append(
                f"    {summary.note_count} percussion note events"
            )

        else:
            low = midi_note_name(summary.pitch_min)
            high = midi_note_name(summary.pitch_max)
            span = summary.pitch_max - summary.pitch_min

            lines.append(
                f"    {summary.note_count} notes, "
                f"{low}–{high}, span {span} st"
            )

        _append_activity(
            lines, summary.activity, indent="    "
        )

        _append_melodic(
            lines, summary, indent="    "
        )

    if doc.dynamic_range:
        velocity = doc.dynamic_range

        lines.append("\nMIDI VELOCITY")

        lines.append(
            f"  Minimum {velocity['min']:g}, "
            f"maximum {velocity['max']:g}, "
            f"mean {velocity['avg']:g}, "
            f"span {velocity['range']:g}"
        )

        lines.append(
            "  Note-on velocity; acoustic dynamics "
            "have not been measured."
        )

    lines.append("\nSYMBOLIC NOTE ACTIVITY")

    lines.append(
        f"  Note density: {doc.note_density} "
        "notes/bar average"
    )

    _append_activity(lines, doc.activity)

    lines.append(
        "  Activity describes MIDI note intervals, "
        "not independent musical voices."
    )

    if doc.sections:
        lines.append(
            f"\nANALYTICAL SECTIONS — "
            f"{len(doc.sections)} window(s)"
        )

        lines.append(
            f"  {'Bars':<10} "
            f"{'Notes':>6} "
            f"{'Avg Vel':>9} "
            f"{'Pitched Range':>16}"
        )

        lines.append(
            f"  {'-' * 10} "
            f"{'-' * 6} "
            f"{'-' * 9} "
            f"{'-' * 16}"
        )

        for section in doc.sections:
            pitch_range = _section_pitch_range(
                doc, section
            )

            lines.append(
                f"  {section.bars:<10} "
                f"{section.total_notes:>6} "
                f"{section.avg_velocity:>9.1f} "
                f"{pitch_range:>16}"
            )

        lines.append(
            "  Fixed analytical windows; "
            "musical form has not been inferred."
        )

    lines.append("\nOBSERVATIONS")
    lines.append("  Composition information (embedded MIDI metadata)")
    for entry in metadata_observation_lines(doc):
        lines.extend(f"    {line}" for line in entry.splitlines())

    for observation in doc.form_observations:
        lines.append(f"  — {observation}")

    if doc.errors:
        lines.append("\nMIDI EXTRACTION DIAGNOSTICS")

        lines.append(
            f"  {len(doc.errors)} recorded observation(s)"
        )

        # Bound the brief independently of file size.
        for error in doc.errors[:10]:
            lines.append(f"  — {error}")

        if len(doc.errors) > 10:
            lines.append(
                f"  — {len(doc.errors) - 10} additional "
                "diagnostic(s) retained in the document."
            )

    return "\n".join(lines)
