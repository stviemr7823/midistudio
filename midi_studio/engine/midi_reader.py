"""Fast MIDI parser with exact tempo-integrated timing, 16-channel stats, and NumPy note array."""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import Optional

import numpy as np

from midi_studio.engine.gm_spec import (
    instrument_family,
    instrument_name,
    is_percussion_channel,
)
from midi_studio.engine.melodic_measurement import measure_melodic_motion
from midi_studio.engine.note_activity import (
    measure_note_activity,
    measure_channel_activity,
)
from midi_studio.models import (
    ChannelSummary,
    KeySig,
    MidiDocument,
    SectionSummary,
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

DEFAULT_CHUNK_BARS = 16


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
    """Parse a MIDI file into a MidiDocument with exact timing and NumPy note array."""
    source = extract_midi(midi_path)

    path = source.filepath
    mid = source.raw_midi
    tpb = source.ticks_per_beat
    duration_seconds = source.duration_seconds
    duration_bars = source.duration_bars
    tempo_timeline = source.tempo_map
    time_sigs = source.time_signatures
    key_sigs = source.key_signatures
    measure_map = source.measure_map
    notes_arr = source.notes
    ch_program = source.channel_programs
    ch_bank = source.channel_banks
    extraction_errors = source.errors

    ch_pitches: dict[int, list[int]] = {}
    ch_velocities: dict[int, list[int]] = {}
    all_velocities: list[int] = []

    # Channel statistics must follow note onset chronology,
    # not note termination or source-track collection order.
    for note in notes_arr:
        channel = int(note['channel'])
        pitch = int(note['pitch'])
        velocity = int(note['velocity'])

        ch_pitches.setdefault(channel, []).append(pitch)
        ch_velocities.setdefault(channel, []).append(velocity)
        all_velocities.append(velocity)

    # Measure symbolic activity from authoritative note records.
    document_activity = measure_note_activity(notes_arr)
    channel_activity = measure_channel_activity(notes_arr)

    # Build 16-channel summaries (only active channels)
    channels: dict[int, ChannelSummary] = {}
    for ch in sorted(ch_pitches):
        pitches = ch_pitches[ch]
        vels = ch_velocities[ch]
        is_perc = is_percussion_channel(ch)
        prog = ch_program.get(ch, 0)
        bank = 128 if is_perc else ch_bank.get(ch, 0)
        gm_name = "Percussion" if is_perc else instrument_name(prog)
        family = "Percussion" if is_perc else instrument_family(prog)
        intervals = [abs(pitches[i + 1] - pitches[i]) for i in range(len(pitches) - 1)]

        channels[ch] = ChannelSummary(
            channel=ch,
            bank=bank,
            program=prog,
            gm_name=gm_name,
            family=family,
            note_count=len(pitches),
            pitch_min=min(pitches),
            pitch_max=max(pitches),
            avg_velocity=round(sum(vels) / len(vels), 1),
            avg_interval=round(sum(intervals) / len(intervals), 2) if intervals else 0.0,
            is_percussion=is_perc,
            activity=channel_activity[ch],
            melodic=measure_melodic_motion(
                notes_arr[notes_arr["channel"] == ch],
                is_percussion=is_perc,
            ),
        )

    # Build 16-bar form sections
    sections: list[SectionSummary] = []
    if len(notes_arr) > 0:
        max_bar = int(notes_arr["bar"].max())
        for start_bar in range(0, max_bar + 1, chunk_bars):
            end_bar = min(start_bar + chunk_bars, duration_bars)
            mask = (notes_arr["bar"] >= start_bar) & (notes_arr["bar"] < end_bar)
            sec_notes = notes_arr[mask]
            if len(sec_notes) == 0:
                continue
            sections.append(
                SectionSummary(
                    section_id=f"{start_bar}-{end_bar}",
                    bars=f"{start_bar + 1}-{end_bar}",
                    bar_start=start_bar,
                    total_notes=int(len(sec_notes)),
                    avg_velocity=round(float(sec_notes["velocity"].mean()), 1),
                    pitch_min=int(sec_notes["pitch"].min()),
                    pitch_max=int(sec_notes["pitch"].max()),
                )
            )

    total_notes = len(notes_arr)
    note_density = round(total_notes / duration_bars, 2) if duration_bars > 0 else 0.0
    dynamic_range: dict[str, float] = {}
    if all_velocities:
        dynamic_range = {
            "min": float(min(all_velocities)),
            "max": float(max(all_velocities)),
            "avg": round(sum(all_velocities) / len(all_velocities), 1),
            "range": float(max(all_velocities) - min(all_velocities)),
        }

    doc = MidiDocument(
        filepath=path,
        raw_midi=mid,
        format=mid.type,
        ticks_per_beat=tpb,
        duration_seconds=duration_seconds,
        duration_bars=duration_bars,
        total_notes=total_notes,
        note_density=note_density,
        dynamic_range=dynamic_range,
        tempo_map=tempo_timeline,
        time_signatures=time_sigs,
        key_signatures=key_sigs,
        channels=channels,
        sections=sections,
        notes=notes_arr,
        measure_map=measure_map,
        activity=document_activity,
        errors=extraction_errors,
    )

    apply_soundfont_stack(doc, sf_stack)
    doc.form_observations = _build_form_observations(doc)

    from midi_studio.engine.midi_brief import to_brief

    doc.brief_text = to_brief(doc)
    return doc


def _build_form_observations(doc: MidiDocument) -> list[str]:
    """Report bounded observations from symbolic MIDI evidence."""

    obs: list[str] = []

    if doc.tempo_map:
        bpms = [t.bpm for t in doc.tempo_map]

        distinct = len(set(bpms))

        if distinct > 1:
            obs.append(
                f"Tempo variation: {distinct} distinct BPM "
                f"values, range {min(bpms)}–{max(bpms)} BPM."
            )

    if doc.channels:
        pitched = sum(
            not s.is_percussion
            for s in doc.channels.values()
        )

        percussion = sum(
            s.is_percussion
            for s in doc.channels.values()
        )

        obs.append(
            f"{pitched} active pitched MIDI channel(s), "
            f"{percussion} percussion channel(s)."
        )

        measured = [
            s.melodic
            for s in doc.channels.values()
            if s.melodic is not None
            and s.melodic.available
        ]

        if measured:
            obs.append(
                "Qualified melodic interval measurements "
                f"available for {len(measured)} channel(s)."
            )

        overlapping = [
            s for s in doc.channels.values()
            if not s.is_percussion
            and s.activity is not None
            and s.activity.peak_polyphony > 1
        ]

        if overlapping:
            obs.append(
                f"Overlapping pitched notes occur in "
                f"{len(overlapping)} channel(s)."
            )

    if doc.activity is not None:
        if doc.activity.zero_duration_count:
            obs.append(
                f"{doc.activity.zero_duration_count} "
                "zero-duration note(s) preserved."
            )

    return obs
