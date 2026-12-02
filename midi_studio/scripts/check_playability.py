#!/usr/bin/env python3
"""Console runner to inspect Tier 1 playability diagnostics on a MIDI file."""

from __future__ import annotations

import argparse
from pathlib import Path

from midi_studio.engine.instrument_profiles import load_instrument_registry
from midi_studio.engine.midi_reader import analyze_midi
from midi_studio.engine.playability import run_playability
from midi_studio.engine.sf_inspect import load_soundfont_stack


def main() -> int:
    parser = argparse.ArgumentParser(description="Run MIDI Studio Tier 1 playability checks.")
    parser.add_argument("midi_file", type=Path, help="Path to .mid / .midi file")
    parser.add_argument(
        "--sf",
        type=Path,
        nargs="*",
        default=[],
        help="Optional SoundFont (.sf2/.sf3/.dls) paths in stack override order",
    )
    args = parser.parse_args()

    sf_stack = load_soundfont_stack(args.sf) if args.sf else None
    doc = analyze_midi(args.midi_file, sf_stack=sf_stack)
    registry = load_instrument_registry()

    print(f"File: {doc.filepath.name} | Notes: {doc.total_notes} | Bars: {doc.duration_bars}")
    for ch, summary in sorted(doc.channels.items()):
        prof = registry.resolve_channel(summary)
        prof_label = prof.label if prof else "(unprofiled)"
        print(f"  Ch {ch + 1:2d}: {summary.display_name} -> {prof_label}")

    diagnostics = run_playability(doc, registry)
    print(f"\nDiagnostics ({len(diagnostics)}):")
    for d in diagnostics:
        ch_str = "Global" if d.channel < 0 else f"Ch {d.channel + 1:2d}"
        bars_str = f"Bar {d.bar_start}" if d.bar_start == d.bar_end else f"Bars {d.bar_start}-{d.bar_end}"
        print(f"  [{d.severity.upper():7s}] [{ch_str} | {bars_str} @ {d.time_sec:6.2f}s] ({d.rule_id}) {d.summary}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())