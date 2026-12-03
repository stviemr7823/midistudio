"""Concise musician-facing presentation of existing evidence."""

from collections import Counter


def meter_description(doc):
    """Describe encoded meter by occupied measure coverage."""
    measure_map = doc.measure_map

    if measure_map is not None:
        counts = Counter(
            f"{m.numerator}/{m.denominator}"
            for m in measure_map.measures
            if m.length_ticks > 0
        )

        if counts:
            ranked = counts.most_common()
            primary, count = ranked[0]

            if len(ranked) == 1:
                return primary

            signatures = ", ".join(
                meter for meter, _ in ranked
            )

            if count * 2 > sum(counts.values()):
                others = ", ".join(
                    meter for meter, _ in ranked[1:]
                )
                return f"Predominantly {primary}; also {others}"

            return f"Mixed meter: {signatures}"

    signatures = list(dict.fromkeys(
        t.signature for t in doc.time_signatures
    ))

    if not signatures:
        return "Unspecified"

    if len(signatures) == 1:
        return signatures[0]

    return "Mixed meter: " + ", ".join(signatures)


def tempo_description(doc):
    bpms = [
        t.bpm for t in doc.tempo_map
        if t.bpm > 0
    ]

    if not bpms:
        return "Unspecified"

    low, high = min(bpms), max(bpms)

    if low == high:
        return f"{low:g} BPM"

    return f"{low:g}–{high:g} BPM"


def key_description(doc):
    keys = doc.key_signatures

    if not keys:
        return "Unspecified"

    declared = list(dict.fromkeys(
        k.key for k in keys if not k.detected
    ))

    if declared:
        return ", ".join(declared)

    detected = list(dict.fromkeys(k.key for k in keys))
    return ", ".join(detected) + " (estimated)"


def instrumentation_description(doc):
    families = sorted({
        c.family for c in doc.channels.values()
        if c.family and c.family.lower() != "unknown"
    })

    count = len(doc.channels)

    description = (
        f"{count} active MIDI "
        f"{'channel' if count == 1 else 'channels'}"
    )

    if families:
        description += "\n" + ", ".join(families)

    return description


def melodic_description(doc):
    """Describe only sufficiently represented melodic evidence."""

    channels = [
        c for c in doc.channels.values()
        if not c.is_percussion
    ]

    notes = sum(c.note_count for c in channels)

    measurements = [
        c.melodic for c in channels
        if c.melodic is not None and c.melodic.available
    ]

    participating = sum(
        m.participating_note_count for m in measurements
    )

    intervals = sum(
        m.interval_count for m in measurements
    )

    if (
        not notes
        or participating / notes < 0.25
        or intervals < 8
    ):
        return None

    stepwise = sum(m.stepwise_count for m in measurements)
    leaps = sum(m.leap_count for m in measurements)
    repeated = sum(m.repeated_count for m in measurements)

    if stepwise / intervals >= 0.60:
        return "Predominantly stepwise melodic movement."

    if leaps / intervals >= 0.60:
        return "Frequent melodic leaps."

    if repeated / intervals >= 0.60:
        return "Frequent repeated notes."

    return "A mixture of steps, leaps and repeated notes."


def concise_sections(doc):
    """Return a small set of titled, readable sections."""

    seconds = max(0, int(doc.duration_seconds))
    mins, secs = divmod(seconds, 60)

    sections = [
        (
            "Overview",
            f"Duration: {mins}:{secs:02d}\n"
            f"Measures: {doc.duration_bars}\n"
            f"Tempo: {tempo_description(doc)}\n"
            f"Meter: {meter_description(doc)}\n"
            f"Key: {key_description(doc)}",
        ),
        (
            "Instrumentation",
            instrumentation_description(doc),
        ),
    ]

    melody = melodic_description(doc)

    if melody:
        sections.append(("Melodic character", melody))

    return sections
