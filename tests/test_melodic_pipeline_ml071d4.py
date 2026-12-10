import csv, os, unittest, io, json
from pathlib import Path
from dataclasses import replace
from collections import Counter
import mido
from midi_studio.score.melodic.pipeline import analyze_melodic
from midi_studio.score.melodic.union import analyze_union
from midi_studio.score.melodic.transfer import analyze_transfer

class PipelineTests(unittest.TestCase):
    def test_frozen(self):
        for name, counts in dict(symphony=(10953,2612,1218,27,108),sonata=(1154,0,411,0,0),bach=(4225,283,1332,2,12),quartet=(5478,271,896,16,56)).items():
            with self.subTest(name=name):
                base=Path(os.environ['ML07_FIXTURES'])/name
                data=next(base.glob('*.mid')).read_bytes()
                e=analyze_melodic(data,allow_reference_correction=name=='quartet')
                self.assertEqual(e,analyze_melodic(data,allow_reference_correction=name=='quartet'))
                for folder,stage,fields in [('union',e.union,['note_evidence']),('final',e.final,['note_evidence','transfers'])]:
                    for key in fields:
                        with (base/folder/(key+'.csv')).open(newline='') as f: expected=list(csv.DictReader(f))
                        actual=[{k:str(v) for k,v in row.items()} for row in getattr(stage,key)]
                        self.assertEqual(len(expected),len(actual),key)
                        for i,(a,b) in enumerate(zip(expected,actual)): self.assertEqual(a,b,f'{folder}/{key} row {i}')
                labels=Counter(x['label'] for x in e.final.note_evidence)
                before={x['note_id']:x for x in e.union.note_evidence}
                after={x['note_id']:x for x in e.final.note_evidence}
                self.assertEqual(list(before),list(after)); self.assertEqual(set(before),{x['id'] for x in e.source.notes})
                promoted={i for i in before if before[i]['label']!=after[i]['label']}
                self.assertEqual((len(after),labels['supported_melodic'],labels['possible_melodic'],len(e.final.transfers),len(promoted)),counts)
                for i in promoted:
                    self.assertEqual((before[i]['label'],after[i]['label']),('unclassified','possible_melodic'))
                for tr in e.final.transfers:
                    for i in json.loads(tr['donor_notes']): self.assertEqual(before[i]['label'],'supported_melodic')
    def test_empty_and_mismatch(self):
        midi=mido.MidiFile(); midi.add_track(); b=io.BytesIO(); midi.save(file=b)
        e=analyze_melodic(b.getvalue())
        self.assertEqual((e.union.note_evidence,e.final.note_evidence,e.final.transfers),([],[],[]))
        with self.assertRaises(ValueError): analyze_union(e.source,e.consolidation,replace(e.refinement,source_sha256='wrong'))
        with self.assertRaises(ValueError): analyze_transfer(e.recurrence,e.consolidation,replace(e.union,source_sha256='wrong'))
if __name__=='__main__': unittest.main()
