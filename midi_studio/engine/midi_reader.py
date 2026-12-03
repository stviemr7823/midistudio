"""Fast MIDI parser with exact tempo-integrated timing, 16-channel stats, and NumPy note array."""

from __future__ import annotations

import bisect
from collections import deque
import warnings
from pathlib import Path
from typing import Optional

import mido
import numpy as np

from midi_studio.engine.gm_spec import (
    instrument_family,
    instrument_name,
    is_percussion_channel,
)
from midi_studio.engine.measure_map import build_measure_map
from midi_studio.engine.melodic_measurement import measure_melodic_motion
from midi_studio.engine.note_activity import (
    measure_note_activity,
    measure_channel_activity,
)
from midi_studio.models import (
    NOTE_DTYPE,
    ChannelSummary,
    KeySig,
    MidiDocument,
    SectionSummary,
    SoundFontStack,
    TempoPoint,
    TimeSig,
)

DEFAULT_CHUNK_BARS = 16
DEFAULT_TEMPO_US = 500_000  # 120 BPM
DEFAULT_TPB = 480


def build_tempo_timeline(
    raw_tempos: list[tuple[int, int]],
    tpb: int,
) -> list[TempoPoint]:
    """Convert sorted (tick, tempo_us) pairs into an integrated TempoPoint timeline."""
    tempos = sorted(raw_tempos, key=lambda x: x[0])
    if not tempos or tempos[0][0] > 0:
        tempos.insert(0, (0, DEFAULT_TEMPO_US))

    # Deduplicate same-tick tempo events (keep last)
    deduped: list[tuple[int, int]] = []
    for tick, tempo_us in tempos:
        if deduped and deduped[-1][0] == tick:
            deduped[-1] = (tick, tempo_us)
        else:
            deduped.append((tick, tempo_us))

    timeline: list[TempoPoint] = []
    elapsed_sec = 0.0
    prev_tick = 0
    prev_tempo = deduped[0][1]

    for tick, tempo_us in deduped:
        if tick > prev_tick:
            elapsed_sec += ((tick - prev_tick) / tpb) * (prev_tempo / 1_000_000.0)
        bpm = round(60_000_000.0 / tempo_us, 1) if tempo_us > 0 else 120.0
        timeline.append(TempoPoint(tick=tick, time_sec=elapsed_sec, bpm=bpm, tempo_us=tempo_us))
        prev_tick = tick
        prev_tempo = tempo_us

    return timeline


def tick_to_seconds(tick: int, timeline: list[TempoPoint], tpb: int) -> float:
    """Convert an absolute MIDI tick to seconds using the integrated tempo timeline."""
    if not timeline:
        return (tick / tpb) * (DEFAULT_TEMPO_US / 1_000_000.0)
    ticks = [pt.tick for pt in timeline]
    idx = bisect.bisect_right(ticks, tick) - 1
    idx = max(0, idx)
    pt = timeline[idx]
    return pt.time_sec + ((tick - pt.tick) / tpb) * (pt.tempo_us / 1_000_000.0)


