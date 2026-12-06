"""Read-only tick-based rhythm viewport; independent of report preparation."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from midi_studio.midi.source import seconds_to_tick
from midi_studio.ui.rhythm_geometry import RhythmGeometry, build_rhythm_geometry
from midi_studio.ui.rhythm_grid import RhythmGrid
from midi_studio.ui.viewport_pitch import CHANNEL_COLORS


class RhythmViewport(QWidget):
    """Stationary channel labels and a centered, tick-relative plot."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 260)
        self._doc = None
        self._geometry = RhythmGeometry(())
        self._grid = None
        self._playhead = 0.0
        self._visible = [True] * 16
        self._muted = [False] * 16
        self._solo = [False] * 16
        self._window_beats = 16.0  # quarter-note units, not inferred meter beats

    def set_document(self, doc):
        geometry = build_rhythm_geometry(doc.notes) if doc is not None else RhythmGeometry(())
        grid = RhythmGrid(doc.measure_map) if doc is not None and doc.measure_map is not None else None
        self._doc = doc
        self._geometry = geometry
        self._grid = grid
        self._playhead = 0.0
        self.update()

    def set_playhead(self, sec, playing=False):
        self._playhead = max(0.0, float(sec))
        self.update()

    def set_channel_mix(self, visible, muted, solo):
        flags = tuple(list(x)[:16] for x in (visible, muted, solo))
        if any(len(x) != 16 for x in flags):
            raise ValueError('Expected sixteen channel flags')
        self._visible, self._muted, self._solo = flags
        self.update()

    def set_diagnostics(self, diagnostics):
        pass

    def _center_tick(self):
        if self._doc is None:
            return 0
        return seconds_to_tick(self._playhead, self._doc.tempo_map,
                               self._doc.ticks_per_beat)

    def _window(self):
        center = self._center_tick()
        half = self._window_beats * self._doc.ticks_per_beat / 2
        return center - half, center + half

    def _lane_name(self, channel):
        summary = self._doc.channels.get(channel)
        name = summary.display_name if summary is not None else ('Percussion' if channel == 9 else 'Unknown instrument')
        return f'{channel + 1:02d}  {name}'

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            self._paint(painter)
        finally:
            painter.end()

    def _paint(self, painter):
        painter.fillRect(self.rect(), QColor('#14171b'))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lanes = self._geometry.visible_lanes(self._visible)
        if self._doc is None or not lanes:
            painter.setPen(QColor('#a5afbb'))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             'Load a MIDI file' if self._doc is None else 'No visible rhythmic activity')
            return
        left = min(180.0, self.width() * .32)
        right = self.width() - 8.0
        top = 38.0
        bottom = self.height() - 8.0
        width, height = right - left, bottom - top
        if width <= 0 or height <= 0 or self._doc.ticks_per_beat <= 0:
            return
        lo, hi = self._window()
        scale = width / (hi - lo)
        x = lambda tick: left + (float(tick) - lo) * scale
        row = min(42.0, height / len(lanes))
        plot_bottom = top + row * len(lanes)
        metrics = painter.fontMetrics()
        for i, lane in enumerate(lanes):
            y = top + i * row
            painter.fillRect(QRectF(0, y, right, row), QColor('#20262d' if i % 2 == 0 else '#171d24'))
            painter.setPen(QColor(CHANNEL_COLORS[lane.channel]))
            label = metrics.elidedText(self._lane_name(lane.channel), Qt.TextElideMode.ElideRight, int(left - 12))
            painter.drawText(QRectF(6, y, left - 12, row), Qt.AlignmentFlag.AlignVCenter, label)
            painter.setPen(QColor('#30343b'))
            painter.drawLine(QPointF(0, y + row), QPointF(right, y + row))
        painter.save()
        painter.setClipRect(QRectF(left, 0, width, plot_bottom))
        if self._grid is not None:
            lines = self._grid.visible_lines(lo, hi, subdivisions=scale * self._doc.ticks_per_beat >= 34)
            last_measure = last_beat = -1e9
            for line in lines:
                xx = x(line.tick)
                color = {'measure':'#89919a', 'beat':'#505b66', 'subdivision':'#303942'}[line.kind]
                painter.setPen(QPen(QColor(color), 1.4 if line.kind == 'measure' else 0.8))
                painter.drawLine(QPointF(xx, top), QPointF(xx, plot_bottom))
                if line.kind == 'measure' and line.measure_number is not None and xx - last_measure >= 34:
                    painter.setPen(QColor('#e0e4ea'))
                    painter.drawText(QPointF(xx + 3, 14), str(line.measure_number))
                    last_measure = xx
                if line.beat_number is not None and xx - last_beat >= 17:
                    painter.setPen(QColor('#aeb9c5'))
                    painter.drawText(QPointF(xx + 3, 30), str(line.beat_number))
                    last_beat = xx
        solo_active = any(self._solo)
        for i, lane in enumerate(lanes):
            ch = lane.channel
            color = QColor(CHANNEL_COLORS[ch])
            if self._muted[ch] or (solo_active and not self._solo[ch]):
                color.setAlpha(75)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            mark_h = min(12.0, row * .58)
            mark_w = min(7.0, max(3.0, scale * self._doc.ticks_per_beat / 5))
            y = top + (i + .5) * row - mark_h / 2
            for tick in lane.visible_ticks(lo, hi):
                painter.drawRoundedRect(QRectF(x(tick) - mark_w / 2, y, mark_w, mark_h), 2, 2)
        painter.setPen(QPen(QColor('#eeeeee'), 1.5))
        center = (left + right) / 2
        painter.drawLine(QPointF(center, top), QPointF(center, plot_bottom))
        painter.restore()
        painter.setPen(QColor('#737985'))
        painter.drawLine(QPointF(left, 0), QPointF(left, plot_bottom))
