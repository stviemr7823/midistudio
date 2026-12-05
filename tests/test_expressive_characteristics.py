import unittest
import json
from midi_studio.score.expressive_characteristics import tempo_candidates, dynamics_candidates, compact_selection, expressive_characteristics
def tempo(values, times=None):
    times=times if times is not None else list(range(0,len(values)*2,2))
    return tempo_candidates([{'tick':t*480,'bpm':v} for t,v in zip(times,values)], [{'start_tick':0,'end_tick':480*(max(times)+4)}],480)


def dynamics(values):
    return dynamics_candidates([{'measure':{'bar_1':i+1},'channels':{0:{'attacks':4,'velocity_sum':v*4}} if v is not None else {}} for i,v in enumerate(values)])[0]

class Controls(unittest.TestCase):
    def test_tempo(self):
        for name,values,times,expected in [
            ('stable',[100]*5,None,(0,0)),('accelerando',[100,104,108,112],None,(1,0)),
            ('ritardando',[120,115,110,105],None,(1,0)),('abrupt',[100,125,125],None,(0,1)),
            ('oscillation',[100,108,100,108,100],None,(0,0)),('short',[100,104,108,112],[0,1,2,3],(0,0)),
            ('sparse',[100,104,108,112],[0,8,16,24],(0,0)),('duplicate',[100,150,104,108,112],[0,2,2,4,6],(1,0)),
            ('mild deviation',[100,104,103,109,114],None,(1,0))]:
            with self.subTest(name=name):
                r=tempo(values,times); print(name,json.dumps(r)); self.assertEqual((len(r['trends']),len(r['abrupt'])),expected)
    def test_dynamics(self):
        for name,values,expected in [('stable',[70]*5,(0,0)),('crescendo',[60,65,70,75],(1,0)),
            ('diminuendo',[90,85,80,75],(1,0)),('contrast',[60,61,81,80],(0,1)),
            ('irregular',[70,80,70,80,70],(0,0)),('gap',[60,65,None,70,75],(0,0)),
            ('deviation',[60,65,64,70,76],(1,0))]:
            with self.subTest(name=name):
                r=dynamics(values); print(name,json.dumps(r)); self.assertEqual((len(r['trends']),len(r['contrasts'])),expected)
    def test_channel_independence(self):
        rows=[{'measure':{'bar_1':i+1},'channels':{0:{'attacks':4,'velocity_sum':240+20*i},1:{'attacks':4,'velocity_sum':360},9:{'attacks':4,'velocity_sum':240+20*i}}} for i in range(4)]
        r=dynamics_candidates(rows); self.assertEqual(len(r[0]['trends']),1); self.assertEqual(r[1]['trends'],[]); self.assertNotIn(9,r)


class IntegrationControls(unittest.TestCase):
    def test_empty_source(self):
        from types import SimpleNamespace as S
        source = S(measure_map=S(measures=[]), notes=[], tempo_map=[], ticks_per_beat=480, channel_programs={}, errors=[])
        result = expressive_characteristics(source)
        self.assertEqual(result['tempo_trends'], [])
        self.assertEqual(result['dynamic_trends'], [])
        self.assertEqual(result, json.loads(json.dumps(result)))

    def test_native_records(self):
        from dataclasses import dataclass
        from types import SimpleNamespace as S
        @dataclass
        class Measure:
            start_tick: int
            end_tick: int
        @dataclass
        class Tempo:
            tick: int
            bpm: float
        source = S(measure_map=S(measures=[Measure(i*1920,(i+1)*1920) for i in range(4)]),
            notes=[dict(start_tick=i*1920+j*480,channel=0,velocity=60+i*5) for i in range(4) for j in range(2)],
            tempo_map=[Tempo(i*960,100+i*4) for i in range(4)], ticks_per_beat=480,
            channel_programs={0:0}, errors=['zero_duration_note: test'])
        result = expressive_characteristics(source)
        self.assertEqual(len(result['tempo_trends']),1)
        self.assertEqual(len(result['dynamic_trends']),1)
        self.assertEqual(result['dynamic_trends'][0]['start'],1)
        self.assertEqual(result['dynamic_trends'][0]['end'],4)
        self.assertNotIn('profile',result['dynamic_trends'][0])
        self.assertEqual(result['extraction_error_types'],{'zero_duration_note':1})
        self.assertEqual(result,json.loads(json.dumps(result)))
