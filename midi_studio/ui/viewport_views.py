"""Pluggable view descriptors and registry for the 3D sequence viewport."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

from midi_studio.models import MidiDocument
from midi_studio.ui.melodic_geometry import (
    extract_qualified_segments,
    visible_segments,
)
from midi_studio.ui.pitch_geometry import (
    REFERENCE_OCTAVE_NOTES,
    pitch_bar_transform,
    pitch_to_y,
)


@dataclass(frozen=True, slots=True)
class ViewportRenderContext:
    """Read-only frame state passed from SequenceViewport3D to active view plugins."""

    doc: Optional[MidiDocument]
    playhead_sec: float
    time_scale: float
    lane_spacing: float
    max_bar_height: float
    x_min: float
    x_max: float
    z_half: float
    visible: tuple[bool, ...]
    muted: tuple[bool, ...]
    solo: tuple[bool, ...]


@dataclass(frozen=True, slots=True)
class ViewportViewPlugin:
    mode_id: str
    label: str
    build_note_geometry: Callable[
        [ViewportRenderContext, np.ndarray, int, float, float, float, bool],
        tuple[float, float],
    ]
    append_overlay_lines: Callable[
        [ViewportRenderContext, list[float]],
        None,
    ]


def _velocity_bars_geometry(
    ctx: ViewportRenderContext,
    _note: np.ndarray,
    _ch: int,
    vel: float,
    _dur_s: float,
    _x_center: float,
    silenced: bool,
) -> tuple[float, float]:
    height = max(0.08, (vel / 127.0) * ctx.max_bar_height)
    if silenced:
        height *= 0.25
    return 0.0, height


def _pitch_contour_geometry(
    _ctx: ViewportRenderContext,
    note: np.ndarray,
    ch: int,
    vel: float,
    _dur_s: float,
    _x_center: float,
    silenced: bool,
) -> tuple[float, float]:
    t = pitch_bar_transform(int(note["pitch"]), vel)
    height = t.thickness
    if ch == 9:
        height *= 0.65
    if silenced:
        height *= 0.25
    return t.y_base, max(0.06, height)


def _no_overlay_lines(
    _ctx: ViewportRenderContext,
    _verts: list[float],
) -> None:
    return


def _pitch_contour_lines(
    ctx: ViewportRenderContext,
    verts: list[float],
) -> None:
    for midi_note, _label in REFERENCE_OCTAVE_NOTES:
        y = pitch_to_y(midi_note)
        is_middle_c = midi_note == 60
        col = (0.35, 0.55, 0.75, 0.35) if is_middle_c else (0.22, 0.30, 0.42, 0.18)
        verts.extend([
            ctx.x_min, y, -ctx.z_half, *col,
            ctx.x_max, y, -ctx.z_half, *col,
        ])


def _melodic_runs_lines(
    ctx: ViewportRenderContext,
    verts: list[float],
) -> None:
    if ctx.doc is None or len(ctx.doc.notes) == 0:
        return

    any_solo = any(ctx.solo)
    notes = ctx.doc.notes

    for ch, summary in sorted(ctx.doc.channels.items()):
        if not (0 <= ch < 16) or not ctx.visible[ch] or summary.is_percussion:
            continue
        silenced = (not ctx.solo[ch]) if any_solo else ctx.muted[ch]
        ch_notes = notes[notes["channel"] == ch]
        segs = extract_qualified_segments(ch_notes, is_percussion=summary.is_percussion)
        shown = visible_segments(
            segs,
            playhead_sec=ctx.playhead_sec,
            window_back_sec=2.0,
            window_ahead_sec=10.0,
        )
        if not shown:
            continue

        z = (ch - 7.5) * ctx.lane_spacing
        y = 0.65 if not silenced else 0.25
        col = (0.35, 0.85, 0.95, 0.35) if silenced else (0.35, 0.92, 0.85, 0.88)

        for seg in shown:
            x0 = (seg.start_sec_a - ctx.playhead_sec) * ctx.time_scale
            x1 = (seg.start_sec_b - ctx.playhead_sec) * ctx.time_scale
            if x1 < ctx.x_min or x0 > ctx.x_max:
                continue
            clamped_x0 = max(ctx.x_min, x0)
            clamped_x1 = min(ctx.x_max, x1)
            verts.extend([
                clamped_x0, y, z, *col,
                clamped_x1, y, z, *col,
            ])


VIEW_PLUGINS: tuple[ViewportViewPlugin, ...] = (
    ViewportViewPlugin(
        mode_id="velocity_bars",
        label="Velocity Bars",
        build_note_geometry=_velocity_bars_geometry,
        append_overlay_lines=_no_overlay_lines,
    ),
    ViewportViewPlugin(
        mode_id="pitch_contour",
        label="Pitch Contour",
        build_note_geometry=_pitch_contour_geometry,
        append_overlay_lines=_pitch_contour_lines,
    ),
    ViewportViewPlugin(
        mode_id="melodic_runs",
        label="Melodic Runs",
        build_note_geometry=_velocity_bars_geometry,
        append_overlay_lines=_melodic_runs_lines,
    ),
)

VIEW_PLUGINS_BY_ID: dict[str, ViewportViewPlugin] = {
    plugin.mode_id: plugin for plugin in VIEW_PLUGINS
}


def view_mode_labels() -> list[str]:
    return [plugin.label for plugin in VIEW_PLUGINS]


def resolve_view_plugin(mode_or_id: str) -> ViewportViewPlugin:
    if mode_or_id in VIEW_PLUGINS_BY_ID:
        return VIEW_PLUGINS_BY_ID[mode_or_id]
    for plugin in VIEW_PLUGINS:
        if plugin.label == mode_or_id:
            return plugin
    return VIEW_PLUGINS[0]