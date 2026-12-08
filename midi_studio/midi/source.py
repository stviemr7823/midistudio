"""MIDI source extraction and chronological reconstruction."""

from __future__ import annotations

import bisect
from io import BytesIO
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import mido
import numpy as np

from midi_studio.midi.measure_map import (
    MeasureMap,
    build_measure_map,
)
from midi_studio.midi.models import (
    NOTE_DTYPE,
    KeySig,
    TempoPoint,
    TimeSig,
)

DEFAULT_TEMPO_US = 500_000
DEFAULT_TPB = 480


@dataclass(slots=True)
class MidiSource:
    """Extracted MIDI evidence, without musical measurements."""

    filepath: Path
    raw_midi: mido.MidiFile
    ticks_per_beat: int
    duration_seconds: float
    duration_bars: int
    tempo_map: list[TempoPoint]
    time_signatures: list[TimeSig]
    key_signatures: list[KeySig]
    measure_map: MeasureMap
    notes: np.ndarray
    channel_programs: dict[int, int]
    channel_banks: dict[int, int]
    errors: list[str]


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


def extract_midi(midi_path: str | Path) -> MidiSource:
    """Extract source evidence without musical measurement."""
    path = Path(midi_path)
    if not path.is_file():
        raise FileNotFoundError(f"MIDI file not found: {path}")

    return _extract_midi(mido.MidiFile(str(path)), path)


def extract_midi_bytes(data: bytes, *, name: str | Path = "composition.mid") -> MidiSource:
    """Extract an immutable MIDI byte snapshot without writing a temporary file."""
    return _extract_midi(mido.MidiFile(file=BytesIO(data)), Path(name))


def _extract_midi(mid: mido.MidiFile, path: Path) -> MidiSource:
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

    notes_arr = np.array(raw_notes, dtype=NOTE_DTYPE) if raw_notes else np.zeros(0, dtype=NOTE_DTYPE)

    return MidiSource(
        filepath=path,
        raw_midi=mid,
        ticks_per_beat=tpb,
        duration_seconds=duration_seconds,
        duration_bars=duration_bars,
        tempo_map=tempo_timeline,
        time_signatures=time_sigs,
        key_signatures=key_sigs,
        measure_map=measure_map,
        notes=notes_arr,
        channel_programs=ch_program,
        channel_banks=ch_bank,
        errors=extraction_errors,
    )
