import unittest
import random

import numpy as np

from midi_studio.midi.models import NOTE_DTYPE, KeySig
from midi_studio.ui.staff_geometry import build_staff_geometry, staff_pitch


def notes(*events):
    source = np.zeros(len(events), dtype=NOTE_DTYPE)
    for row, (channel, pitch, start, duration, velocity) in zip(source, events):
        row['channel'], row['pitch'], row['start_tick'], row['duration_ticks'], row['velocity'] = channel, pitch, start, duration, velocity
    return source


class StaffGeometryTests(unittest.TestCase):
    def test_reference_lines(self):
        for pitch, staff, step in [(64,'treble',0),(67,'treble',2),(71,'treble',4),(74,'treble',6),(77,'treble',8),(43,'bass',0),(47,'bass',2),(50,'bass',4),(53,'bass',6),(57,'bass',8)]:
            p = staff_pitch(pitch)
            self.assertEqual((p.staff,p.step,p.ledger_steps),(staff,step,()))

    def test_middle_c_and_adjacent(self):
        self.assertEqual((staff_pitch(60).staff,staff_pitch(60).step,staff_pitch(60).ledger_steps),('treble',-2,(-2,)))
        self.assertEqual((staff_pitch(59).staff,staff_pitch(59).step),('bass',9))
        self.assertEqual(staff_pitch(62).ledger_steps,())

    def test_chromatic_spelling(self):
        self.assertEqual((staff_pitch(66).step,staff_pitch(66).accidental),(1,'♯'))
        self.assertEqual((staff_pitch(66,True).step,staff_pitch(66,True).accidental),(2,'♭'))

    def test_ledger_lines_and_all_pitches(self):
        for pitch in range(128):
            for flats in (False,True):
                p=staff_pitch(pitch,flats)
                self.assertTrue(all(s%2==0 and (s<0 or s>8) for s in p.ledger_steps))
        self.assertEqual(staff_pitch(84).ledger_steps,(10,12))
        self.assertEqual(staff_pitch(36).ledger_steps,(-2,-4))

    def test_key_changes(self):
        g=build_staff_geometry(notes((0,66,0,10,80),(0,66,100,10,80),(0,66,200,10,80)),[KeySig(0,0,'G'),KeySig(100,1,'Bb'),KeySig(200,2,'G',detected=True)])
        self.assertEqual([n.placement.accidental for n in g.notes],['♯','♭','♭'])

    def test_percussion_visibility_and_immutability(self):
        src=notes((9,36,0,10,80),(1,60,0,10,80),(2,64,0,10,0),(0,60,0,10,80))
        before=src.copy(); g=build_staff_geometry(src)
        np.testing.assert_array_equal(src,before)
        self.assertEqual([n.channel for n in g.notes],[0,1])
        self.assertEqual([n.channel for n in g.visible_notes(0,10,[False,True]+[False]*14)],[1])

    def test_sustained_notes_and_boundaries(self):
        g=build_staff_geometry(notes((0,60,0,1000,80),(0,64,100,20,80),(0,67,120,0,80)))
        v=[True]*16
        self.assertEqual([n.pitch for n in g.visible_notes(120,120,v)],[60,64,67])
        self.assertEqual([n.pitch for n in g.visible_notes(500,600,v)],[60])
        self.assertTrue(g.notes[0].sounding_at(999)); self.assertFalse(g.notes[0].sounding_at(1000))
        self.assertFalse(g.notes[2].sounding_at(120))

    def test_index_matches_brute_force(self):
        rng=random.Random(19)
        g=build_staff_geometry(notes(*[(rng.randrange(16),rng.randrange(128),rng.randrange(10000),rng.randrange(2000),80) for _ in range(4000)]))
        for _ in range(100):
            lo=rng.randrange(10000); hi=lo+rng.randrange(500); v=[bool(rng.randrange(2)) for _ in range(16)]
            self.assertEqual(g.visible_notes(lo,hi,v),tuple(n for n in g.notes if n.start_tick<=hi and n.end_tick>=lo and v[n.channel]))

    def test_empty_invalid_and_reverse(self):
        g=build_staff_geometry(notes())
        self.assertEqual(g.visible_notes(0,1,[True]*16),())
        self.assertEqual(g.visible_notes(1,0,[True]*16),())
        with self.assertRaises(ValueError): g.visible_notes(0,1,[])
        with self.assertRaises(ValueError): staff_pitch(128)
        with self.assertRaises(ValueError): build_staff_geometry(notes((16,60,0,1,80)))
