"""Duration-weighted conventional consonance, not perceived tension."""
from bisect import bisect_right
from collections import Counter
from fractions import Fraction
from itertools import combinations
import logging

from midi_studio.score.harmony import representation_pitches


def consonance_profiles(harmony, windows, ticks_per_beat, *, chord_cache=None):
    """Return one bounded summary per disjoint chronological window.

    Interval classes use pitch classes, not literal close voicings.
    Classification is conventional and uses bass-preserving reduction.
    """
    windows = [(Fraction(a), Fraction(b)) for a, b in windows]
    if ticks_per_beat <= 0 or any(b <= a for a, b in windows):
        raise ValueError("Invalid window or beat duration")
    if any(a < prev_b for (_, prev_b), (a, _) in zip(windows, windows[1:])):
        raise ValueError("Overlapping or unordered windows")
    starts = [a for a, _ in windows]
    ends = [b for _, b in windows]
    totals = [Counter() for _ in windows]
    streaks = [Fraction(0) for _ in windows]
    longest = [Fraction(0) for _ in windows]
    last_end = [None for _ in windows]
    cache = {}
    reported_failure = False
    try:
        from music21.chord import Chord
    except ImportError:
        Chord = None
    for observation in harmony.observations:
        v = observation.vertical
        a, b = Fraction(v.start_tick), Fraction(v.end_tick)
        if b <= a:
            continue
        pcs = tuple(sorted(set(v.pitch_classes)))
        eligible = len(pcs) >= 2
        state = "excluded"
        classes = set()
        if eligible:
            pitches = representation_pitches(v)
            if pitches not in cache:
                state = "unknown"
                if Chord is not None:
                    try:
                        state = "consonant" if (Chord(list(pitches)) if chord_cache is None else chord_cache.take(pitches, Chord)).isConsonant() else "dissonant"
                    except Exception as exc:
                        if not reported_failure:
                            logging.getLogger(__name__).warning(
                                "Consonance classification unavailable (%s); retaining unknown state",
                                type(exc).__name__,
                            )
                            reported_failure = True
                classes = {min((x-y)%12, (y-x)%12) for x,y in combinations(pcs,2)}
                cache[pitches] = state, classes
            state, classes = cache[pitches]
        i = bisect_right(ends, a)
        while i < len(windows) and starts[i] < b:
            left, right = max(a, starts[i]), min(b, ends[i])
            dt = right-left
            if dt > 0:
                t = totals[i]
                t[state] += dt
                if eligible:
                    t["eligible"] += dt
                    for k in (1, 2, 6):
                        if k in classes:
                            t[f"ic{k}"] += dt
                if state == "dissonant":
                    if last_end[i] != left:
                        streaks[i] = Fraction(0)
                    streaks[i] += dt
                    longest[i] = max(longest[i], streaks[i])
                else:
                    streaks[i] = Fraction(0)
                last_end[i] = right
            i += 1
    result = []
    for t, maximum in zip(totals, longest):
        n = t["eligible"]
        assert n == t["consonant"] + t["dissonant"] + t["unknown"]
        def share(key):
            return float(t[key]/n) if n else None
        result.append({
            "eligible_quarters": float(n/ticks_per_beat),
            "consonant_share": share("consonant"),
            "dissonant_share": share("dissonant"),
            "unknown_share": share("unknown"),
            "semitone_class_share": share("ic1"),
            "whole_tone_class_share": share("ic2"),
            "tritone_class_share": share("ic6"),
            "longest_dissonant_quarters": float(maximum/ticks_per_beat),
        })
    return result
