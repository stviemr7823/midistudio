"""Tier 1 deterministic symbolic playability and spacing checks."""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

import numpy as np

from midi_studio.engine.diagnostics import Diagnostic, coalesce_diagnostics
from midi_studio.engine.gm_spec import midi_note_name
from midi_studio.engine.instrument_profiles import InstrumentProfile, InstrumentRegistry
from midi_studio.models import MidiDocument


def _can_bow_double_stop(pitches: list[int], profile: InstrumentProfile) -> bool:
    """Check whether 2 simultaneous pitches are plausible on a bowed string instrument."""
    if len(pitches) != 2:
        return True
    lo, hi = sorted(pitches)
    if profile.max_hand_span is not None and (hi - lo) > profile.max_hand_span:
        # Allow if the lower note is an open string
        if lo not in profile.open_strings:
            return False

    strings = sorted(profile.open_strings)
    if len(strings) < 2:
        return profile.max_hand_span is None or (hi - lo) <= profile.max_hand_span

    # Check if lo and hi can sit on the same string or adjacent strings
    for idx, s_open in enumerate(strings):
        if lo >= s_open:
            # Same string or adjacent string up
            max_upper = strings[idx + 1] + 24 if idx + 1 < len(strings) else s_open + 24
            if hi <= max_upper:
                return True
    return False


def _simultaneous_groups(notes_slice: np.ndarray) -> list[list[np.void]]:
    """Group sorted notes into overlapping/simultaneous clusters."""
    if len(notes_slice) == 0:
        return []
    groups: list[list[np.void]] = []
    current: list[np.void] = [notes_slice[0]]
    current_end = float(notes_slice[0]["start_sec"]) + float(notes_slice[0]["duration_sec"])

    for row in notes_slice[1:]:
        s = float(row["start_sec"])
        e = s + float(row["duration_sec"])
        if s < current_end - 1e-4:
            current.append(row)
            current_end = max(current_end, e)
        else:
            groups.append(current)
            current = [row]
            current_end = e

    groups.append(current)
    return groups


