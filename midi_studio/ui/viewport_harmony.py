"""Read-only grand staff viewport with bounded streaming chord recognition."""
from bisect import bisect_left, bisect_right

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from midi_studio.midi.source import seconds_to_tick
from midi_studio.ui.staff_geometry import build_staff_geometry
from midi_studio.ui.streaming_harmony import StreamingHarmony
from midi_studio.score.harmony import HarmonyStatus
from midi_studio.score.tonal_landscape import TonalLandscapeEvaluator
from midi_studio.ui.viewport_pitch import CHANNEL_COLORS


class HarmonyViewport(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 300)
        self._doc = None
        self._geometry = None
        self._stream = None
        self._active = False
        self._harmony_text = ""
        self._key_text = ""
        self._key_regions = None
        self._key_starts = ()
        self._playhead = 0.0
        self._visible = (True,) * 16
        self._muted = self._solo = (False,) * 16
        self._range = (-4, 24)
        self._window_beats = 16.0

    @staticmethod
    def _step(placement):
        return placement.step + (12 if placement.staff == 'treble' else 0)

    def set_document(self, doc):
        geometry = (build_staff_geometry(doc.notes, doc.key_signatures)
                    if doc is not None else None)
        steps = [self._step(n.placement) for n in geometry.notes] if geometry else []
        self._range = (min([-4] + [s - 2 for s in steps]),
                       max([24] + [s + 2 for s in steps]))
        self._doc, self._geometry = doc, geometry
        self._playhead = 0.0
        self._stream = (StreamingHarmony(geometry, doc.measure_map)
                        if geometry is not None and doc.measure_map is not None else None)
        self._harmony_text = ""
        self._key_regions = None
        self._key_starts = ()
        self._key_text = "Key: Uncertain" if doc is not None else ""
        if self._active:
            self._advance_key()
        self.update()

    def refresh_annotations(self):
        # Existing report refresh hook; streaming harmony is independent.
        self.update()

    def set_active(self, active):
        active = bool(active)
        if active == self._active:
            return
        self._active = active
        if active:
            self._advance_key()
            self._advance_harmony()
        else:
            if self._stream is not None:
                self._stream.clear()
            self._harmony_text = ""
        self.update()

    def set_playhead(self, sec, playing=False):
        self._playhead = max(0.0, float(sec))
        self._advance_key()
        self._advance_harmony()
        self.update()

    def _advance_key(self):
        if not self._active or self._doc is None:
            return
        mapping = self._doc.measure_map
        if mapping is None or not mapping.measures:
            return
        if self._key_regions is None:
            self._key_regions = TonalLandscapeEvaluator(
                self._doc.notes, mapping).evaluate(0)
            self._key_starts = tuple(r.start for r in self._key_regions)
        bar = mapping.tick_to_bar(self._center_tick())
        index = bisect_right(self._key_starts, bar) - 1
        self._key_text = "Key: Uncertain"
        if index >= 0:
            region = self._key_regions[index]
            if bar < region.end and region.key is not None:
                suffix = " (tentative)" if region.support == "tentative" else ""
                self._key_text = f"Key: {region.label}{suffix}"

    def _advance_harmony(self):
        if not self._active or self._stream is None:
            return
        row = self._stream.advance(self._center_tick())
        self._harmony_text = ""
        if row is not None and row.status == HarmonyStatus.CLASSIFIED:
            interpretation = row.interpretation
            if interpretation is not None and interpretation.root_pc is not None:
                names = ("C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B")
                label = f"{names[interpretation.root_pc]} {interpretation.common_name}"
                if interpretation.bass_pc is not None and interpretation.bass_pc != interpretation.root_pc:
                    label += f" / {names[interpretation.bass_pc]}"
                self._harmony_text = label

    def set_channel_mix(self, visible, muted, solo):
        flags = tuple(tuple(v) for v in (visible, muted, solo))
        if any(len(v) != 16 for v in flags):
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

    def _staff_noteheads(self, lo, hi, center):
        """One visible onset/pitch, with aggregate audible sounding state."""
        groups = {}
        solo = any(self._solo)
        for note in self._geometry.visible_notes(lo, hi, self._visible):
            if not lo <= note.start_tick <= hi:
                continue
            key = (note.start_tick, note.pitch)
            dim = self._muted[note.channel] or (solo and not self._solo[note.channel])
            sounding = note.sounding_at(center) and not dim
            if key not in groups:
                groups[key] = (note, dim, sounding)
            else:
                first, all_dim, active = groups[key]
                groups[key] = (first, all_dim and dim, active or sounding)
        return tuple(groups.values())

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            self._paint(painter)
        finally:
            painter.end()

    def _paint(self, p):
        p.fillRect(self.rect(), QColor('#14171b'))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._doc is None:
            p.setPen(QColor('#a5afbb'))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, 'Load a MIDI file')
            return
        if self._doc.ticks_per_beat <= 0:
            return
        left, right = 54., self.width() - 8.
        top, bottom = 30., self.height() - 88.
        if right <= left or bottom <= top:
            return
        low, high = self._range
        spacing = min(7., (bottom - top) / (high - low))
        midpoint = (top + bottom) / 2
        y = lambda step: midpoint + ((low + high) / 2 - step) * spacing
        lo, hi = self._window()
        x = lambda tick: left + (float(tick) - lo) * (right - left) / (hi - lo)
        p.setPen(QPen(QColor('#858a92'), .9))
        for base in (0, 12):
            for step in range(base, base + 9, 2):
                p.drawLine(QPointF(8, y(step)), QPointF(right, y(step)))
        p.drawLine(QPointF(8, y(20)), QPointF(8, y(0)))
        font = QFont(p.font())
        clef_font = QFont(font)
        clef_font.setPixelSize(max(12, round(spacing * 7)))
        p.setFont(clef_font)
        p.setPen(QColor('#d9dce1'))
        for glyph, fallback, step in [('𝄞', 'G', 16), ('𝄢', 'F', 4)]:
            # Qt font fallback is platform dependent. Use readable clef names
            # if the selected font does not provide the musical glyph.
            metrics = p.fontMetrics()
            # Qt may provide the glyph through a fallback font at draw time.
            label = glyph if metrics.inFontUcs4(ord(glyph)) else fallback
            p.drawText(QRectF(10, y(step)-spacing*4, left-12, spacing*8),
                       Qt.AlignmentFlag.AlignCenter, label)
        p.setFont(font)
        p.save()
        p.setClipRect(QRectF(left, 0, right-left, self.height()))
        mm = self._doc.measure_map
        if mm is not None:
            first = bisect_left(mm.bar_starts, lo)
            last = bisect_right(mm.bar_starts, hi)
            last_label = -1e9
            for m in mm.measures[first:last]:
                xx = x(m.start_tick)
                p.setPen(QPen(QColor('#737985'), 1))
                p.drawLine(QPointF(xx, y(20)), QPointF(xx, y(0)))
                if xx - last_label >= 30:
                    p.drawText(QPointF(xx+3, 17), str(m.index+1))
                    last_label = xx
            if lo <= mm.total_ticks <= hi:
                xx = x(mm.total_ticks)
                p.drawLine(QPointF(xx, y(20)), QPointF(xx, y(0)))
        center = self._center_tick()
        rw, rh = max(2., spacing*.95), max(1.5, spacing*.65)
        accidental_font = QFont(font)
        accidental_font.setPixelSize(max(9, round(spacing*2.8)))
        for note, dim, sounding in self._staff_noteheads(lo, hi, center):
            xx, yy = x(note.start_tick), y(self._step(note.placement))
            base = 12 if note.placement.staff == 'treble' else 0
            p.setPen(QPen(QColor('#858a92'), .9))
            for step in note.placement.ledger_steps:
                ly = y(base+step)
                p.drawLine(QPointF(xx-rw-3, ly), QPointF(xx+rw+3, ly))
            color = QColor(CHANNEL_COLORS[note.channel])
            if dim:
                color.setAlpha(75)
            if note.placement.accidental:
                p.setFont(accidental_font)
                p.setPen(color)
                p.drawText(QPointF(xx-rw-12, yy+rh), note.placement.accidental)
                p.setFont(font)
            p.setBrush(color)
            p.setPen(QPen(QColor('#eeeeee'), .8) if sounding
                     else Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(xx-rw, yy-rh, 2*rw, 2*rh))
        p.setPen(QPen(QColor('#eeeeee'), 1.4))
        xx = (left + right) / 2
        p.drawLine(QPointF(xx, 22), QPointF(xx, self.height()-76))
        p.restore()

        if self._key_text:
            key_font = QFont(font)
            key_font.setPixelSize(15)
            p.setFont(key_font)
            p.setPen(QColor('#a5afbb'))
            p.drawText(QRectF(left, self.height()-76, right-left, 26),
                       Qt.AlignmentFlag.AlignCenter, self._key_text)

        label = self._harmony_text
        if label:
            harmony_font = QFont(font)
            harmony_font.setPixelSize(19)
            p.setFont(harmony_font)
            p.setPen(QColor('#dce0e6'))
            p.drawText(
                QRectF(left, self.height()-48, right-left, 36),
                Qt.AlignmentFlag.AlignCenter,
                label,
            )
