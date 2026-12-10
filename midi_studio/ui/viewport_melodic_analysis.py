"""Projection-backed melodic viewport; no store or detector dependency."""
from __future__ import annotations
import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QPen
from midi_studio.ui.viewport_pitch import PitchViewport, fitted_pitch_range, CHANNEL_COLORS
from midi_studio.ui.measure_geometry import build_measure_geometry
from midi_studio.midi.source import tick_to_seconds

# Geometry retains the original source row index, not a legacy note match.
DISPLAY_DTYPE = np.dtype([('channel', 'u1'), ('pitch', 'u1'),
    ('source_index', 'i8'), ('classification', 'u1')])

class MelodicAnalysisViewport(PitchViewport):
    WINDOW_BACK_SEC = 6.0
    WINDOW_AHEAD_SEC = 6.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self._motivic_mode = False
        self._projection = None
        self._links = ()
        self._link_starts = np.empty(0)
        self._max_link_span = 0.0
        self._source_id = None
        self._analysis_id = None
        self.setToolTip('Strong: supported melodic; medium: possible; dim: other. '
                        'Lines show selected analytical links between positive notes; classifications are candidates, not established phrases.')

    def set_document(self, doc):
        # Never carry a projection across document adoption or refresh.
        self._doc = doc
        self._playhead = 0.0
        self._measure_geometry = build_measure_geometry(doc)
        self._source_id = self._analysis_id = None
        self.clear_projection()

    def clear_projection(self):
        self._links = ()
        self._link_starts = np.empty(0)
        self._max_link_span = 0.0
        self._projection = None
        self._notes = None
        self._starts = np.empty(0, dtype=np.float64)
        self._ends = np.empty(0, dtype=np.float64)
        self._max_duration = 0.0
        self._pitch_lo, self._pitch_hi = 48, 84
        self.update()

    def set_projection(self, projection, *, document, source_id, analysis_id):
        """Caller supplies identities from the current revision, not the result.

        Reject stale delivery; caller must also enforce revision/owner identity
        before calling. A successful empty projection differs from unavailable.
        """
        if (document is None or document is not self._doc or projection is None
                or projection.source_id != source_id
                or projection.analysis_id != analysis_id):
            return False
        # Build locally, then publish all geometry together.
        rows, starts, ends = [], [], []
        percussion = {9} | {ch for ch, summary in document.channels.items()
                            if summary.is_percussion}
        for i, note in enumerate(projection.notes):
            if note.channel in percussion:
                continue
            start = tick_to_seconds(note.start_tick, document.tempo_map, document.ticks_per_beat)
            end = tick_to_seconds(note.end_tick, document.tempo_map, document.ticks_per_beat)
            if not np.isfinite(start) or not np.isfinite(end) or end <= start:
                raise ValueError('Invalid projection time geometry')
            classification = {'supported_melodic': 2, 'possible_melodic': 1}.get(note.label, 0)
            rows.append((note.channel, note.pitch, i, classification))
            starts.append(start)
            ends.append(end)
        order = np.argsort(starts, kind='stable')
        notes = np.array(rows, dtype=DISPLAY_DTYPE)[order]
        starts = np.array(starts, dtype=np.float64)[order]
        ends = np.array(ends, dtype=np.float64)[order]
        for array in (notes, starts, ends):
            array.setflags(write=False)
        # Geometry is keyed by exact source identity, never proximity.
        endpoints = {projection.notes[int(n['source_index'])].note_id:
                     (float(starts[i]), int(n['pitch']), int(n['channel']), int(n['classification']))
                     for i, n in enumerate(notes)}
        links = []
        for link in projection.links:
            a, b = endpoints.get(link.from_id), endpoints.get(link.to_id)
            if a is None or b is None or min(a[3], b[3]) == 0:
                continue
            links.append((a[0], b[0], a[1], b[1], a[2], min(a[3], b[3])))
        links.sort()
        self._links = tuple(links)
        self._link_starts = np.array([l[0] for l in links], dtype=np.float64)
        self._link_starts.setflags(write=False)
        self._max_link_span = max((l[1]-l[0] for l in links), default=0.0)
        self._notes = notes if len(notes) else None
        self._starts, self._ends = starts, ends
        self._max_duration = float(np.max(ends-starts)) if len(notes) else 0.0
        self._pitch_lo, self._pitch_hi = fitted_pitch_range(notes['pitch'])
        self._projection = projection
        self._source_id, self._analysis_id = source_id, analysis_id
        self.update()
        return True

    def set_motivic_mode(self, enabled):
        self._motivic_mode = bool(enabled)
        self.setToolTip('Strong: stored supported motivic membership; dim: other notes. Not a thematic census.'
                        if enabled else 'Strong: supported melodic; medium: possible; dim: other. Lines show selected analytical links between positive notes.')
        self.update()

    def _paint_overlay(self, painter, x, y, row_height, lo, hi):
        if self._motivic_mode:
            return  # Selected melodic links are not motive membership.
        first = int(np.searchsorted(self._link_starts, lo-self._max_link_span))
        last = int(np.searchsorted(self._link_starts, hi, side='right'))
        any_solo = any(self._solo)
        for a, b, pa, pb, ch, confidence in self._links[first:last]:
            if b < lo or not self._visible[ch]:
                continue
            silenced = not self._solo[ch] if any_solo else self._muted[ch]
            color = QColor(CHANNEL_COLORS[ch])
            alpha = 200 if confidence == 2 else 115
            color.setAlpha(alpha // 4 if silenced else alpha)
            painter.setPen(QPen(color, 1.5 if confidence == 2 else 0.8))
            painter.drawLine(QPointF(x(a), y(pa)+row_height/2),
                             QPointF(x(b), y(pb)+row_height/2))

    def _note_opacity_for(self, note, silenced):
        if self._motivic_mode:
            opacity = 255 if self._projection.notes[int(note['source_index'])].supported_motivic else 88
        else:
            opacity = (88, 170, 255)[int(note['classification'])]
        return max(12, opacity // 4) if silenced else opacity

    def _note_height_for(self, note, row_height):
        if self._motivic_mode:
            fraction = 0.94 if self._projection.notes[int(note['source_index'])].supported_motivic else 0.26
        else:
            fraction = (0.26, 0.52, 0.94)[int(note['classification'])]
        return max(1.0, row_height * fraction)

    def _footer_height(self):
        return 48.0

    def _paint(self, painter):
        if self._doc is not None and self._projection is None:
            painter.fillRect(self.rect(), QColor('#14171b'))
            painter.setPen(QColor('#a5afbb'))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             'Melodic evidence not available for this revision')
            return
        super()._paint(painter)
        if self._notes is None:
            return
        # Separate classification key below the existing channel legend.
        y = float(self.height()) - 12
        x = 43.0
        legend = (('Supported motive', 255, 7), ('Other', 88, 2)) if self._motivic_mode else (
                ('Supported', 255, 7), ('Possible', 170, 4), ('Other', 88, 2))
        for label, alpha, thickness in legend:
            color = QColor('#d5dce5')
            color.setAlpha(alpha)
            painter.fillRect(QRectF(x, y - 4 - thickness / 2, 18, thickness), color)
            painter.setPen(QColor('#aeb9c5'))
            painter.drawText(QPointF(x + 24, y), label)
            x += 24 + painter.fontMetrics().horizontalAdvance(label) + 18
