import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
from midi_studio.score.consonance import consonance_profiles


def obs(a,b,pitches):
    return NS(vertical=NS(start_tick=a,end_tick=b,
        pitches=tuple(pitches), pitch_classes=tuple(sorted({p%12 for p in pitches})),
        bass_pitch=min(pitches) if pitches else None))


def profile(rows, windows=((0,480),)):
    return consonance_profiles(NS(observations=rows), windows, 480)


class ConsonanceTests(unittest.TestCase):
    def test_major(self):
        self.assertEqual(profile([obs(0,480,[60,64,67])])[0]["consonant_share"],1)

    def test_minor(self):
        self.assertEqual(profile([obs(0,480,[60,63,67])])[0]["consonant_share"],1)

    def test_dominant_seventh(self):
        r=profile([obs(0,480,[55,59,62,65])])[0]
        self.assertEqual(r["dissonant_share"],1)
        self.assertEqual(r["tritone_class_share"],1)

    def test_dyad(self):
        r=profile([obs(0,480,[60,61])])[0]
        self.assertEqual(r["dissonant_share"],1)
        self.assertEqual(r["semitone_class_share"],1)

    def test_compound_semitone_class(self):
        r=profile([obs(0,480,[60,73])])[0]
        self.assertEqual(r["semitone_class_share"],1)

    def test_excluded(self):
        r=profile([obs(0,240,[]),obs(240,480,[60,72])])[0]
        self.assertIsNone(r["dissonant_share"])
        self.assertEqual(r["eligible_quarters"],0)

    def test_weighting(self):
        r=profile([obs(0,360,[60,64,67]),obs(360,480,[60,61])])[0]
        self.assertEqual(r["consonant_share"],.75)
        self.assertEqual(r["dissonant_share"],.25)

    def test_boundary_split(self):
        a,b=profile([obs(0,480,[60,61])],((0,240),(240,480)))
        self.assertEqual(a["eligible_quarters"],.5)
        self.assertEqual(b["longest_dissonant_quarters"],.5)

    def test_contiguous_dissonance(self):
        r=profile([obs(0,240,[60,61]),obs(240,480,[60,66])])[0]
        self.assertEqual(r["longest_dissonant_quarters"],1)

    def test_silence_breaks_streak(self):
        r=profile([obs(0,120,[60,61]),obs(120,240,[]),obs(240,480,[60,66])])[0]
        self.assertEqual(r["longest_dissonant_quarters"],.5)

    def test_unknown(self):
        with patch("music21.chord.Chord",side_effect=ValueError):
            r=profile([obs(0,480,[60,61])])[0]
        self.assertEqual(r["unknown_share"],1)
        self.assertEqual(r["semitone_class_share"],1)
        self.assertEqual(r["dissonant_share"],0)

    def test_invalid_windows(self):
        with self.assertRaises(ValueError):
            profile([],((0,300),(200,480)))
