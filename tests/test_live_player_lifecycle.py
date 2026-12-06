"""FluidSynth resource ownership and allocation failures."""

import tempfile
import unittest

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from midi_studio.playback.live_player import LiveFluidPlayer


class LivePlayerLifecycleTests(unittest.TestCase):

    def setUp(self):
        with patch.object(LiveFluidPlayer, "_init_library"):
            self.player = LiveFluidPlayer()

        self.lib = Mock()
        self.player._lib = self.lib

        self.lib.fluid_settings_setstr.return_value = 0
        self.lib.fluid_settings_setnum.return_value = 0
        self.lib.fluid_settings_setint.return_value = 0
        self.lib.new_fluid_settings.return_value = 11
        self.lib.new_fluid_synth.return_value = 22
        self.lib.new_fluid_audio_driver.return_value = 33
        self.lib.new_fluid_player.return_value = 44

        self.lib.fluid_synth_sfload.return_value = 1
        self.lib.fluid_synth_system_reset.return_value = 0
        self.lib.fluid_player_stop.return_value = 0
        self.lib.fluid_player_join.return_value = 0
        self.lib.fluid_player_add.return_value = 0
        self.lib.fluid_player_set_playback_callback.return_value = 0

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        sf = Path(self.tmp.name) / "test.sf2"
        sf.touch()

        self.config = SimpleNamespace(
            soundfonts=[str(sf)],
            sample_rate=44100,
            polyphony=256,
            bank_mode="gm",
        )

        self.midi = Path(self.tmp.name) / "test.mid"

    def construct(self):
        with patch.object(
            self.player, "apply_synth_config"
        ):
            return self.player._ensure_synth(self.config)

    def assert_empty(self):
        for name in (
            "_settings", "_synth",
            "_driver", "_player"
        ):
            self.assertIsNone(
                getattr(self.player, name), name
            )

    def test_null_settings(self):
        self.lib.new_fluid_settings.return_value = None

        self.assertFalse(self.construct())
        self.assert_empty()

        self.lib.new_fluid_synth.assert_not_called()
        self.lib.delete_fluid_settings.assert_not_called()

    def test_null_synth(self):
        self.lib.new_fluid_synth.return_value = None

        self.assertFalse(self.construct())
        self.assert_empty()

        self.lib.delete_fluid_settings.assert_called_once_with(11)
        self.lib.delete_fluid_synth.assert_not_called()
        self.lib.new_fluid_audio_driver.assert_not_called()

    def test_soundfont_failure(self):
        self.lib.fluid_synth_sfload.return_value = -1

        self.assertFalse(self.construct())
        self.assert_empty()

        self.lib.delete_fluid_synth.assert_called_once_with(22)
        self.lib.delete_fluid_settings.assert_called_once_with(11)

    def test_driver_failure(self):
        self.lib.new_fluid_audio_driver.return_value = None
        self.assertTrue(self.construct())
        self.assertFalse(self.player._create_player(self.midi))
        self.assertIsNone(self.player._driver)
        self.assertIsNone(self.player._player)
        self.assertEqual(self.player._synth, 22)
        self.player.shutdown()
        self.assert_empty()
        self.lib.delete_fluid_synth.assert_called_once_with(22)
        self.lib.delete_fluid_settings.assert_called_once_with(11)
        self.lib.delete_fluid_audio_driver.assert_not_called()

    def test_configuration_exception(self):
        self.lib.fluid_settings_setnum.side_effect = RuntimeError(
            "Injected settings error"
        )

        self.assertFalse(self.construct())
        self.assert_empty()

        self.lib.delete_fluid_settings.assert_called_once_with(11)

    def test_effect_configuration_exception(self):
        with patch.object(
            self.player, "apply_synth_config",
            side_effect=RuntimeError("Injected effect error")
        ):
            self.assertFalse(
                self.player._ensure_synth(self.config)
            )

        self.assert_empty()

        self.lib.delete_fluid_audio_driver.assert_not_called()
        self.lib.delete_fluid_synth.assert_called_once_with(22)
        self.lib.delete_fluid_settings.assert_called_once_with(11)

    def test_null_player(self):
        self.assertTrue(self.construct())

        self.lib.new_fluid_player.return_value = None

        self.assertFalse(self.player._create_player(self.midi))
        self.assertIsNone(self.player._player)

        self.lib.fluid_player_add.assert_not_called()
        self.lib.delete_fluid_player.assert_not_called()

        # Preserve usable synthesis environment.
        self.assertEqual(self.player._synth, 22)
        self.player.shutdown()

    def test_callback_failure(self):
        self.assertTrue(self.construct())

        self.lib.fluid_player_set_playback_callback.return_value = -1

        self.assertFalse(self.player._create_player(self.midi))
        self.assertIsNone(self.player._player)

        self.lib.delete_fluid_player.assert_called_once_with(44)
        self.lib.fluid_player_add.assert_not_called()

        self.player.shutdown()

    def test_midi_load_failure(self):
        self.assertTrue(self.construct())

        self.lib.fluid_player_add.return_value = -1

        self.assertFalse(self.player._create_player(self.midi))
        self.assertIsNone(self.player._player)

        self.lib.delete_fluid_player.assert_called_once_with(44)

        self.player.shutdown()

    def test_repeated_shutdown(self):
        self.assertTrue(self.construct())
        self.lib.new_fluid_audio_driver.return_value = 34
        self.assertTrue(self.player._create_player(self.midi))

        self.player.shutdown()
        self.player.shutdown()
        self.player.shutdown()

        self.assert_empty()

        self.lib.delete_fluid_player.assert_called_once_with(44)
        self.assertEqual(
            [c.args for c in self.lib.delete_fluid_audio_driver.call_args_list],
            [(34,)]
        )
        self.lib.delete_fluid_synth.assert_called_once_with(22)
        self.lib.delete_fluid_settings.assert_called_once_with(11)

    def test_replacement_order(self):
        self.assertTrue(self.construct())
        self.assertTrue(self.player._create_player(self.midi))
        self.lib.reset_mock()
        self.assertTrue(self.player._create_player(self.midi))
        names = [c[0] for c in self.lib.mock_calls]
        self.assertEqual(names[:5], [
            "fluid_player_stop", "fluid_player_join",
            "delete_fluid_audio_driver", "delete_fluid_player",
            "new_fluid_player",
        ])
        self.assertEqual(names[-1], "new_fluid_audio_driver")
        self.player.shutdown()

    def test_join_failure_retains_resources(self):
        self.assertTrue(self.construct())
        self.assertTrue(self.player._create_player(self.midi))
        self.lib.reset_mock()
        self.lib.fluid_player_join.return_value = -1
        self.assertFalse(self.player._create_player(self.midi))
        self.assertEqual(self.player._player, 44)
        self.assertEqual(self.player._driver, 33)
        self.lib.delete_fluid_player.assert_not_called()
        self.lib.delete_fluid_audio_driver.assert_not_called()
        self.lib.fluid_player_join.return_value = 0
        self.player.shutdown()

    def test_driver_recreation_failure(self):
        self.assertTrue(self.construct())
        self.lib.new_fluid_audio_driver.return_value = None
        self.assertFalse(self.player._create_player(self.midi))
        self.assertIsNone(self.player._player)
        self.assertIsNone(self.player._driver)
        self.assertEqual(self.player._synth, 22)
        self.lib.new_fluid_audio_driver.return_value = 34
        self.assertTrue(self.player._create_player(self.midi))
        self.player.shutdown()

    def test_recovery_after_failed_allocation(self):
        self.lib.new_fluid_synth.return_value = None

        self.assertFalse(self.construct())
        self.assert_empty()

        self.lib.new_fluid_synth.return_value = 22

        self.assertTrue(self.construct())
        self.assertEqual(self.player._synth, 22)

        self.player.shutdown()
        self.assert_empty()

    def test_no_initial_driver(self):
        self.assertTrue(self.construct())
        self.lib.new_fluid_audio_driver.assert_not_called()
        self.assertTrue(self.player._create_player(self.midi))
        self.lib.new_fluid_audio_driver.assert_called_once_with(11, 22)
        self.player.shutdown()

    def test_compatible_reuse(self):
        self.assertTrue(self.construct())
        self.config.polyphony = 128
        self.assertTrue(self.construct())
        self.lib.new_fluid_synth.assert_called_once()
        self.player.shutdown()

    def test_construction_identity_changes(self):
        with patch("midi_studio.playback.live_player.default_audio_driver", return_value="alsa") as driver:
            self.assertTrue(self.construct())
            for key, value in (("sample_rate", 48000), ("bank_mode", "gs"), ("polyphony", 512)):
                setattr(self.config, key, value)
                self.assertTrue(self.construct())
            driver.return_value = "pulseaudio"
            self.assertTrue(self.construct())
            self.assertEqual(self.lib.new_fluid_synth.call_count, 5)
            self.assertEqual(self.lib.delete_fluid_synth.call_count, 4)
            self.player.shutdown()

    def test_soundfont_stack_identity(self):
        self.assertTrue(self.construct())
        other = Path(self.tmp.name) / "other.sf2"
        other.touch()
        self.config.soundfonts.append(str(other))
        self.lib.fluid_synth_sfload.side_effect = [5, 9]
        self.assertTrue(self.construct())
        self.assertEqual(self.player._loaded_sfs, self.config.soundfonts)
        self.assertEqual(self.player._loaded_sf_ids, [5, 9])
        self.player.shutdown()
        self.assertEqual(self.player._loaded_sf_ids, [])

    def test_partial_stack_failure(self):
        other = Path(self.tmp.name) / "other.sf2"
        other.touch()
        self.config.soundfonts.append(str(other))
        self.lib.fluid_synth_sfload.side_effect = [1, -1]
        self.assertFalse(self.construct())
        self.assert_empty()
        self.assertEqual(self.player._loaded_sfs, [])
        self.assertEqual(self.player._loaded_sf_ids, [])
        self.assertIsNone(self.player._synth_identity)

    def test_setting_rejected(self):
        self.lib.fluid_settings_setnum.return_value = -1
        self.assertFalse(self.construct())
        self.assert_empty()
        self.lib.new_fluid_synth.assert_not_called()

    def test_rebuild_join_failure(self):
        self.assertTrue(self.construct())
        self.assertTrue(self.player._create_player(self.midi))
        self.config.sample_rate = 48000
        self.lib.fluid_player_join.return_value = -1
        self.assertFalse(self.construct())
        self.lib.delete_fluid_synth.assert_not_called()
        self.lib.new_fluid_synth.assert_called_once()
        self.lib.fluid_player_join.return_value = 0
        self.player.shutdown()


    def test_reset_after_quiescence(self):
        self.assertTrue(self.construct())
        self.assertTrue(self.player._create_player(self.midi))
        self.lib.reset_mock()
        self.assertTrue(self.player._create_player(self.midi, reset_state=True))
        names = [c[0] for c in self.lib.mock_calls]
        self.assertEqual(names[:6], [
            "fluid_player_stop", "fluid_player_join",
            "delete_fluid_audio_driver", "delete_fluid_player",
            "fluid_synth_system_reset", "new_fluid_player",
        ])
        self.lib.delete_fluid_synth.assert_not_called()
        self.player.shutdown()

    def test_reset_failure(self):
        self.assertTrue(self.construct())
        self.lib.fluid_synth_system_reset.return_value = -1
        self.assertFalse(self.player._create_player(self.midi, reset_state=True))
        self.lib.new_fluid_player.assert_not_called()
        self.lib.new_fluid_audio_driver.assert_not_called()
        self.assertEqual(self.player._synth, 22)
        self.lib.fluid_synth_system_reset.return_value = 0
        self.assertTrue(self.player._create_player(self.midi, reset_state=True))
        self.player.shutdown()

    def test_load_resets_state(self):
        self.assertTrue(self.construct())
        with patch.object(self.player, "apply_synth_config"):
            self.assertTrue(self.player.load_midi(self.midi, self.config))
        self.lib.fluid_synth_system_reset.assert_called_once_with(22)
        self.player.shutdown()


if __name__ == "__main__":
    unittest.main()
