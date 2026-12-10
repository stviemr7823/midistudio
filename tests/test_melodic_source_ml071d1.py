import csv
import io
import json
import os
import unittest
from pathlib import Path
import mido
from midi_studio.score.melodic.source import analyze_source

class SourceTests(unittest.TestCase):
    def test_frozen(self):
        root = os.environ.get('ML07_FIXTURES')
        if not root:
            self.skipTest('ML07_FIXTURES not set')
        for name in ('symphony','sonata','bach','quartet'):
            with self.subTest(name=name):
                base=Path(root)/name
                src=next(base.glob('*.mid'))
                expected=json.loads((base/'source/summary.json').read_text())
                args=dict(expected_sha256=expected['source_sha256'],allow_reference_correction=name=='quartet')
                data=src.read_bytes(); result=analyze_source(data,**args)
                self.assertEqual(result,analyze_source(data,**args))
                for table in ('notes','beats','beat_parts','measures','measure_parts','opening_probe'):
                    with (base/'source'/f'{table}.csv').open(newline='') as f:
                        rows=list(csv.DictReader(f))
                    actual=[{k:str(v) for k,v in row.items()} for row in getattr(result,table)]
                    self.assertEqual(len(rows),len(actual),table)
                    for i,(a,b) in enumerate(zip(rows,actual)):
                        self.assertEqual(a,b,f'{table} row {i}')
                for table in ('parts','program_changes','pairing_diagnostics'):
                    p=base/'source'/f'{table}.json'
                    if p.exists():
                        expected_table=json.loads(p.read_text())
                        if table=='pairing_diagnostics': expected_table.setdefault('analytical_corrections',[])
                        self.assertEqual(expected_table,getattr(result,table),table)
                for k,v in expected.items():
                    if k!='qualified_note_records_checked': self.assertEqual(v,result.summary[k],k)
                if name=='quartet':
                    with self.assertRaises(ValueError): analyze_source(data)
    def midi(self, messages):
        mf=mido.MidiFile(ticks_per_beat=120); tr=mf.add_track(); tr.extend(messages)
        f=io.BytesIO(); mf.save(file=f); return f.getvalue()
    def test_empty(self):
        r=analyze_source(self.midi([])); self.assertEqual(r.notes,[]); self.assertEqual(r.summary['status'],'EMPTY_SOURCE')
    def test_overlap_program_drums(self):
        M=mido.Message
        r=analyze_source(self.midi([M('program_change',program=12),M('note_on',note=60,velocity=70),M('program_change',program=14,time=10),M('note_on',note=60,velocity=80),M('note_off',note=60,time=20),M('note_on',note=60,velocity=0,time=10),M('note_on',channel=9,note=36),M('note_off',channel=9,note=36,time=10)]))
        self.assertEqual([(n['program'],n['duration']) for n in r.notes],[(12,30),(14,30),(0,10)])
        self.assertEqual(r.pairing_diagnostics['overlap_count'],1); self.assertTrue(r.parts['0:9']['gm_drum_channel'])
    def test_invalid(self):
        with self.assertRaises(ValueError): analyze_source(self.midi([mido.Message('note_on',note=60)]))
        with self.assertRaises(ValueError): analyze_source(self.midi([]),expected_sha256='bad')

if __name__=='__main__': unittest.main()