def _check_channel(
    ch: int,
    ch_notes: np.ndarray,
    profile: InstrumentProfile,
) -> list[Diagnostic]:
    findings: list[Diagnostic] = []
    lo_hard, hi_hard = profile.range_hard
    lo_comf, hi_comf = profile.range_comfort

    # 1. Hard range + per-note comfort tracking
    out_of_comfort_by_bar: dict[int, list[int]] = defaultdict(list)
    notes_by_bar: dict[int, int] = defaultdict(int)

    for row in ch_notes:
        pitch = int(row["pitch"])
        bar_1 = int(row["bar"]) + 1
        t_sec = float(row["start_sec"])
        notes_by_bar[bar_1] += 1

        if pitch < lo_hard or pitch > hi_hard:
            findings.append(
                Diagnostic(
                    rule_id="hard_range",
                    tier="symbolic",
                    severity="error",
                    channel=ch,
                    bar_start=bar_1,
                    bar_end=bar_1,
                    time_sec=t_sec,
                    summary=(
                        f"{profile.label}: {midi_note_name(pitch)} (MIDI {pitch}) outside hard range "
                        f"{midi_note_name(lo_hard)}–{midi_note_name(hi_hard)}"
                    ),
                )
            )

        if pitch < lo_comf or pitch > hi_comf:
            out_of_comfort_by_bar[bar_1].append(pitch)

    # 2. Extreme tessitura (>40% of notes in a 4-bar window outside comfort range)
    if notes_by_bar:
        max_bar = max(notes_by_bar)
        for start_b in range(1, max_bar + 1, 4):
            end_b = min(max_bar, start_b + 3)
            total_in_win = sum(notes_by_bar.get(b, 0) for b in range(start_b, end_b + 1))
            if total_in_win < 4:
                continue
            outside_in_win = sum(len(out_of_comfort_by_bar.get(b, ())) for b in range(start_b, end_b + 1))
            if (outside_in_win / total_in_win) > 0.40:
                pct = round((outside_in_win / total_in_win) * 100)
                first_row = ch_notes[(ch_notes["bar"] + 1 >= start_b) & (ch_notes["bar"] + 1 <= end_b)]
                t_sec = float(first_row["start_sec"][0]) if len(first_row) else 0.0
                findings.append(
                    Diagnostic(
                        rule_id="extreme_tessitura",
                        tier="symbolic",
                        severity="warning",
                        channel=ch,
                        bar_start=start_b,
                        bar_end=end_b,
                        time_sec=t_sec,
                        summary=(
                            f"{profile.label}: {pct}% of notes outside comfort tessitura "
                            f"{midi_note_name(lo_comf)}–{midi_note_name(hi_comf)}"
                        ),
                    )
                )

    # 3. Polyphony / string / monophonic rules
    sorted_notes = np.sort(ch_notes, order=["start_sec", "pitch"])
    if profile.polyphony_mode == "monophonic":
        seen_overlaps: set[tuple[int, int, int, int]] = set()
        for i in range(len(sorted_notes) - 1):
            a = sorted_notes[i]
            b = sorted_notes[i + 1]
            a_end = float(a["start_sec"]) + float(a["duration_sec"])
            b_start = float(b["start_sec"])
            overlap = a_end - b_start
            if overlap > 0.06:
                bar_1 = int(b["bar"]) + 1
                a_pitch = int(a["pitch"])
                b_pitch = int(b["pitch"])
                dedup_key = (bar_1, int(round(b_start * 1000.0)), a_pitch, b_pitch)
                if dedup_key in seen_overlaps:
                    continue
                seen_overlaps.add(dedup_key)

                b_dur = float(b["duration_sec"])
                overlap_ms = overlap * 1000.0
                b_dur_ms = b_dur * 1000.0
                findings.append(
                    Diagnostic(
                        rule_id="monophonic_overlap",
                        tier="symbolic",
                        severity="warning",
                        channel=ch,
                        bar_start=bar_1,
                        bar_end=bar_1,
                        time_sec=b_start,
                        summary=(
                            f"{profile.label}: note dur {b_dur:.2f}s ({b_dur_ms:.0f} ms), "
                            f"overlap {overlap:.2f}s ({overlap_ms:.0f} ms) "
                            f"[{midi_note_name(a_pitch)} / {midi_note_name(b_pitch)}]"
                        ),
                    )
                )

        # Breath limit across uninterrupted chain
        if profile.max_breath_sec is not None:
            min_rest = profile.min_rest_sec if profile.min_rest_sec is not None else 0.12
            chain_start_sec = float(sorted_notes[0]["start_sec"])
            chain_start_bar = int(sorted_notes[0]["bar"]) + 1
            chain_end_sec = float(sorted_notes[0]["start_sec"]) + float(sorted_notes[0]["duration_sec"])
            chain_end_bar = chain_start_bar

            for row in sorted_notes[1:]:
                s = float(row["start_sec"])
                e = s + float(row["duration_sec"])
                b_num = int(row["bar"]) + 1
                gap = s - chain_end_sec
                if gap >= min_rest:
                    phrase_len = chain_end_sec - chain_start_sec
                    if phrase_len > profile.max_breath_sec:
                        findings.append(
                            Diagnostic(
                                rule_id="breath_limit",
                                tier="symbolic",
                                severity="warning",
                                channel=ch,
                                bar_start=chain_start_bar,
                                bar_end=chain_end_bar,
                                time_sec=chain_start_sec,
                                summary=(
                                    f"{profile.label}: {phrase_len:.1f}s phrase exceeds "
                                    f"{profile.max_breath_sec:.1f}s breath limit"
                                ),
                            )
                        )
                    chain_start_sec = s
                    chain_start_bar = b_num
                    chain_end_sec = e
                    chain_end_bar = b_num
                else:
                    chain_end_sec = max(chain_end_sec, e)
                    chain_end_bar = max(chain_end_bar, b_num)

            tail_len = chain_end_sec - chain_start_sec
            if tail_len > profile.max_breath_sec:
                findings.append(
                    Diagnostic(
                        rule_id="breath_limit",
                        tier="symbolic",
                        severity="warning",
                        channel=ch,
                        bar_start=chain_start_bar,
                        bar_end=chain_end_bar,
                        time_sec=chain_start_sec,
                        summary=(
                            f"{profile.label}: {tail_len:.1f}s phrase exceeds "
                            f"{profile.max_breath_sec:.1f}s breath limit"
                        ),
                    )
                )


    elif profile.polyphony_mode == "bowed_string":
        groups = _simultaneous_groups(sorted_notes)
        multi_groups = [g for g in groups if len(g) >= 2]
        multi_bars = {int(g[0]["bar"]) + 1 for g in multi_groups}
        likely_section = (
                                 len(multi_groups) >= 3 and len(multi_bars) >= 2
                         ) or (
                                 len(groups) > 0 and (len(multi_groups) / len(groups)) >= 0.25 and len(
                             multi_groups) >= 2
                         )

        for grp in multi_groups:
            pitches = [int(r["pitch"]) for r in grp]
            bar_1 = int(grp[0]["bar"]) + 1
            t_sec = float(grp[0]["start_sec"])
            names = ", ".join(midi_note_name(p) for p in sorted(pitches))

            if len(grp) > 4:
                sev = "info" if likely_section else "error"
                suffix = " (likely section/divisi voicing)" if likely_section else " unplayable on bowed string"
                findings.append(
                    Diagnostic(
                        rule_id="string_chord",
                        tier="symbolic",
                        severity=sev,
                        channel=ch,
                        bar_start=bar_1,
                        bar_end=bar_1,
                        time_sec=t_sec,
                        summary=f"{profile.label}: {len(grp)}-note chord ({names}) —{suffix}",
                    )
                )
            elif len(grp) in (3, 4):
                note_tag = "section/divisi or rolled bowing" if likely_section else "rolled/divisi bowing"
                findings.append(
                    Diagnostic(
                        rule_id="string_chord",
                        tier="symbolic",
                        severity="info",
                        channel=ch,
                        bar_start=bar_1,
                        bar_end=bar_1,
                        time_sec=t_sec,
                        summary=f"{profile.label}: {len(grp)}-note chord ({names}) — requires {note_tag}",
                    )
                )

            elif not _can_bow_double_stop(pitches, profile):
                sev = "info" if likely_section else "error"
                msg = (
                    f"{profile.label}: double-stop ({names}) spans beyond solo reach "
                    f"(verify section/divisi split)"
                    if likely_section
                    else f"{profile.label}: double-stop ({names}) exceeds string/hand reach"
                )
                findings.append(
                    Diagnostic(
                        rule_id="bowed_double_stop",
                        tier="symbolic",
                        severity=sev,
                        channel=ch,
                        bar_start=bar_1,
                        bar_end=bar_1,
                        time_sec=t_sec,
                        summary=msg,
                    )
                )

    return findings


