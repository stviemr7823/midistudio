"""Independent harmonic snapshot viewer; CLI channels are one-based."""
import argparse
from fractions import Fraction
from midi_studio.midi.source import extract_midi
from midi_studio.score.notation_snapshot import extract_harmonic_snapshot
from midi_studio.ui.notation_widget import NotationWidget
from PySide6.QtWidgets import QApplication, QScrollArea


def main():
    p=argparse.ArgumentParser()
    p.add_argument('path'); p.add_argument('--measure',type=int,required=True)
    p.add_argument('--beat',type=Fraction,default=Fraction(1))
    p.add_argument('--channel',type=int,action='append'); p.add_argument('--png')
    p.add_argument('--key', help='Optional prevailing key, e.g. C#m')
    a=p.parse_args()
    try:
        x=extract_harmonic_snapshot(extract_midi(a.path),measure=a.measure,beat=a.beat,channels=None if a.channel is None else [c-1 for c in a.channel],prevailing_key=a.key)
    except ValueError as exc:
        p.exit(2,f'{exc}\n')
    app=QApplication([]); w=NotationWidget(x); w.resize(w.sizeHint())
    if a.png:
        w.show(); app.processEvents()
        if not w.grab().save(a.png): raise RuntimeError('Image save failed')
        return 0
    scroll=QScrollArea(); scroll.setWidget(w); scroll.resize(760,460)
    scroll.setWindowTitle('MidiStudio — Harmonic snapshot'); scroll.show()
    return app.exec()

if __name__=='__main__': raise SystemExit(main())
