import csv,json,os,unittest
from pathlib import Path
from midi_studio.score.melodic.source import analyze_source
from midi_studio.score.melodic.presence import analyze_presence
from midi_studio.score.melodic.recurrence import analyze_recurrence
from midi_studio.score.melodic.consolidation import analyze_consolidation
from midi_studio.score.melodic.texture import analyze_texture
from midi_studio.score.melodic.refinement import analyze_refinement
class TextureTests(unittest.TestCase):
 def test_frozen(self):
  for name in ('symphony','sonata','bach','quartet'):
   with self.subTest(name=name):
    base=Path(os.environ['ML07_FIXTURES'])/name
    s=analyze_source(next(base.glob('*.mid')).read_bytes(),allow_reference_correction=name=='quartet')
    p=analyze_presence(s); r=analyze_recurrence(s,p); c=analyze_consolidation(s,p,r)
    x=analyze_texture(s,c); y=analyze_refinement(s,c,x)
    self.assertEqual(x,analyze_texture(s,c)); self.assertEqual(y,analyze_refinement(s,c,x))
    for folder,stage in [('texture',x),('refinement',y)]:
     for key,rows in vars(stage).items():
      if not isinstance(rows,list): continue
      with (base/folder/(key+'.csv')).open(newline='') as f: expected=list(csv.DictReader(f))
      actual=[{k:str(v) for k,v in row.items()} for row in rows]
      self.assertEqual(len(expected),len(actual),key)
      for i,(a,b) in enumerate(zip(expected,actual)): self.assertEqual(a,b,f'{folder}/{key} row {i}')
 def test_empty(self):
  import io,mido
  midi=mido.MidiFile(); midi.add_track(); buf=io.BytesIO(); midi.save(file=buf)
  s=analyze_source(buf.getvalue()); p=analyze_presence(s); r=analyze_recurrence(s,p); c=analyze_consolidation(s,p,r)
  x=analyze_texture(s,c); y=analyze_refinement(s,c,x)
  self.assertEqual((x.note_evidence,x.streams,x.links,y.note_evidence,y.links,y.alternatives,y.paths),([],[],[],[],[],[],[]))
  from dataclasses import replace
  with self.assertRaises(ValueError): analyze_texture(s,replace(c,source_sha256="wrong"))
  with self.assertRaises(ValueError): analyze_refinement(s,c,replace(x,source_sha256="wrong"))
if __name__=='__main__': unittest.main()
