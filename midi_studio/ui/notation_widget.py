"""Read-only QPainter musical notation widget."""

from math import ceil
from fractions import Fraction

from PySide6.QtCore import Qt, QRectF, QPointF, QSize
from PySide6.QtGui import (
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QWidget

from midi_studio.score.notation import (
    NotationExcerpt,
    staff_position,
    ledger_positions,
    accidental_marks,
    measure_layout, beam_groups,
)

from midi_studio.ui.notation_primitives import (
    FONT_PATH, CLEFS, RESTS, ACCIDENTALS, music_font_family,
    draw_line, draw_glyph, draw_notehead, draw_staff, draw_ledger, draw_brace,
)


class NotationWidget(QWidget):
    """Display a prepared notation excerpt without editing."""

    SPACE = 12.0
    LEFT = 24.0
    HEADER = 90.0
    MEASURE_WIDTH = 260.0
    STAFF_HEIGHT = 148.0

    def __init__(self, excerpt=None, parent=None):
        super().__init__(parent)

        self._excerpt = excerpt or NotationExcerpt(())
        self._scale = 1.0
        self._family = music_font_family()
        self._update_size()

    def set_excerpt(self, excerpt):
        self._excerpt = excerpt
        self._update_size()
        self.update()

    def set_scale(self, scale):
        self._scale = max(0.5, min(3.0, float(scale)))
        self._update_size()
        self.update()

    def _header(self):
        return self.HEADER + 12 * max((abs(s.measures[0].key_signature) for s in self._excerpt.staves if s.measures), default=0)

    def _staff_geometry(self):
        """Return staff tops and logical canvas height; snapshot-only padding."""
        stride = 108 if self._excerpt.grand_staff else self.STAFF_HEIGHT
        staves = self._excerpt.staves
        if not self._excerpt.harmonic_snapshot:
            return tuple(64 + i * stride for i in range(len(staves))), 176 + max(0, len(staves)-1)*stride
        tops = []
        previous_bottom = None
        for staff in staves:
            positions = [staff_position(p, staff.clef) for m in staff.measures for e in m.events for p in e.pitches]
            above = max(0, (max(positions, default=8)-8)*self.SPACE/2)
            below = max(0, -min(positions, default=0)*self.SPACE/2)
            top = 64 + above if previous_bottom is None else previous_bottom + 60 + above
            tops.append(top)
            previous_bottom = top + 4*self.SPACE + below
        return tuple(tops), max(176, (previous_bottom or 112)+32)

    def sizeHint(self):
        columns = measure_layout(self._excerpt)
        width = self.LEFT * 2 + self._header() + max(116, sum(c[2] for c in columns))
        _, height = self._staff_geometry()
        if self._excerpt.harmonic_snapshot:
            metrics = QFontMetricsF(QFont("Sans Serif", 11))
            width = max(width, self.LEFT*2 + metrics.horizontalAdvance(self._excerpt.title) + 8)

        return QSize(
            ceil(width * self._scale),
            ceil(height * self._scale),
        )

    def _update_size(self):
        self.setMinimumSize(self.sizeHint())
        self.updateGeometry()

    def _line(self, painter, x1, y1, x2, y2):
        draw_line(painter, x1, y1, x2, y2)

    def _glyph(self, painter, symbol, x, y, height):
        draw_glyph(painter, self._family, symbol, x, y, height)

    def _head(self, painter, x, y, duration):
        draw_notehead(painter, x, y, duration)

    def _event(self, painter, event, clef, x, bottom, marks, beam=None):
        duration = event.base_duration
        snapshot = self._excerpt.harmonic_snapshot
        space = self.SPACE

        if event.is_rest:
            if snapshot:
                return
            heights = {
                Fraction(4): 5,
                Fraction(2): 5,
                Fraction(1): 32,
                Fraction(1, 2): 24,
                Fraction(1, 4): 30,
                Fraction(1, 8): 36,
                Fraction(1, 16): 42,
            }

            if duration == 4:
                y = bottom - 3 * space + 2.5
            elif duration == 2:
                y = bottom - 2 * space - 2.5
            else:
                y = bottom - 2 * space

            self._glyph(
                painter,
                RESTS[duration],
                x,
                y,
                heights[duration],
            )
            if event.dotted:
                painter.save()
                painter.setBrush(painter.pen().brush())
                painter.drawEllipse(QRectF(x+12, y-4, 3, 3))
                painter.restore()
            return

        pitches = sorted(
            event.pitches,
            key=lambda p: p.diatonic_index,
        )

        positions = [
            staff_position(p, clef)
            for p in pitches
        ]

        stem_up = beam[0] if beam else sum(positions) / len(positions) < 4

        ys = [
            bottom - position * space / 2
            for position in positions
        ]

        head_xs = []
        shifted = False

        for i, (pitch, position, y) in enumerate(
            zip(pitches, positions, ys)
        ):
            if i and position - positions[i - 1] <= 1:
                shifted = not shifted
            else:
                shifted = False

            dx = (11 if stem_up else -11) if shifted else 0
            hx = x + dx
            head_xs.append(hx)

            for ledger in ledger_positions(position):
                ly = bottom - ledger * space / 2
                draw_ledger(painter, hx, ly)

            if pitch in marks:
                self._glyph(
                    painter,
                    ACCIDENTALS[marks[pitch]],
                    x - 19 - (i * 9),
                    y,
                    21,
                )

            self._head(
                painter, hx, y, Fraction(1) if snapshot else duration
            )

        if event.dotted and not snapshot:
            for position, y in zip(positions, ys):
                dy = -6 if position % 2 == 0 else 0
                painter.save()
                painter.setBrush(painter.pen().brush())
                painter.drawEllipse(QRectF(max(head_xs)+12, y+dy-2, 4, 4))
                painter.restore()
        if event.fermata and not snapshot:
            self._glyph(painter, "\U0001D110", x, min(bottom-65, min(ys)-53), 16)
        if duration == 4 or snapshot:
            return

        if stem_up:
            sx = max(head_xs) + 6
            start = max(ys)
            end = min(ys) - 35
        else:
            sx = min(head_xs) - 6
            start = min(ys)
            end = max(ys) + 35

        if beam:
            end = beam[1]
        self._line(painter, sx, start, sx, end)
        if beam:
            return

        flag_count = {
            Fraction(1, 2): 1,
            Fraction(1, 4): 2,
            Fraction(1, 8): 3,
        }.get(duration, 0)

        direction = 1 if stem_up else -1

        for i in range(flag_count):
            fy = end + direction * i * 8

            path = QPainterPath(QPointF(sx, fy))
            path.cubicTo(
                sx + 2, fy + direction * 8,
                sx + 15, fy + direction * 12,
                sx + 9, fy + direction * 22,
            )
            painter.drawPath(path)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )

        palette = self.palette()
        painter.fillRect(self.rect(), palette.base())
        painter.scale(self._scale, self._scale)
        painter.setPen(QPen(palette.text().color(), 1.2))

        painter.setFont(QFont("Sans Serif", 11))

        if self._excerpt.title:
            painter.drawText(
                QPointF(self.LEFT, 22),
                self._excerpt.title,
            )

        columns = measure_layout(self._excerpt)
        tops, _ = self._staff_geometry()
        if self._excerpt.grand_staff:
            top, bottom = tops[0], tops[-1] + 4*self.SPACE
            draw_brace(painter, self.LEFT - 7, top, bottom)
            for edge in [self.LEFT] + [self.LEFT + self._header() + sum(c[2] for c in columns[:i]) for i in range(1, len(columns)+1)]:
                self._line(painter, edge, top, edge, bottom)

        for row, staff in enumerate(
            self._excerpt.staves
        ):
            top = tops[row]
            bottom = top + self.SPACE * 4

            right = (
                self.LEFT
                + self._header()
                + sum(c[2] for c in columns[:len(staff.measures)])
            )

            if staff.label:
                painter.setFont(QFont("Sans Serif", 9))
                painter.drawText(
                    QPointF(self.LEFT, top - 24),
                    staff.label,
                )

            draw_staff(painter, self.LEFT, right, top, self.SPACE)

            self._glyph(
                painter,
                CLEFS[staff.clef],
                self.LEFT + 21,
                bottom - (
                    2 * self.SPACE
                    if staff.clef != "bass"
                    else 3 * self.SPACE
                ),
                82 if staff.clef == "treble" else 39,
            )

            previous_meter = None
            previous_key = None

            for index, measure in enumerate(
                staff.measures
            ):
                left = (
                    self.LEFT
                    + self._header()
                    + sum(c[2] for c in columns[:index])
                )

                key_changed = measure.key_signature != previous_key
                if key_changed:
                    # Standard positions, counted from bottom line.
                    sharp = {"treble": (8,5,9,6,3,7,4), "bass": (6,3,7,4,1,5,2), "alto": (7,4,8,5,2,6,3)}
                    flat = {"treble": (4,7,3,6,2,5,1), "bass": (2,5,1,4,0,3,-1), "alto": (3,6,2,5,1,4,0)}
                    fifths = measure.key_signature
                    key_x = self.LEFT + 48 if index == 0 else left + 12
                    if previous_key and previous_key != fifths:
                        # Cancel old signature before printing replacement.
                        old = sharp if previous_key > 0 else flat
                        for j, pos in enumerate(old[staff.clef][:abs(previous_key)]):
                            self._glyph(painter, ACCIDENTALS[0], key_x+12*j, bottom-pos*6, 21)
                        key_x += 12*abs(previous_key)
                    for j, pos in enumerate((sharp if fifths > 0 else flat)[staff.clef][:abs(fifths)]):
                        self._glyph(painter, ACCIDENTALS[1 if fifths > 0 else -1], key_x+12*j, bottom-pos*6, 21)
                key_width = 12 * (abs(measure.key_signature) + (abs(previous_key) if index and key_changed and previous_key else 0)) if key_changed else 0
                previous_key = measure.key_signature
                if not self._excerpt.harmonic_snapshot and measure.time_signature != previous_meter:
                    mx = (
                        self.LEFT + 66 + key_width
                        if index == 0
                        else left + 20 + key_width
                    )

                    painter.setFont(
                        QFont("Sans Serif", 19)
                    )

                    n, d = measure.time_signature

                    painter.drawText(
                        QRectF(mx - 12, top, 24, 24),
                        Qt.AlignmentFlag.AlignCenter,
                        str(n),
                    )

                    painter.drawText(
                        QRectF(
                            mx - 12, top + 24, 24, 24
                        ),
                        Qt.AlignmentFlag.AlignCenter,
                        str(d),
                    )

                meter_changed = (
                    index > 0
                    and measure.time_signature
                    != previous_meter
                )

                previous_meter = measure.time_signature

                painter.setFont(QFont("Sans Serif", 8))
                if not self._excerpt.harmonic_snapshot or row == 0:
                    painter.drawText(
                        QPointF(left + 5, top - 8),
                        str(measure.number),
                    )

                if index:
                    self._line(
                        painter, left, top, left, bottom
                    )

                inset, usable, _ = columns[index]

                beams = {}
                def xpos(e):
                    return left + inset + float(e.onset / measure.capacity) * usable
                if not self._excerpt.harmonic_snapshot:
                    for group in beam_groups(measure):
                        events = [measure.events[j] for j in group]
                        # Single pitches only: chord stems retain independent flags.
                        if any(len(e.pitches) != 1 for e in events):
                            continue
                        ps = [staff_position(e.pitches[0], staff.clef) for e in events]
                        up = sum(ps)/len(ps) < 4
                        end = bottom - (max(ps) if up else min(ps))*6 + (-35 if up else 35)
                        for j in group:
                            beams[j] = (up, end)
                        painter.save()
                        painter.setPen(QPen(painter.pen().color(), 4))
                        for k in range({Fraction(1,2):1,Fraction(1,4):2,Fraction(1,8):3}[events[0].duration]):
                            y = end + k*(8 if up else -8)
                            dx = 6 if up else -6
                            self._line(painter, xpos(events[0])+dx, y, xpos(events[-1])+dx, y)
                        painter.restore()
                for j, (note, marks) in enumerate(zip(measure.events, accidental_marks(measure))):
                    x = left + inset + (
                        float(note.onset / measure.capacity)
                        * usable
                    )

                    self._event(
                        painter, note, staff.clef, x, bottom,
                        marks, beam=beams.get(j)
                    )

            self._line(
                painter, right, top, right, bottom
            )

        painter.end()
