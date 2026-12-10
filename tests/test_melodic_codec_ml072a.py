import unittest, os, io, json, hashlib
from pathlib import Path
from dataclasses import replace
import mido
from midi_studio.score.melodic.pipeline import analyze_melodic
from midi_studio.engine.melodic_codec import encode_melodic, decode_melodic
from midi_studio.engine.evidence_store import canonical_json

class CodecTests(unittest.TestCase):
    def check(self,data,correction=False):
        sha=hashlib.sha256(data).hexdigest()
        e=analyze_melodic(data,allow_reference_correction=correction)
        records=encode_melodic(e,sha)
        restored=[replace(r,payload=json.loads(canonical_json(r.payload))) for r in records]
        self.assertEqual(e,decode_melodic(restored,sha))
        self.assertEqual(records,encode_melodic(e,sha))
        self.assertEqual(len(records),len({r.record_id for r in records}))
        print('CODEC',sha,'records',len(records),'payload_bytes',sum(len(canonical_json(r.payload).encode()) for r in records),flush=True)
        with self.assertRaises(ValueError): decode_melodic(restored[:-1],sha)
        with self.assertRaises(ValueError): decode_melodic(restored,'0'*64)
        with self.assertRaises(ValueError): decode_melodic([restored[0],*reversed(restored[1:])],sha)
        with self.assertRaises(ValueError): decode_melodic([replace(restored[0],payload={**restored[0].payload,'schema_version':99}),*restored[1:]],sha)
        with self.assertRaises(ValueError): decode_melodic([restored[0],replace(restored[1],payload={'corruption':True}),*restored[2:]],sha)
    def test_frozen(self):
        for name in ('symphony','sonata','bach','quartet'):
            with self.subTest(name=name): self.check(next((Path(os.environ['ML07_FIXTURES'])/name).glob('*.mid')).read_bytes(),name=='quartet')
    def test_empty_and_percussion(self):
        for drums in (False,True):
            m=mido.MidiFile(); t=m.add_track()
            if drums:
                t.append(mido.Message('note_on',channel=9,note=36,velocity=80)); t.append(mido.Message('note_off',channel=9,note=36,time=120))
            b=io.BytesIO(); m.save(file=b); self.check(b.getvalue())
