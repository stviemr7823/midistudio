"""Convert a MidiDocument into a human-readable symbolic musical brief."""

from __future__ import annotations

from midi_studio.engine.gm_spec import midi_note_name
from midi_studio.models import MidiDocument


def to_brief(doc: MidiDocument) -> str:
    lines: list[str] = [
        f"MUSICAL BRIEF — {doc.filepath.name}",
        "=" * 54,
        "",
        "OVERVIEW",
        f"  Duration      : {doc.duration_seconds:.1f}s ({doc.duration_bars} bars)",
        f"  MIDI format   : type {doc.format} ({doc.ticks_per_beat} ticks/beat)",
    ]

    if doc.tempo_map:
        bpms = list(dict.fromkeys(t.bpm for t in doc.tempo_map))
        if len(bpms) == 1:
            lines.append(f"  Tempo         : {bpms[0]} BPM — constant")
        elif len(bpms) <= 6:
            lines.append(f"  Tempo         : Variable — {', '.join(str(b) for b in bpms)} BPM")
        else:
            lines.append(
                f"  Tempo         : Rubato / variable ({len(bpms)} markings, "
                f"{min(bpms)}–{max(bpms)} BPM)"
            )

    if doc.time_signatures:
        sigs = list(dict.fromkeys(t.signature for t in doc.time_signatures))
        meter = sigs[0] if len(sigs) == 1 else f"Mixed — {' and '.join(sigs)}"
        lines.append(f"  Meter         : {meter}")

    if doc.key_signatures:
        keys = list(dict.fromkeys(k.key for k in doc.key_signatures))
        if len(keys) == 1:
            k0 = doc.key_signatures[0]
            suffix = ""
            if k0.detected and k0.confidence is not None:
                suffix = f" (detected, confidence {k0.confidence})"
            elif k0.detected:
                suffix = " (detected)"
            lines.append(f"  Key           : {keys[0]}{suffix}")
        else:
            extra = "..." if len(keys) > 6 else ""
            lines.append(f"  Tonality      : Modulatory — {', '.join(keys[:6])}{extra}")

    lines.append(f"\nINSTRUMENTATION — {len(doc.channels)} active channel(s)")
    for ch, s in sorted(doc.channels.items()):
        mid = (s.pitch_min + s.pitch_max) / 2.0
        if mid < 50:
            register = "low register"
        elif mid < 60:
            register = "lower-middle register"
        elif mid < 70:
            register = "middle register"
        elif mid < 80:
            register = "upper-middle register"
        else:
            register = "high register"

        if s.avg_interval < 2:
            motion = "conjunct"
        elif s.avg_interval < 4:
            motion = "mixed conjunct/disjunct"
        else:
            motion = "disjunct"

        lo_name = midi_note_name(s.pitch_min)
        hi_name = midi_note_name(s.pitch_max)
        missing_tag = " [PATCH MISSING]" if s.patch_missing else ""
        lines.append(
            f"  Ch {ch + 1:2d}  {s.display_name}{missing_tag}: "
            f"{s.note_count} notes, {register}, {motion} "
            f"({lo_name}–{hi_name}, span {s.pitch_max - s.pitch_min} st)"
        )

    if doc.dynamic_range:
        avg_v = doc.dynamic_range["avg"]
        span = int(doc.dynamic_range["range"])
        if avg_v > 100:
            dyn_char = "forte to fortissimo"
        elif avg_v > 80:
            dyn_char = "mezzo-forte to forte"
        elif avg_v > 60:
            dyn_char = "mezzo-piano to mezzo-forte"
        else:
            dyn_char = "piano to mezzo-piano"

        dyn_range = (
            "wide dynamic range" if span > 80
            else "moderate dynamic range" if span > 40
            else "narrow dynamic range"
        )
        lines.append(f"\nDYNAMICS — {dyn_char}, {dyn_range} (avg vel {avg_v}, span {span})")

    texture = (
        "dense, active texture" if doc.note_density > 20
        else "moderately active texture" if doc.note_density > 8
        else "spare, open texture"
    )
    lines.append(f"TEXTURE — {texture} ({doc.note_density} notes/bar average)")

    if doc.sections:
        lines.append(f"\nFORM — {len(doc.sections)} section(s)")
        lines.append(f"  {'Bars':<10} {'Notes':>6} {'Avg Vel':>9} {'Pitch Range':>14}")
        lines.append(f"  {'-' * 10} {'-' * 6} {'-' * 9} {'-' * 14}")
        for sec in doc.sections:
            pr = f"{midi_note_name(sec.pitch_min)}–{midi_note_name(sec.pitch_max)}"
            lines.append(f"  {sec.bars:<10} {sec.total_notes:>6} {sec.avg_velocity:>9.1f} {pr:>14}")

    if doc.form_observations:
        lines.append("\nOBSERVATIONS")
        for obs in doc.form_observations:
            lines.append(f"  — {obs}")

    return "\n".join(lines)