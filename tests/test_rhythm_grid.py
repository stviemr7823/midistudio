from fractions import Fraction as F
import unittest

from midi_studio.midi.measure_map import build_measure_map
from midi_studio.ui.rhythm_grid import RhythmGrid


class RhythmGridTests(unittest.TestCase):
    def grid(self, n=4, d=4, ppqn=120, total=480, events=None):
        return RhythmGrid(build_measure_map(ppqn, total, events or [(0,n,d)]))

    def test_simple_meter(self):
        lines = self.grid().visible_lines(0,480)
        self.assertEqual([x.tick for x in lines if x.kind=='beat'], [120,240,360])
        self.assertEqual([x.tick for x in lines if x.kind=='subdivision'], [60,180,300,420])
        self.assertEqual([x.beat_number for x in lines if x.kind=='beat'], [2,3,4])
        self.assertIsNone(lines[-1].measure_number)

    def test_compound_meter(self):
        for n in (6,9,12):
            with self.subTest(n=n):
                lines = self.grid(n,8,total=n*60).visible_lines(0,n*60)
                self.assertEqual([x.tick for x in lines if x.kind=='beat'], list(range(180,n*60,180)))
                self.assertEqual([x.tick for x in lines if x.kind=='subdivision'], [t for t in range(60,n*60,60) if t%180])

    def test_irregular_meter_ungrouped(self):
        lines = self.grid(5,8,total=300).visible_lines(0,300)
        self.assertEqual([x.tick for x in lines if x.kind=='beat'], [60,120,180,240])

    def test_meter_change_interrupts_measure(self):
        grid = self.grid(total=610,events=[(0,4,4),(250,6,8)])
        lines = grid.visible_lines(0,610)
        self.assertEqual([x.tick for x in lines if x.kind=='measure'], [0,250,610])
        self.assertEqual([x.tick for x in lines if x.kind=='beat'], [120,240,430])
        self.assertEqual([x.measure_number for x in lines if x.kind=='measure'], [1,2,None])

    def test_fractional_subdivision(self):
        lines = self.grid(3,8,ppqn=5,total=8).visible_lines(0,8)
        self.assertEqual(lines[1].tick,F(5,4))
        self.assertIn(F(15,2),[x.tick for x in lines if x.kind=='measure'])

    def test_no_subdivisions(self):
        lines = self.grid(6,8,total=360).visible_lines(0,360,subdivisions=False)
        self.assertEqual([x.tick for x in lines],[0,180,360])

    def test_closed_window_and_shared_boundary(self):
        grid = self.grid(total=960)
        self.assertEqual([x.tick for x in grid.visible_lines(479,480)],[480])
        self.assertEqual(grid.visible_lines(480,480)[0].measure_number,2)
        self.assertEqual([x.tick for x in grid.visible_lines(61,180)],[120,180])
        self.assertEqual(grid.visible_lines(3,2),())
        self.assertEqual(grid.visible_lines(-20,-1),())
        self.assertEqual(grid.visible_lines(961,1000),())

    def test_empty_and_partial_terminal(self):
        lines = self.grid(total=0).visible_lines(0,0)
        self.assertEqual(len(lines),1)
        self.assertEqual(lines[0].measure_number,1)
        lines = self.grid(total=125).visible_lines(0,500)
        self.assertEqual([x.tick for x in lines],[0,60,120,125])
        self.assertIsNone(lines[-1].measure_number)

    def test_long_score_window(self):
        grid = self.grid(total=480*10000)
        lines = grid.visible_lines(480*9000+10,480*9000+130)
        self.assertEqual([x.tick for x in lines],[480*9000+60,480*9000+120])
        self.assertEqual(lines[-1].measure_number,9001)