def _check_low_interval_mud(notes: np.ndarray) -> list[Diagnostic]:
    """Global check: simultaneous notes below MIDI 48 (C3) separated by 1–4 semitones."""
    if len(notes) < 2:
        return []
    low = notes[notes["pitch"] < 48]
    if len(low) < 2:
        return []

    ordered = np.sort(low, order=["start_sec", "pitch"])
    findings: list[Diagnostic] = []
    n = len(ordered)

    for i in range(n):
        a = ordered[i]
        a_start = float(a["start_sec"])
        a_end = a_start + float(a["duration_sec"])
        a_pitch = int(a["pitch"])

        for j in range(i + 1, n):
            b = ordered[j]
            b_start = float(b["start_sec"])
            if b_start >= a_end - 1e-4:
                break
            b_end = b_start + float(b["duration_sec"])
            if min(a_end, b_end) - max(a_start, b_start) > 0.02:
                interval = abs(int(b["pitch"]) - a_pitch)
                if 1 <= interval <= 4:
                    bar_1 = int(min(a["bar"], b["bar"])) + 1
                    findings.append(
                        Diagnostic(
                            rule_id="low_interval_mud",
                            tier="symbolic",
                            severity="info",
                            channel=-1,
                            bar_start=bar_1,
                            bar_end=bar_1,
                            time_sec=max(a_start, b_start),
                            summary=(
                                f"Low register ({midi_note_name(a_pitch)} & {midi_note_name(int(b['pitch']))}) "
                                f"interval of {interval} semitones may sound muddy"
                            ),
                        )
                    )
    return findings


def run_playability(
    doc: MidiDocument,
    registry: InstrumentRegistry,
    channel_overrides: Optional[dict[int, str]] = None,
) -> list[Diagnostic]:
    """Run Tier 1 symbolic playability checks on a MidiDocument and coalesce results."""
    overrides = channel_overrides or {}
    raw_findings: list[Diagnostic] = []

    if len(doc.notes) > 0:
        for ch, summary in sorted(doc.channels.items()):
            profile = registry.resolve_channel(summary, manual_override_id=overrides.get(ch))
            if profile is None:
                continue
            ch_notes = doc.notes[doc.notes["channel"] == ch]
            if len(ch_notes) > 0:
                raw_findings.extend(_check_channel(ch, ch_notes, profile))

        raw_findings.extend(_check_low_interval_mud(doc.notes))

    return coalesce_diagnostics(raw_findings)