def seconds_to_tick(sec: float, timeline: list[TempoPoint], tpb: int) -> int:
    """Convert a time in seconds to an absolute MIDI tick."""
    if sec <= 0.0:
        return 0
    if not timeline:
        return int(round(sec / (DEFAULT_TEMPO_US / 1_000_000.0) * tpb))
    times = [pt.time_sec for pt in timeline]
    idx = bisect.bisect_right(times, sec) - 1
    idx = max(0, idx)
    pt = timeline[idx]
    dt = sec - pt.time_sec
    return pt.tick + int(round(dt / (pt.tempo_us / 1_000_000.0) * tpb))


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
    path = Path(midi_path)
    if not path.is_file():
        raise FileNotFoundError(f"MIDI file not found: {path}")

    mid = mido.MidiFile(str(path))
    tpb = mid.ticks_per_beat or DEFAULT_TPB

    raw_tempos: list[tuple[int, int]] = []
    time_sigs: list[TimeSig] = []
    key_sigs: list[KeySig] = []
    total_ticks = 0

    # Track per-channel bank/program (first program seen per channel)
    ch_bank_msb: dict[int, int] = {}
    ch_program: dict[int, int] = {}
    ch_bank: dict[int, int] = {}

    # Pass 1: global meta events + program/bank map
    for track in mid.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type == "set_tempo":
                raw_tempos.append((tick, msg.tempo))
            elif msg.type == "time_signature":
                sig = TimeSig(
                    tick=tick,
                    beat=round(tick / tpb, 2),
                    numerator=msg.numerator,
                    denominator=msg.denominator,
                )
                time_sigs.append(sig)
            elif msg.type == "key_signature":
                key_sigs.append(KeySig(tick=tick, beat=round(tick / tpb, 2), key=msg.key))
            elif msg.type == "control_change" and msg.control == 0:
                ch_bank_msb[msg.channel] = msg.value
            elif msg.type == "program_change":
                if msg.channel not in ch_program:
                    ch_program[msg.channel] = msg.program
                    ch_bank[msg.channel] = ch_bank_msb.get(msg.channel, 0)
        total_ticks = max(total_ticks, tick)

    tempo_timeline = build_tempo_timeline(raw_tempos, tpb)
    duration_seconds = round(tick_to_seconds(total_ticks, tempo_timeline, tpb), 2)

    # Normalize meter declarations chronologically.
    meter_by_tick = {sig.tick: sig for sig in time_sigs}
    time_sigs = []

    for _, sig in sorted(meter_by_tick.items()):
        if time_sigs and time_sigs[-1].signature == sig.signature:
            continue
        time_sigs.append(sig)

    measure_map = build_measure_map(
        tpb,
        total_ticks,
        (
            (sig.tick, sig.numerator, sig.denominator)
            for sig in time_sigs
        ),
    )

    duration_bars = measure_map.bar_count

    # Pass 2: collect note events across all tracks
    raw_notes: list[tuple[int, int, int, int, int, float, float, int]] = []
    ch_pitches: dict[int, list[int]] = {}
    ch_velocities: dict[int, list[int]] = {}
    all_velocities: list[int] = []
    extraction_errors: list[str] = []

    for track_index, track in enumerate(mid.tracks):
        tick = 0

        # Track-local FIFO pairing for overlapping
        # notes sharing the same channel and pitch.
        active: dict[
            tuple[int, int],
            deque[tuple[int, int]],
        ] = {}
        for msg in track:
            tick += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                key = (msg.channel, msg.note)
                pending = active.setdefault(key, deque())

                if pending:
                    extraction_errors.append(
                        f"overlapping_note_on: track={track_index} "
                        f"channel={msg.channel + 1} "
                        f"pitch={msg.note} tick={tick}"
                    )

                pending.append((tick, msg.velocity))
            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                key = (msg.channel, msg.note)
                if key in active:
                    pending = active[key]
                    start_tick, vel = pending.popleft()

                    if not pending:
                        del active[key]

                    dur_ticks = tick - start_tick

                    start_sec = tick_to_seconds(
                        start_tick, tempo_timeline, tpb
                    )
                    end_sec = tick_to_seconds(
                        tick, tempo_timeline, tpb
                    )

                    dur_sec = end_sec - start_sec

                    if dur_ticks == 0:
                        extraction_errors.append(
                            f"zero_duration_note: track={track_index} "
                            f"channel={msg.channel + 1} "
                            f"pitch={msg.note} tick={tick}"
                        )
                    bar = measure_map.tick_to_bar(start_tick)
                    raw_notes.append((
                        msg.channel,
                        msg.note,
                        vel,
                        start_tick,
                        dur_ticks,
                        start_sec,
                        dur_sec,
                        bar,
                    ))

                else:
                    extraction_errors.append(
                        f"unmatched_note_off: track={track_index} "
                        f"channel={msg.channel + 1} "
                        f"pitch={msg.note} tick={tick}"
                    )

        # Do not manufacture note endings at end-of-track.
        for (channel, pitch), pending in sorted(active.items()):
            for start_tick, _velocity in pending:
                extraction_errors.append(
                    f"unmatched_note_on: track={track_index} "
                    f"channel={channel + 1} "
                    f"pitch={pitch} tick={start_tick}"
                )

    # Sort notes by start_sec for fast binary-search slicing in the 3D viewport
    raw_notes.sort(key=lambda n: (n[3], n[0], n[1]))

    # Channel statistics must follow note onset chronology,
    # not note termination or source-track collection order.
    for note in raw_notes:
        channel, pitch, velocity = note[:3]

        ch_pitches.setdefault(channel, []).append(pitch)
        ch_velocities.setdefault(channel, []).append(velocity)
        all_velocities.append(velocity)
    notes_arr = np.array(raw_notes, dtype=NOTE_DTYPE) if raw_notes else np.zeros(0, dtype=NOTE_DTYPE)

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

    total_notes = len(raw_notes)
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
