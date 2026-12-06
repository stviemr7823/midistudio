import unittest
from types import SimpleNamespace as N
from midi_studio.score.melodic_organization import continuing_passages, short_motives
from midi_studio.engine.theory_report import melodic_organization_lines


def fixture(pitches, duration=480, starts=None):
    if starts is None: starts=[i*duration for i in range(len(pitches))]
    events=[N(pitch=p,start_tick=t,end_tick=t+duration,duration_ticks=duration,source_index=i) for i,(p,t) in enumerate(zip(pitches,starts))]
    notes=[dict(pitch=e.pitch,channel=0,start_tick=e.start_tick,duration_ticks=e.duration_ticks,bar=e.start_tick//1920) for e in events]
    return N(sequences=[N(events=events,channel=0,identity=0)]),notes

class MusicalOrganizationTests(unittest.TestCase):
    def test_lyrical(self):
        mono,notes=fixture([60,62,64,65,67,69,67,65,64,62,60])
        lines,figures,counts=continuing_passages(mono,notes,480)
        self.assertEqual(len(lines),1)
        self.assertEqual(lines[0]['contour'],'arch')
        self.assertEqual(lines[0]['stepwise_share'],1)
        self.assertFalse(figures)
    def test_figuration(self):
        mono,notes=fixture([60,62]*8,60)
        lines,figures,_=continuing_passages(mono,notes,480)
        self.assertFalse(lines)
        self.assertEqual(len(figures),1)
    def test_separated_motives_not_long_line(self):
        mono,notes=fixture([67,67,67,63]*3,120,[i*1920+j*120 for i in range(3) for j in range(4)])
        lines,figures,_=continuing_passages(mono,notes,480)
        self.assertFalse(lines or figures)
    def test_short_motive(self):
        mono,notes=fixture([67,67,67,63,69,69,69,65,71,71,71,67],120,[i*1920+j*120 for i in range(3) for j in range(4)])
        rows=short_motives(N(monophonic=mono),notes,480)
        self.assertTrue(any(r["length"]==4 and r["independent"]==3 and r["examples"][0]["pitches"]==[67,67,67,63] for r in rows))
        text=" ".join(melodic_organization_lines(dict(motives=rows,passages=[],figurations=[]),{}))
        self.assertIn("3 independent occurrences",text)
    def test_legacy_report(self):
        self.assertEqual(melodic_organization_lines(None,{}),[])
    def test_empty_report(self):
        text=' '.join(melodic_organization_lines(dict(motives=[],passages=[],figurations=[]),{}))
        self.assertIn('does not establish their absence',text)
    def test_report_passage(self):
        mono,notes=fixture([60,62,64,65,67,69,67,65,64,62,60])
        lines,figures,_=continuing_passages(mono,notes,480)
        text=' '.join(melodic_organization_lines(dict(motives=[],passages=lines,figurations=figures),{}))
        self.assertIn('arch-shaped',text)
        self.assertIn('predominantly conjunct motion',text)
