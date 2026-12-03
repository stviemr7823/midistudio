import unittest
from copy import deepcopy
from midi_studio.score.measure_features import build_feature_records

def fixture():
    m=[dict(bar_1=1,start_tick='0',end_tick='192',numerator=1,denominator=4,partial=False)]
    g=dict(cells=[dict(bar_1=1,meter='1/4',start='0',end='192',partial=False)],rows=[dict(cell=0,channel=0,onsets=1,note_ticks='96',velocity_sum=80,onset_note_indices=[0],phases={'0':1},grid={'beat_start':1})],unsupported_measures=[],accepted=1,accounted_note_ticks='96')
    runs=[dict(start_tick=0,end_tick=96,pitch_classes=[0],run_index=0),dict(start_tick=96,end_tick=192,pitch_classes=[],run_index=1)]
    seq=[dict(events=[dict(start_tick=0,pitch=60,source_index=0)])]
    return m,g,runs,seq,[dict(tick=0,tempo_us=500000)]
class FeatureTests(unittest.TestCase):
    def test_accounting(self):
        r=build_feature_records(*fixture(),ppqn=192); self.assertEqual(r['summary']['source_attacks'],1); self.assertEqual(r['rows'][0]['silent_ticks'],96)
    def test_ppqn(self):
        r=build_feature_records(*fixture(),ppqn=96); self.assertEqual(r['rows'][0]['derived']['pitched_attacks_per_quarter'],.5)
    def test_missing_tonal(self):
        self.assertEqual(build_feature_records(*fixture(),ppqn=192)['rows'][0]['tonal_window_refs'],[])
    def test_preservation(self):
        f=fixture(); old=deepcopy(f); build_feature_records(*f,ppqn=192); self.assertEqual(f,old)
    def test_unsupported(self):
        f=fixture(); f[1]['unsupported_measures']=[1]
        with self.assertRaises(ValueError): build_feature_records(*f,ppqn=192)
    def test_incomplete_runs(self):
        f=fixture(); f[2].pop()
        with self.assertRaises(AssertionError): build_feature_records(*f,ppqn=192)
    def test_tempo(self):
        f=fixture(); f[4].append(dict(tick=96,tempo_us=1000000)); self.assertEqual(build_feature_records(*f,ppqn=192)['rows'][0]['derived']['tempo_us_mean'],750000)
