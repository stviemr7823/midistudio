"""Read-only, time-synchronized piano-roll visualization."""

from __future__ import annotations

import numpy as np

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from midi_studio.ui.measure_geometry import (
    build_measure_geometry,
)


CHANNEL_COLORS = (
    "#75c9dc", "#d4ba76", "#9ec28b", "#bc9ed9",
    "#e39b87", "#82a9df", "#c6d18b", "#d799bd",
    "#80c5b2", "#a5a5a5", "#dda76e", "#92bad4",
    "#b9a7e4", "#9dbb74", "#d3b5a1", "#73b9ac",
)


def fitted_pitch_range(pitches):
    """Stable document-wide pitch range with modest padding."""
    if len(pitches) == 0:
        return 48, 84

    lo = max(0, int(np.min(pitches)) - 2)
    hi = min(127, int(np.max(pitches)) + 2)

    if hi - lo < 24:
        center = (lo + hi) // 2
        lo = max(0, center - 12)
        hi = min(127, lo + 24)
        lo = max(0, hi - 24)

    return lo, hi


class PitchViewport(QWidget):
    """Independent 2D viewport; no OpenGL dependency."""

    WINDOW_BACK_SEC = 2.0
    WINDOW_AHEAD_SEC = 10.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 260)

        self._doc = None
        self._playhead = 0.0

        self._visible = [True] * 16
        self._muted = [False] * 16
        self._solo = [False] * 16

        self._measure_geometry = build_measure_geometry(None)

        self._notes = None
        self._starts = np.empty(0, dtype=np.float64)
        self._ends = np.empty(0, dtype=np.float64)
        self._max_duration = 0.0

        self._pitch_lo = 48
        self._pitch_hi = 84

    def set_document(self, doc):
        self._doc = doc
        self._playhead = 0.0
        self._measure_geometry = build_measure_geometry(doc)

        self._notes = None
        self._starts = np.empty(0, dtype=np.float64)
        self._ends = np.empty(0, dtype=np.float64)
        self._max_duration = 0.0
        self._pitch_lo, self._pitch_hi = 48, 84

        if doc is not None and len(doc.notes):
            percussion = {9}
            percussion.update(
                ch for ch, summary in doc.channels.items()
                if summary.is_percussion
            )

            notes = doc.notes[
                ~np.isin(doc.notes["channel"], list(percussion))
                & (doc.notes["duration_ticks"] > 0)
            ]

            if len(notes):
                order = np.argsort(
                    notes["start_sec"], kind="stable"
                )
                self._notes = notes[order]

                self._starts = self._notes[
                    "start_sec"
                ].astype(np.float64)

                durations = self._notes[
                    "duration_sec"
                ].astype(np.float64)

                self._ends = self._starts + durations
                self._max_duration = float(np.max(durations))

                self._pitch_lo, self._pitch_hi = (
                    fitted_pitch_range(self._notes["pitch"])
                )

        self.update()

    def set_playhead(self, sec, playing=False):
        self._playhead = max(0.0, float(sec))
        self.update()

    def set_channel_mix(self, visible, muted, solo):
        self._visible = list(visible[:16])
        self._muted = list(muted[:16])
        self._solo = list(solo[:16])
        self.update()

    def set_diagnostics(self, diagnostics):
        # Diagnostics remain available in the original view
        # and Problems panel. Do not obscure channel colors.
        pass

    def _note_opacity(self, silenced):
        return 65 if silenced else 235

    def _note_opacity_for(self, note, silenced):
        return self._note_opacity(silenced)

    def _note_height_for(self, note, row_height):
        margin = min(0.8, row_height * 0.12)
        return max(1.0, row_height - 2 * margin)

    def _footer_height(self):
        return 28.0

    def _paint_overlay(
        self, painter, x, y, row_height, lo, hi
    ):
        """Optional overlay inside the clipped pitch plot."""
        pass

    def paintEvent(self, event):
        painter = QPainter(self)

        try:
            self._paint(painter)
        finally:
            painter.end()

    def _paint(self, painter):
        painter.fillRect(self.rect(), QColor("#14171b"))

        left = 43.0
        right = float(self.width()) - 8.0
        top = 26.0
        bottom = float(self.height()) - self._footer_height()

        width = right - left
        height = bottom - top

        if width <= 0 or height <= 0:
            return

        if self._doc is None:
            painter.setPen(QColor("#a5afbb"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Load a MIDI file",
            )
            return

        if self._notes is None:
            painter.setPen(QColor("#a5afbb"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "No pitched note activity",
            )
            return

        lo = self._playhead - self.WINDOW_BACK_SEC
        hi = self._playhead + self.WINDOW_AHEAD_SEC

        scale = width / (hi - lo)
        rows = self._pitch_hi - self._pitch_lo + 1
        row_height = height / rows

        def x(sec):
            return left + (sec - lo) * scale

        def y(pitch):
            return top + (
                self._pitch_hi - pitch
            ) * row_height

        plot = QRectF(left, top, width, height)

        # Chromatic rows and octave reference labels.
        for pitch in range(
            self._pitch_lo, self._pitch_hi + 1
        ):
            yy = y(pitch)

            dark_key = pitch % 12 in (1, 3, 6, 8, 10)
            background = (
                "#171d24" if dark_key else "#20262d"
            )

            painter.fillRect(
                QRectF(left, yy, width, row_height),
                QColor(background),
            )

            if pitch % 12 == 0:
                center = yy + row_height / 2

                painter.setPen(QPen(QColor("#485460"), 1))
                painter.drawLine(
                    QPointF(left, center),
                    QPointF(right, center),
                )

                painter.setPen(QColor("#aeb9c5"))
                painter.drawText(
                    QRectF(3, center - 8, left - 8, 16),
                    Qt.AlignmentFlag.AlignRight
                    | Qt.AlignmentFlag.AlignVCenter,
                    f"C{pitch // 12 - 1}",
                )

        # Authoritative measure boundaries.
        geometry = self._measure_geometry
        last_label_x = -1000.0

        for i in geometry.marker_range(lo, hi):
            xx = x(float(geometry.starts[i]))

            painter.setPen(QPen(QColor("#46515e"), 1))
            painter.drawLine(
                QPointF(xx, top),
                QPointF(xx, bottom),
            )

            if xx - last_label_x >= 30:
                painter.setPen(QColor("#b0bac6"))
                painter.drawText(
                    QPointF(xx + 4, top - 8),
                    str(int(geometry.indices[i]) + 1),
                )
                last_label_x = xx

        # Candidate selection includes sustained notes
        # whose onsets precede the visible window.
        first = int(np.searchsorted(
            self._starts,
            lo - self._max_duration,
            side="left",
        ))

        last = int(np.searchsorted(
            self._starts, hi, side="left"
        ))

        any_solo = any(self._solo)

        painter.save()
        painter.setClipRect(plot)

        for i in range(first, last):
            start = float(self._starts[i])
            end = float(self._ends[i])

            if end <= lo:
                continue

            note = self._notes[i]
            ch = int(note["channel"])

            if not self._visible[ch]:
                continue

            silenced = (
                not self._solo[ch]
                if any_solo
                else self._muted[ch]
            )

            pitch = int(note["pitch"])

            x0 = x(max(lo, start))
            x1 = x(min(hi, end))

            color = QColor(CHANNEL_COLORS[ch])
            color.setAlpha(self._note_opacity_for(note, silenced))

            note_height = self._note_height_for(note, row_height)

            rect = QRectF(
                x0,
                y(pitch) + (row_height - note_height) / 2,
                max(1.0, x1 - x0),
                note_height,
            )

            painter.fillRect(rect, color)

            if (
                not silenced
                and start <= self._playhead < end
            ):
                painter.setPen(
                    QPen(QColor("#e8e4d6"), 0.8)
                )
                painter.drawRect(rect)

        self._paint_overlay(
            painter, x, y, row_height, lo, hi
        )

        painter.restore()

        # Fixed playhead, independent of playback state.
        cursor = x(self._playhead)

        painter.setPen(QPen(QColor("#efdca7"), 1.5))
        painter.drawLine(
            QPointF(cursor, top - 3),
            QPointF(cursor, bottom),
        )

        # Compact channel legend.
        legend_x = left
        legend_y = bottom + 14

        for ch in sorted(self._doc.channels):
            summary = self._doc.channels[ch]

            if (
                ch == 9
                or summary.is_percussion
                or not self._visible[ch]
            ):
                continue

            if legend_x + 44 > right:
                break

            color = QColor(CHANNEL_COLORS[ch])
            silenced = (
                not self._solo[ch]
                if any_solo
                else self._muted[ch]
            )

            if silenced:
                color.setAlpha(65)

            painter.fillRect(
                QRectF(legend_x, legend_y - 7, 7, 7),
                color,
            )

            painter.setPen(QColor("#aeb9c5"))
            painter.drawText(
                QPointF(legend_x + 11, legend_y),
                str(ch + 1),
            )

            legend_x += 38
