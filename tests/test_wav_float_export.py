import struct, tempfile, unittest, wave
from pathlib import Path
from unittest.mock import Mock
import numpy as np
from midi_studio.audio.wav_io import read_wav_float64

class WavFormatTests(unittest.TestCase):
    def fixture(self, code, bits, raw):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        p=Path(tmp.name)/'test.wav'; align=2*bits//8
        fmt=struct.pack('<HHIIHH',code,2,44100,44100*align,align,bits)
        body=b'WAVEfmt '+struct.pack('<I',len(fmt))+fmt+b'JUNK'+struct.pack('<I',1)+b'x\0'+b'data'+struct.pack('<I',len(raw))+raw
        p.write_bytes(b'RIFF'+struct.pack('<I',len(body))+body); return p
    def test_pcm16(self):
        a,r=read_wav_float64(self.fixture(1,16,struct.pack('<hh',16384,-16384)))
        self.assertEqual(r,44100); np.testing.assert_allclose(np.asarray(a).ravel(),[.5,-.5],atol=1e-4)
    def test_pcm24(self):
        a,r=read_wav_float64(self.fixture(1,24,b'\x00\x00\x40\x00\x00\xc0'))
        self.assertEqual(r,44100); np.testing.assert_allclose(np.asarray(a).ravel(),[.5,-.5],atol=1e-4)
    def test_float32_overload(self):
        a,r=read_wav_float64(self.fixture(3,32,struct.pack('<ffff',1.5,-1.25,.5,-.5)))
        self.assertEqual(r,44100); self.assertEqual(a.shape,(2,2)); self.assertEqual(a.dtype,np.float64)
        np.testing.assert_array_equal(a,[[1.5,-1.25],[.5,-.5]])
    def test_float64(self):
        a,r=read_wav_float64(self.fixture(3,64,struct.pack('<dd',1.5,-.5)))
        np.testing.assert_array_equal(a,[[1.5,-.5]])
    def test_nonfinite(self):
        with self.assertRaises(wave.Error): read_wav_float64(self.fixture(3,32,struct.pack('<ff',float('nan'),0)))
    def test_truncated(self):
        p=self.fixture(3,32,struct.pack('<ff',1,0)); p.write_bytes(p.read_bytes()[:-2])
        with self.assertRaises(wave.Error): read_wav_float64(p)

class CompletionTests(unittest.TestCase):
    def test_diagnostic_failure_does_not_block_queue(self):
        from PySide6.QtCore import QCoreApplication
        from midi_studio.render.batch_runner import BatchRenderRunner, _QueuedJob
        from midi_studio.audio.models import RenderOptions
        app=QCoreApplication.instance() or QCoreApplication([])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.wav'; p.touch()
            r=BatchRenderRunner(); r._active_options=RenderOptions(); r._next_job=Mock()
            r.analyze_rendered_wav=Mock(side_effect=wave.Error('fixture failure'))
            completed=[]; logs=[]
            r.job_finished.connect(lambda *args: completed.append(args)); r.log_line.connect(logs.append)
            r._complete_job(_QueuedJob('a.mid',[],str(p),str(p)),True)
            r._next_job.assert_called_once(); self.assertEqual(completed,[('a.mid',True)])
            self.assertTrue(any('fixture failure' in x for x in logs))
