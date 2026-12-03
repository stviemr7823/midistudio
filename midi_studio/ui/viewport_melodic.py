"""Qualified melodic transitions on a shared pitch coordinate system."""

from __future__ import annotations

from bisect import bisect_left, bisect_right

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QPainter, QPen

from midi_studio.ui.melodic_geometry import (
    extract_qualified_segments,
)

from midi_studio.ui.viewport_pitch import (
    CHANNEL_COLORS,
    PitchViewport,
)


class MelodicViewport(PitchViewport):
    """Read-only visualization of qualified pitch transitions.

    Transitions are calculated once per document. Playback
    selects only segments intersecting the visible window.

    Connections do not imply independent voice identity,
    phrase structure, or thematic relationships.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._segments = {}
        self._segment_starts = {}
        self._segment_ends = {}

    def set_document(self, doc):
        super().set_document(doc)

        self._segments.clear()
        self._segment_starts.clear()
        self._segment_ends.clear()

        if doc is not None and len(doc.notes):
            for ch, summary in sorted(doc.channels.items()):
                if not 0 <= ch < 16:
                    continue

                if ch == 9 or summary.is_percussion:
                    continue

                notes = doc.notes[
                    doc.notes["channel"] == ch
                ]

                segments = tuple(sorted(
                    extract_qualified_segments(
                        notes,
                        is_percussion=False,
                    ),
                    key=lambda seg: seg.start_sec_a,
                ))

                if not segments:
                    continue

                self._segments[ch] = segments

                self._segment_starts[ch] = tuple(
                    seg.start_sec_a for seg in segments
                )

                self._segment_ends[ch] = tuple(
                    seg.start_sec_b for seg in segments
                )

        self.update()

    def _note_opacity(self, silenced):
        # Keep ordinary note events visible as context,
        # without competing with melodic connections.
        return 30 if silenced else 85

    def _visible_segments(self, ch, lo, hi):
        segments = self._segments.get(ch, ())

        if not segments or hi < lo:
            return ()

        starts = self._segment_starts[ch]
        ends = self._segment_ends[ch]

        first = bisect_left(ends, lo)
        last = bisect_right(starts, hi)

        return segments[first:last]

    def _paint_overlay(
        self, painter, x, y, row_height, lo, hi
    ):
        any_solo = any(self._solo)

        painter.save()

        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing, True
        )

        try:
            for ch in sorted(self._segments):
                if not self._visible[ch]:
                    continue

                silenced = (
                    not self._solo[ch]
                    if any_solo
                    else self._muted[ch]
                )

                color = QColor(CHANNEL_COLORS[ch])
                color.setAlpha(55 if silenced else 240)

                painter.setPen(
                    QPen(color, 1.0 if silenced else 1.8)
                )

                for seg in self._visible_segments(
                    ch, lo, hi
                ):
                    a = QPointF(
                        x(seg.start_sec_a),
                        y(seg.pitch_a) + row_height / 2,
                    )

                    b = QPointF(
                        x(seg.start_sec_b),
                        y(seg.pitch_b) + row_height / 2,
                    )

                    # The inherited plot clipping preserves
                    # the actual slope at viewport boundaries.
                    painter.drawLine(a, b)

                    radius = 1.4 if silenced else 2.2

                    if lo <= seg.start_sec_a <= hi:
                        painter.drawEllipse(
                            a, radius, radius
                        )

                    if lo <= seg.start_sec_b <= hi:
                        painter.drawEllipse(
                            b, radius, radius
                        )
        finally:
            painter.restore()
