import unittest
import tempfile
from pathlib import Path
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from midi_studio.ui.audio_effects import AudioEffectsDialog, load_config, save_config, KEY
from midi_studio.playback.ladspa_config import EffectsConfig

class AudioEffectsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.settings=QSettings(str(Path(self.tmp.name)/"test.ini"),QSettings.Format.IniFormat)
    def test_default(self):
        self.assertEqual(load_config(self.settings),EffectsConfig())
    def test_persistence(self):
        c=EffectsConfig(("hp20","fast"),"gverb",(("hp20","Cutoff Frequency",25),),.75)
        save_config(self.settings,c); self.assertEqual(load_config(self.settings),c)
    def test_invalid(self):
        self.settings.setValue(KEY,"invalid"); self.assertRaises(ValueError,load_config,self.settings)
    def test_dialog_neutral_eq(self):
        d=AudioEffectsDialog(settings=self.settings); self.addCleanup(d.close)
        d.checks["eq"].setChecked(True)
        c=d.configuration(); self.assertEqual(c.chain,("eq",))
        self.assertTrue(all(v==0 for k,p,v in c.controls if "gain" in p))
        d.save(); self.assertEqual(load_config(self.settings),c)
    def test_cancel_does_not_save(self):
        d=AudioEffectsDialog(settings=self.settings); self.addCleanup(d.close)
        d.checks["hp20"].setChecked(True); d.reject()
        self.assertEqual(load_config(self.settings),EffectsConfig())

    def test_default_settings_identity(self):
        from unittest.mock import patch
        from midi_studio.ui import audio_effects
        with patch.object(audio_effects, "QSettings", return_value=self.settings) as factory:
            d=AudioEffectsDialog(); self.addCleanup(d.close)
            factory.assert_called_once_with("midi_studio", "midi_studio")
            self.assertIs(d.settings,self.settings)
    def test_shared_settings_roundtrip(self):
        d=AudioEffectsDialog(settings=self.settings); self.addCleanup(d.close)
        d.reverb.setCurrentIndex(d.reverb.findData("gverb"))
        d.checks["sc4"].setChecked(True)
        expected=d.configuration(); d.save()
        second=QSettings(self.settings.fileName(),QSettings.Format.IniFormat)
        self.assertEqual(load_config(second),expected)
    def test_save_error_details(self):
        from unittest.mock import Mock
        s=Mock(); s.status.return_value=QSettings.Status.AccessError
        s.fileName.return_value="/test/settings.ini"
        with self.assertRaisesRegex(OSError, "AccessError.*settings.ini"):
            save_config(s,EffectsConfig())
