"""Cached musical-time dynamics display, independent of Qt."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
import mido
from midi_studio.midi.dynamics_edit import CONTROLLERS


class DynamicsIndex:
    def __init__(self, notes=(), midi=None):
        attacks = defaultdict(list)
        for note in notes:
            if int(note["velocity"]) > 0:
                attacks[int(note["channel"])].append((int(note["start_tick"]), int(note["velocity"])))
        self._attacks = {c: tuple(sorted(rows)) for c, rows in attacks.items()}
        self._attack_ticks = {c: tuple(t for t, _ in rows) for c, rows in self._attacks.items()}
        self._controllers = {}
        self._resets = set()
        self.available = midi is not None and midi.type in (0, 1)
        if not self.available:
            return
        collected = defaultdict(list)
        for ti, track in enumerate(midi.tracks):
            tick = 0
            for i, msg in enumerate(track):
                tick += msg.time
                if msg.type != "control_change":
                    continue
                if msg.control == 121:
                    self._resets.add(msg.channel)
                if msg.control in (7, 11):
                    collected[msg.channel, msg.control].append((tick, ti, i, msg.value))
        for key, events in collected.items():
            effective = {}
            for tick, _, _, value in sorted(events):
                effective[tick] = value
            self._controllers[key] = (tuple(effective), tuple(effective.values()))

    @classmethod
    def from_document(cls, doc):
        if doc is None:
            return cls()
        midi = getattr(doc, "raw_midi", None)
        if midi is None and getattr(doc, "filepath", None) is not None:
            try:
                midi = mido.MidiFile(str(doc.filepath))
            except (OSError, ValueError, EOFError):
                midi = None
        return cls(doc.notes, midi)

    def attacks(self, channel, start, end):
        ticks = self._attack_ticks.get(channel, ())
        return self._attacks.get(channel, ())[bisect_left(ticks, start):bisect_left(ticks, end)]

    def steps(self, parameter, channel, start, end):
        if not self.available or channel in self._resets or end <= start:
            return ()
        cc, default = CONTROLLERS[parameter]
        ticks, values = self._controllers.get((channel, cc), ((), ()))
        first = bisect_right(ticks, start)
        value = values[first-1] if first else default
        points = [(start, value)]
        for i in range(first, bisect_right(ticks, end)):
            if values[i] != value:
                points.extend(((ticks[i], value), (ticks[i], values[i])))
                value = values[i]
        if points[-1][0] != end:
            points.append((end, value))
        return tuple(points)
