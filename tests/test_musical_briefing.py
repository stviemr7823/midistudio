import unittest
from copy import deepcopy
from unittest.mock import patch
import json
from test_attack_representation import make
from midi_studio.engine.musical_briefing import prepare_musical_briefing, build_briefing


def fixture():
    notes, mapping = make([(ch,p+12*ch,base+i*96,32) for base in (0,384,768) for ch in (0,1) for i,p in enumerate((67,67,67,63))],192)
    candidate = {'tonic':'C','mode':'minor','correlation':.9}
    e = {'source':{'source_name':'test.mid','midi_sha256':'a'*64,'measure_count':len(mapping.measures)}, 'channels':{'0':{'gm_name':'Piano'},'1':{'gm_name':'Piano'}}, 'global_tonality':{'candidates':[candidate]},'tonal_windows':[{'start_measure':1,'end_measure':1,'status':'interpreted','candidates':[candidate]},{'start_measure':1,'end_measure':2,'status':'interpreted','candidates':[candidate]}], 'additional_theory':{},'chronology':{'tempo_map':[],'time_signatures':[],'key_signatures':[]},'extraction_errors':[],'limitations':[]}
    return e,notes,mapping


class MusicalBriefingTests(unittest.TestCase):
    def test_preparation(self):
        e,n,m = fixture()
        original = deepcopy(e)
        a = prepare_musical_briefing(e,n,m,None,())
        self.assertEqual(e,original)
        self.assertEqual(a,prepare_musical_briefing(e,n,m,None,()))
        json.dumps(a,allow_nan=False)
        self.assertIn('staccato',a['summary'])
        self.assertIn('major third',a['summary'])
        self.assertLessEqual(len(a['evidence']['motivic']['families']),12)
    def test_identity(self):
        e,n,m = fixture()
        with self.assertRaises(ValueError):
            build_briefing(e,{'source':'test.mid','sha256':'b'*64})
    def test_tonal_runs(self):
        e,n,m = fixture()
        a = prepare_musical_briefing(e,n,m,None,())['briefing']
        self.assertEqual(len(a['tonal_runs']),1)
        self.assertEqual(a['tonal_runs'][0][a['tonal_run_columns'].index('window_count')],2)
        self.assertEqual(a['channels'][0]['display_channel'],1)
    def test_shared_representation(self):
        e,n,m = fixture()
        from midi_studio.engine import musical_briefing as b
        with patch.object(b,'build_attack_representation',wraps=b.build_attack_representation) as call:
            prepare_musical_briefing(e,n,m,None,())
        call.assert_called_once()
    def test_observation_refs(self):
        e,n,m = fixture()
        result = prepare_musical_briefing(e,n,m,None,())
        retained = result['evidence']
        for row in retained['observations']['observations']:
            for ref in row['refs']:
                target = retained
                for part in ref.split('/'):
                    target = target[int(part)] if isinstance(target,list) else target[part]
                self.assertIsNotNone(target)
    def test_empty_observations(self):
        e,n,m = fixture()
        b = build_briefing(e,{'source':'test.mid','sha256':'a'*64,'observations':[],'limitations':[]})
        self.assertEqual(b['observations'],[])

    def test_production_entry_point(self):
        import importlib.util
        import tempfile
        from pathlib import Path
        from midi_studio.score.instrument_profiles import _BUNDLED_PROFILES_PATH
        if not importlib.util.find_spec('music21') or not _BUNDLED_PROFILES_PATH.is_file():
            self.skipTest('Full production resources unavailable')
        from test_theory_report import make_fixture
        from midi_studio.engine import theory_pipeline as p
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'fixture.mid'
            make_fixture(path)
            original = p.analyze_theory(path)
            with patch.object(p,'extract_midi',wraps=p.extract_midi) as extract, patch.object(p,'analyze_global',wraps=p.analyze_global) as overall, patch.object(p,'analyze_windows',wraps=p.analyze_windows) as windows:
                result = p.analyze_theory(path,include_briefing=True)
            extract.assert_called_once()
            overall.assert_called_once()
            windows.assert_called_once()
            prep = result.pop('musical_preparation')
            self.assertEqual(original,result)
            self.assertIn('tempo_summary',prep['briefing'])
            self.assertTrue(prep['summary'].startswith('# Musical summary'))
            json.dumps(prep,allow_nan=False)

    def test_structured_tempo_and_selection(self):
        e,n,m = fixture()
        e['source']['ticks_per_beat'] = 192
        e['measure_evidence'] = [{'start_tick':0,'end_tick':768,'meter':[4,4],'measure':1}]
        e['chronology']['tempo_map'] = [{'tick':0,'bpm':120.0}]
        e['additional_theory']['structural_boundaries'] = [{'bar_1':i} for i in range(1,21)]
        a = prepare_musical_briefing(e,n,m,None,())
        self.assertEqual(a['briefing']['tempo_summary']['prevailing'],120)
        self.assertIn('Allegretto',a['summary'])
        selected = a['briefing']['selected_evidence']['structural_boundaries']
        self.assertEqual(selected['available'],20)
        self.assertEqual(len(selected['examples']),8)
        self.assertEqual(selected['examples'][0]['bar_1'],1)
        self.assertEqual(selected['examples'][-1]['bar_1'],20)

    def test_pedal_projection(self):
        from test_pedal_qualification import tonal
        e,_,_ = fixture()
        n,m = make([(0,44,0,480),(0,56,0,480),(0,64,0,120),(0,65,120,120),(0,66,240,120)])
        result = prepare_musical_briefing(e,n,m,tonal(),())
        observations = result['briefing']['observations']
        self.assertTrue(any('dominant pedal candidate' in o['text'] and o['octaves']==[56] for o in observations if o['kind']=='bass'))
        self.assertIn('dominant pedal candidate',result['summary'])

    def test_reporting_compaction(self):
        from midi_studio.engine.musical_briefing import compact_reporting_view, measure_ranges
        self.assertEqual(measure_ranges([1,2,3,8,10,11]), '1–3, 8, 10–11')
        e,n,m = fixture()
        e['additional_theory']['melodic_organization'] = {'passages':[{'channel':1,'start_measure':1,'end_attack_measure':2,'examples':[{'source_index':i} for i in range(100)]}]}
        a = prepare_musical_briefing(e,n,m,None,())
        self.assertNotIn('examples',a['briefing']['selected_evidence']['melodic_organization']['passages']['examples'][0])
        self.assertEqual(a['briefing']['format'],'musical-briefing-v2')
        self.assertEqual(len(e['additional_theory']['melodic_organization']['passages'][0]['examples']),100)
