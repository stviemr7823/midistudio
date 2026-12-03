import json
import tempfile
import unittest
from pathlib import Path
from midi_studio.score.musical_reference import (DEFAULT_LIBRARY, load_reference_library, validate, EvidenceObservation, EvidenceState)

class MusicalReferenceTests(unittest.TestCase):
    def setUp(self):
        self.data=json.loads(DEFAULT_LIBRARY.read_text())
    def test_library(self):
        lib=load_reference_library()
        self.assertEqual(len(lib.profiles),43)
        self.assertEqual(lib.version,'1.0.0')
        self.assertEqual(len(lib.sha256),64)
        self.assertIsNone(lib.get('not_present'))
    def test_immutable(self):
        lib=load_reference_library()
        with self.assertRaises(TypeError): lib.profiles['x']=None
        with self.assertRaises(TypeError): lib.get('binary')['name']='x'
    def test_duplicate_id(self):
        self.data['profiles'].append(self.data['profiles'][0])
        with self.assertRaises(ValueError): validate(self.data)
    def test_bad_reference(self):
        self.data['profiles'][0]['related_profiles']=['missing']
        with self.assertRaises(ValueError): validate(self.data)
    def test_bad_scope(self):
        self.data['profiles'][0]['scope']=['unknown']
        with self.assertRaises(ValueError): validate(self.data)
    def test_unknown_field(self):
        self.data['profiles'][0]['expression']='True'
        with self.assertRaises(ValueError): validate(self.data)
    def test_duplicate_json_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'library.json'; p.write_text('{"schema_version":1,"schema_version":1}')
            with self.assertRaisesRegex(ValueError,'Duplicate JSON key'): load_reference_library(p)
    def test_evidence_states(self):
        for state in EvidenceState:
            item=EvidenceObservation('meter.declared',state,'composition','Test observation',('measure_map',))
            self.assertEqual(item.state,state)
    def test_provenance_required(self):
        with self.assertRaises(ValueError): EvidenceObservation('meter.declared',EvidenceState.SUPPORTED,'composition','test')
    def test_local_bounds(self):
        for bounds in [(None,None),(4,3),(0,1),(1,None)]:
            with self.assertRaises(ValueError): EvidenceObservation('rhythm.cell_recurrence',EvidenceState.INCONCLUSIVE,'passage','test',(),*bounds)
        self.assertEqual(EvidenceObservation('rhythm.cell_recurrence',EvidenceState.SUPPORTED,'passage','test',('cell:1',),1,4).end_bar,4)
    def test_custom_library(self):
        self.data['library_version']='1.1.0'
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'library.json'; p.write_text(json.dumps(self.data))
            self.assertEqual(load_reference_library(p).version,'1.1.0')
