import unittest
from test_notation_extract import doc
from midi_studio.score.notation_extract import extract_multi_part_notation, UnsupportedPassage
from midi_studio.score.notation import measure_layout

class MultiPartTests(unittest.TestCase):
    def run_excerpt(self, rows, channels=(0,1), total=3840):
        return extract_multi_part_notation(doc(rows,total),channels=channels,start_measure=1,end_measure=2)
    def test_order_and_clefs(self):
        x=self.run_excerpt([(0,0,480,72),(1,1920,480,36)],(1,0))
        self.assertEqual([s.clef for s in x.staves],['bass','treble'])
        self.assertEqual([s.label for s in x.staves],['Channel 2','Channel 1'])
        self.assertFalse(x.grand_staff)
        self.assertEqual(len(measure_layout(x)),2)
    def test_silent_part(self):
        x=self.run_excerpt([(0,0,480,72)])
        self.assertTrue(all(e.is_rest for m in x.staves[1].measures for e in m.events))
        self.assertEqual([m.number for m in x.staves[1].measures],[1,2])
    def test_atomic_rejection(self):
        with self.assertRaisesRegex(UnsupportedPassage,'Channel 2:.*overlapping'):
            self.run_excerpt([(0,0,480,72),(1,0,480,60),(1,240,480,64)])
    def test_duplicate_channels(self):
        with self.assertRaises(ValueError): self.run_excerpt([], (0,0))
    def test_percussion(self):
        with self.assertRaisesRegex(UnsupportedPassage,'Channel 10'):
            self.run_excerpt([], (0,9))
