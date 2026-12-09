"""Independent graphical witness for the notation widget."""

import sys
from fractions import Fraction as F

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from midi_studio.score.notation import (
    NotatedPitch as P,
    NotatedEvent as E,
    NotatedMeasure as M,
    NotatedStaff as S,
    NotationExcerpt as X,
)

from midi_studio.ui.notation_widget import NotationWidget


def event(onset, duration, *pitches):
    return E(F(onset), F(duration), tuple(pitches))


def examples():
    triads = X((
        S("treble", (
            M(1, (
                event(0, 4, P("C", 4), P("E", 4), P("G", 4)),
            )),
            M(2, (
                event(0, 4, P("E", 4), P("G", 4), P("C", 5)),
            )),
            M(3, (
                event(0, 4, P("G", 4), P("C", 5), P("E", 5)),
            )),
        ), "Root position - First inversion - Second inversion"),
    ), "NR01-A: C-major triads")

    chromatic = X((
        S("treble", (
            M(1, (
                event(0, 1, P("C", 4)),
                event(1, 1, P("C", 4, 1)),
                event(2, 1, P("D", 4)),
                event(3, 1, P("E", 4, -1)),
            )),
            M(2, (
                event(0, 1, P("E", 4)),
                event(1, 1, P("F", 4)),
                event(2, 1, P("F", 4, 1)),
                event(3, 1, P("G", 4)),
            )),
        )),
    ), "NR01-B: Chromatic passage")

    motive = X((
        S("treble", (
            M(1, (
                event(0, F(1, 2)),
                event(F(1, 2), F(1, 2), P("G", 4)),
                event(1, F(1, 2), P("G", 4)),
                event(F(3, 2), F(1, 2), P("G", 4)),
            ), (2, 4)),
            M(2, (
                E(F(0), F(2), (P("E", 4, -1),), fermata=True),
            ), (2, 4)),
        )),
    ), "NR01-C: Rhythmic motive")

    grand = X((
        S("treble", (
            M(1, (
                event(0, 4, P("E", 4), P("G", 4), P("C", 5)),
            )),
            M(2, (
                event(0, 4, P("F", 4), P("A", 4), P("C", 5)),
            )),
        ), "Upper staff"),
        S("bass", (
            M(1, (
                event(0, 4, P("C", 3)),
            )),
            M(2, (
                event(0, 4, P("F", 2)),
            )),
        ), "Lower staff"),
    ), "NR01-D: Harmonic reduction", grand_staff=True, harmonic_snapshot=True)

    rhythm = X((S("treble", (M(1, (
        event(0, F(3,2), P("F",4,1)),
        event(F(3,2), F(1,2), P("G",4)),
        event(2, F(1,4), P("A",4)),
        event(F(9,4), F(1,4), P("B",4)),
        event(F(5,2), F(1,4), P("C",5)),
        event(F(11,4), F(1,4), P("D",5)),
        event(3, 1, P("F",4)),
    ), key_signature=1),)),), "NR01-E: Dotted rhythm, beams and key signature")
    return triads, chromatic, motive, grand, rhythm


class DemoWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("MidiStudio - NR01 Notation Trial")

        content = QWidget()
        layout = QVBoxLayout(content)

        for excerpt in examples():
            widget = NotationWidget(excerpt)
            layout.addWidget(widget)

        layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)

        self.setCentralWidget(scroll)
        self.resize(1040, 850)


def main():
    app = QApplication(sys.argv)
    window = DemoWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
