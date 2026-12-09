"""Read-only command-line witness using the existing MIDI extractor."""
import argparse
from midi_studio.midi.source import extract_midi
from midi_studio.score.notation_extract import extract_multi_part_notation, UnsupportedPassage
from midi_studio.ui.notation_widget import NotationWidget
from PySide6.QtWidgets import QApplication, QScrollArea

def main():
    p=argparse.ArgumentParser()
    p.add_argument('path'); p.add_argument('--channel',type=int,required=True,action='append')
    p.add_argument('--start',type=int,default=1); p.add_argument('--end',type=int,default=4)
    p.add_argument('--png'); p.add_argument('--strict', action='store_true')
    a=p.parse_args()
    source=extract_midi(a.path)
    try:
        excerpt=extract_multi_part_notation(source,channels=tuple(c-1 for c in a.channel),start_measure=a.start,end_measure=a.end,rhythmic=not a.strict)
    except ValueError as exc:
        p.exit(2,f'{exc}\n')
    app=QApplication([]); widget=NotationWidget(excerpt)
    widget.resize(widget.sizeHint())
    if a.png:
        widget.show(); app.processEvents()
        if not widget.grab().save(a.png): raise RuntimeError('Image save failed')
        return 0
    scroll=QScrollArea(); scroll.setWidget(widget); scroll.resize(1000,750)
    scroll.setWindowTitle('MidiStudio — Notation trial'); scroll.show()
    return app.exec()

if __name__=='__main__': raise SystemExit(main())
