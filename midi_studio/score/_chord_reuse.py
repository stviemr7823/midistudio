"""Experimental analysis-local chord handoff; no global mutable cache."""

class ChordReuse:
    def __init__(self):
        self._chords = {}

    def factory(self, constructor):
        def construct(pitches):
            chord = constructor(pitches)
            self._chords[tuple(pitches)] = chord
            return chord
        return construct

    def discard(self, pitches):
        self._chords.pop(tuple(pitches), None)

    def take(self, pitches, constructor):
        chord = self._chords.pop(tuple(pitches), None)
        return constructor(list(pitches)) if chord is None else chord
