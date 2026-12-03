"""Fast MIDI parser with exact tempo-integrated timing, 16-channel stats, and NumPy note array."""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import Optional


from midi_studio.models import (
    KeySig,
    MidiDocument,
    SoundFontStack,
)

from midi_studio.midi.source import (
    DEFAULT_TEMPO_US,
    DEFAULT_TPB,
    build_tempo_timeline,
    tick_to_seconds,
    seconds_to_tick,
    extract_midi,
)

from midi_studio.score.analysis import (
    DEFAULT_CHUNK_BARS,
    analyze_source,
    _build_form_observations,
)


def apply_soundfont_stack(doc: MidiDocument, sf_stack: Optional[SoundFontStack]) -> None:
    """Cross-reference each channel's (bank, program) against the active SoundFontStack."""
    for ch, summary in doc.channels.items():
        if sf_stack is None or not sf_stack.presets:
            summary.sf_name = None
            summary.patch_missing = False
            continue
        lookup_bank = 128 if summary.is_percussion else summary.bank
        entry = sf_stack.resolve(lookup_bank, summary.program)
        if entry is not None:
            summary.sf_name = entry.name
            summary.patch_missing = False
        else:
            summary.sf_name = None
            summary.patch_missing = True


def detect_key_music21(midi_path: str | Path) -> Optional[KeySig]:
    """Optional slow key detection via music21 (intended for background worker)."""
    try:
        from music21 import converter  # type: ignore

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            score = converter.parse(str(midi_path))
            detected = score.analyze("key")
            conf = (
                round(float(detected.correlationCoefficient), 3)
                if hasattr(detected, "correlationCoefficient")
                else None
            )
            return KeySig(tick=0, beat=0.0, key=str(detected), detected=True, confidence=conf)
    except Exception:
        return None


def analyze_midi(
    midi_path: str | Path,
    sf_stack: Optional[SoundFontStack] = None,
    chunk_bars: int = DEFAULT_CHUNK_BARS,
) -> MidiDocument:
    """Extract, analyze, enrich and prepare a MIDI document."""
    source = extract_midi(midi_path)
    doc = analyze_source(source, chunk_bars=chunk_bars)

    apply_soundfont_stack(doc, sf_stack)

    from midi_studio.engine.midi_brief import to_brief

    doc.brief_text = to_brief(doc)
    return doc
