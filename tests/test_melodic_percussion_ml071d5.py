import io, json, unittest
import mido
from midi_studio.score.melodic.pipeline import analyze_melodic

class PercussionTests(unittest.TestCase):
    def check_case(self, channels):
        mid=mido.MidiFile(ticks_per_beat=480)
        for ch in channels:
            tr=mid.add_track()
            tr.append(mido.Message('program_change',channel=ch,program=47))
            for pitch in [60,64,67,60,64,67,60,64]*2:
                tr.append(mido.Message('note_on',channel=ch,note=pitch,velocity=70,time=0))
                tr.append(mido.Message('note_off',channel=ch,note=pitch,velocity=0,time=240))
        b=io.BytesIO(); mid.save(file=b); data=b.getvalue()
        e=analyze_melodic(data); self.assertEqual(e,analyze_melodic(data))
        drums={n['id'] for n in e.source.notes if n['channel']==9}
        pitched={n['id'] for n in e.source.notes if n['channel']!=9}
        self.assertEqual(len(drums),16*(9 in channels))
        self.assertEqual(len(pitched),16*sum(ch!=9 for ch in channels))
        self.assertEqual(e.presence.excluded_drums,len(drums))
        self.assertEqual({r['note_id'] for r in e.presence.note_membership},pitched)
        for stage in (e.consolidation,e.texture,e.refinement,e.union,e.final):
            rows=stage.note_evidence
            self.assertEqual(len(rows),len(drums|pitched))
            self.assertEqual({r['note_id'] for r in rows},drums|pitched)
            self.assertEqual({r['note_id'] for r in rows if r['label']=='excluded_percussion'},drums)
        for r in e.final.note_evidence:
            if r['note_id'] in drums:
                self.assertEqual(r['prior_label'],'excluded_percussion')
                self.assertEqual(r['melodic_origin'],'neither')
                self.assertEqual(json.loads(r['transfer_ids']),[])
                for key in ('figuration_evidence','bass_evidence','supported_motivic','selective_path','conflict'):
                    self.assertEqual(r[key],0)
        for r in e.recurrence.occurrences:
            for member in json.loads(r['members']): self.assertFalse(drums.intersection(member['note_ids']))
        for stage, fields in [(e.texture,('streams','links')),(e.refinement,('links','alternatives','paths'))]:
            for field in fields:
                for r in getattr(stage,field): self.assertFalse(drums.intersection(str(r.get('note_ids','')).split()+[r.get('from_id'),r.get('to_id')]))
        for r in e.final.transfers:
            for key in ('donor_notes','target_notes','promoted_notes'): self.assertFalse(drums.intersection(json.loads(r[key])))
        if not pitched:
            self.assertFalse(e.recurrence.occurrences or e.texture.streams or e.refinement.paths or e.final.transfers)
    def test_drums_only(self): self.check_case([9])
    def test_mixed(self): self.check_case([9,0])
    def test_timpani(self): self.check_case([0])
