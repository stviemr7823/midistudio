"""Shared notation drawing primitives. GUI-thread use only."""
from pathlib import Path
from fractions import Fraction
from functools import lru_cache
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QFont, QFontDatabase, QPainterPath
from PySide6.QtWidgets import QApplication

FONT_PATH = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "fonts"
    / "NotoMusic-Regular.ttf"
)

CLEFS = {
    "treble": "\U0001D11E",
    "bass": "\U0001D122",
    "alto": "\U0001D121",
}

RESTS = {
    Fraction(4): "\U0001D13B",
    Fraction(2): "\U0001D13C",
    Fraction(1): "\U0001D13D",
    Fraction(1, 2): "\U0001D13E",
    Fraction(1, 4): "\U0001D13F",
    Fraction(1, 8): "\U0001D140",
    Fraction(1, 16): "\U0001D141",
}

ACCIDENTALS = {
    -1: "\u266D",
    0: "\u266E",
    1: "\u266F",
}

_FONT_FAMILY = None


def music_font_family():
    global _FONT_FAMILY

    if _FONT_FAMILY is None:
        if QApplication.instance() is None:
            raise RuntimeError("QApplication required")

        font_id = QFontDatabase.addApplicationFont(
            str(FONT_PATH)
        )

        if font_id < 0:
            raise RuntimeError(
                f"Cannot load music font: {FONT_PATH}"
            )

        families = QFontDatabase.applicationFontFamilies(
            font_id
        )

        if not families:
            raise RuntimeError("Music font has no family")

        _FONT_FAMILY = families[0]

    return _FONT_FAMILY


@lru_cache(maxsize=128)
def glyph_outline(family, symbol):
    """Cached, unscaled outline and visible bounds; do not mutate either."""
    font = QFont(family)
    font.setPixelSize(100)
    path = QPainterPath()
    path.addText(QPointF(0, 0), font, symbol)
    return path, path.boundingRect()


def draw_line(painter, x1, y1, x2, y2):
    painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def draw_glyph(painter, family, symbol, x, y, height):
    path, bounds = glyph_outline(family, symbol)
    if bounds.isEmpty():
        return
    factor = height / bounds.height()
    painter.save()
    painter.translate(x, y)
    painter.scale(factor, factor)
    painter.translate(-bounds.center().x(), -bounds.center().y())
    painter.fillPath(path, painter.pen().brush())
    painter.restore()


def draw_notehead(painter, x, y, duration, *, fill=None):
    painter.save()
    painter.translate(x, y)
    painter.rotate(-15)
    if duration >= 2:
        painter.setBrush(Qt.BrushStyle.NoBrush)
    else:
        painter.setBrush(
            painter.pen().brush() if fill is None else fill
        )
    width = 17 if duration == 4 else 14
    painter.drawEllipse(QRectF(-width / 2, -4.4, width, 8.8))
    painter.restore()


def draw_staff(painter, left, right, top, space):
    for line in range(5):
        y = top + line * space
        draw_line(painter, left, y, right, y)


def draw_ledger(painter, x, y, *, half_width=12):
    draw_line(painter, x - half_width, y, x + half_width, y)


def draw_brace(painter, x, top, bottom):
    middle = (top + bottom) / 2
    brace = QPainterPath(QPointF(x, top))
    brace.cubicTo(x-13, top+12, x+4, middle-12, x-12, middle)
    brace.cubicTo(x+4, middle+12, x-13, bottom-12, x, bottom)
    painter.drawPath(brace)
