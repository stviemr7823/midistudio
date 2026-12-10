"""Presentation-only composition of qualified melodic evidence with theory reports."""
from collections import Counter
from .melodic_summary import summarize_melodic

HEADING = "## Melodic and motivic material"
UNAVAILABLE = "Melodic evidence unavailable for this revision; earlier theory observations retained."


def _interval(n):
    if n == 0:
        return "repeated pitch"
    names = ("unison", "minor second", "major second", "minor third", "major third",
             "perfect fourth", "tritone", "perfect fifth", "minor sixth", "major sixth",
             "minor seventh", "major seventh", "octave")
    return ("ascending " if n > 0 else "descending ") + (names[abs(n)] if abs(n) <= 12 else f"{abs(n)}-semitone interval")


def _location(row):
    a, b = row.get("midi_measure_start"), row.get("midi_measure_end")
    if a is None:
        return "location unavailable"
    return f"m. {a}" if b is None or a == b else f"mm. {a}–{b}"


def _names(summary):
    names = {row["part"]: " ".join((row["name"] or "").split()) or "MIDI part " + row["part"]
             for row in summary["part_presence"]}
    counts = Counter(names.values())
    return {p: f"{name} (MIDI part {p})" if counts[name] > 1 else name for p, name in names.items()}


def _long_passages(s):
    return sorted((p for p in s["passages"] if p["note_count"] >= 5),
                  key=lambda p: (-p["note_count"], -p["supported_fragments"], p["record_id"]))[:5]


def musical_observation(s):
    names = _names(s)
    motives = s["motives"]
    passages = _long_passages(s)
    observations = []
    if motives:
        m = motives[0]
        observations.append(f"A high-priority recurring {m['notes']}-note figure has "
                            + ", ".join(map(_interval, m["intervals_semitones"]))
                            + f" ({m['ensemble_occurrences']} encoded ensemble occurrences).")
    if passages:
        p = passages[0]
        observations.append(f"A longer candidate in {names.get(p['part'], 'MIDI part ' + p['part'])}, "
                            f"{_location(p)}, spans {p['note_count']} notes; "
                            f"{p['supported_fragments']} supported fragments.")
    if not observations:
        observations.append("No representative recurring motive or longer passage was retrieved.")
    return " ".join(observations)


def render_melodic_material(s):
    names = _names(s)
    def part(p):
        return names.get(p, "MIDI part " + p)
    lines = [HEADING, "", classification_text(s), "", "Recurring motive candidates (selected by inspection priority; related figures grouped):"]
    # Group figures with repeated opening pitches and equal onset proportions.
    # Keep each candidate and its independent counts; grouping is display only.
    grouped = {}
    for m in s["motives"]:
        iv = m["intervals_semitones"]
        key = ("repeated", m["notes"], tuple(m["onset_gap_ratio"])) if len(iv) >= 3 and iv[:2] == [0, 0] else ("individual", m["motive_id"])
        grouped.setdefault(key, []).append(m)
    for group in grouped.values():
        if len(group) > 1:
            lines.append("- Related repeated-pitch figures (separate recurrence counts):")
        for m in group:
            intervals = ", ".join(map(_interval, m["intervals_semitones"]))
            rhythm = ":".join(map(str, m["onset_gap_ratio"]))
            lines.append(f"{'  -' if len(group) > 1 else '-'} {m['notes']}-note figure: {intervals}; onset-spacing proportions {rhythm}. "
                         f"{m['ensemble_occurrences']} ensemble occurrences, {m['instrumental_occurrences']} instrumental occurrences.")
            for o in [o for o in s["occurrences"] if o["motive_id"] == m["motive_id"]][:1]:
                if o["motive_id"] == m["motive_id"]:
                    label = o["label"].replace("_", " ")
                    lines.append(f"{'    ' if len(group) > 1 else '  '}Example: {_location(o)}, {', '.join(map(part, o['parts']))}; {label}"
                                 + ("; doubled." if o["doubled"] else "."))
    if not s["motives"]:
        lines.append("No motive examples retrieved; this does not establish an absence of motives.")
    lines.extend(["", "Longer melodic continuity (selected candidate passages):"])
    for p in _long_passages(s):
        lines.append(f"- {part(p['part'])}, {_location(p)}: {p['note_count']} notes; {p['supported_fragments']} supported fragments.")
    if not _long_passages(s):
        lines.append("No candidate of at least five notes retrieved; shorter figures are not listed here.")
    if s["part_presence"]:
        lines.extend(["", "Instrumental distribution (upstream fragment classifications, not final note counts):"])
        for p in s["part_presence"]:
            lines.append(f"- {part(p['part'])}: {p['melodic_candidate']} melodic candidates; {p['figuration_candidate']} figuration candidates; {p['uncertain']} uncertain.")
    c = s["category_counts"]
    lines.extend(["", f"Recorded evidence includes {c.get('doubling', 0)} doubling records, {c.get('variant', 0)} variant relationships and {c.get('transfer', 0)} recurrence-based transfers."])
    for row in s["doubling"][:3]:
        lines.append("- Doubling example: " + ", ".join(map(part, row["parts"])) + ".")
    for row in s["conflict_examples"][:3]:
        competing = ", ".join(k for k, v in (("bass", row["bass_evidence"]), ("figuration", row["figuration_evidence"])) if v) or "competing classifications"
        lines.append(f"- Conflicting evidence: {part(row['part'])}, {_location(row)}; {competing}.")
    lines.extend(["", "Examples are bounded samples. The absence of a sampled conflict does not establish the absence of conflicts. Recurrences are encoded MIDI occurrences, not verified formal or thematic counts. Passages are candidates, not established phrases. Measures are MIDI-derived, not verified printed-score measures."])
    return "\n".join(lines)


def classification_text(s):
    n, a, b = s["note_count"], s["supported_notes"], s["possible_notes"]
    if not n:
        return "No encoded notes in the melodic evidence."
    percussion = s["note_labels"].get("excluded_percussion", 0)
    return (f"Of {n:,} encoded notes, {a:,} have supported melodic evidence and {b:,} have possible melodic evidence. "
            + (f"{percussion:,} percussion notes are excluded from pitched analysis. " if percussion else "")
            + "These are detector classifications, not verified principal-melody coverage.")


def compose_melodic_report(report, summary_text, evidence, snapshot):
    """Return display products only; do not alter cached theory or LM briefing."""
    try:
        if snapshot is None or snapshot.source_id != evidence.get("source", {}).get("midi_sha256"):
            raise ValueError("Unavailable or incompatible melodic snapshot")
        s = summarize_melodic(snapshot)
        if s is None or s["source_id"] != snapshot.source_id:
            raise ValueError("Incompatible melodic summary")
        section = render_melodic_material(s)
        start = report.find("## Motivic material\n")
        end = report.find("## Recurring figuration\n", max(0, start))
        if start >= 0 and end > start:
            report = report[:start] + section + "\n\nEarlier short-motive and passage inventories remain in the cached theory evidence. The following figuration observations use the earlier method.\n\n" + report[end:]
        else:
            report = report.rstrip() + "\n\n" + section
        if summary_text is not None:
            summary_text = summary_text.rstrip() + "\n\nMelodic evidence (additional method): " + classification_text(s) + " " + musical_observation(s)
        return report, summary_text, ""
    except Exception:
        return report.rstrip() + "\n\n" + UNAVAILABLE, summary_text, UNAVAILABLE
