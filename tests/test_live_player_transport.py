"""Transport state tests without native audio dependencies."""

import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from midi_studio.playback.live_player import (
    LiveFluidPlayer,
    FLUID_PLAYER_DONE,
)


class LivePlayerTransportTests(unittest.TestCase):

    def setUp(self):
        with patch.object(LiveFluidPlayer, "_init_library"):
            self.player = LiveFluidPlayer()

        self.lib = Mock()
        self.lib.fluid_synth_system_reset.return_value = 0
        self.lib.fluid_player_stop.return_value = 0
        self.lib.fluid_player_join.return_value = 0
        self.lib.fluid_player_add.return_value = 0
        self.lib.fluid_player_set_playback_callback.return_value = 0
        self.lib.fluid_player_play.return_value = 0
        self.lib.fluid_player_seek.return_value = 0
        self.lib.fluid_player_get_current_tick.return_value = 0
        self.lib.new_fluid_player.return_value = 101

        self.player._lib = self.lib
        self.player._settings = 99
        self.lib.new_fluid_audio_driver.return_value = 102
        self.player._synth = 100
        self.player._player = 101
        self.player._midi_path = Path("specimen.mid")
        self.player._retained_tick = 0

    def test_initial_play(self):
        self.player.play()

        self.assertTrue(self.player.is_playing)
        self.lib.fluid_player_seek.assert_not_called()
        self.lib.fluid_player_play.assert_called_once_with(101)

    def test_seek_before_play(self):
        self.player.seek(960)

        self.assertEqual(self.player.current_tick(), 960)
        self.lib.fluid_player_seek.assert_not_called()

        self.player.play()

        self.lib.fluid_player_seek.assert_called_once_with(
            101, 960
        )
        self.assertTrue(self.player.is_playing)

    def test_pause_resume(self):
        self.player.play()
        self.lib.fluid_player_get_current_tick.return_value = 480

        self.player.pause()

        self.assertFalse(self.player.is_playing)
        self.assertEqual(self.player.current_tick(), 480)

        self.player.play()

        self.lib.fluid_player_seek.assert_called_once_with(
            101, 480
        )
        self.assertTrue(self.player.is_playing)

    def test_seek_while_paused(self):
        self.player.play()
        self.player.pause()
        self.player.seek(1440)

        self.assertEqual(self.player.current_tick(), 1440)

        self.player.play()

        self.lib.fluid_player_seek.assert_called_once_with(
            101, 1440
        )

    def test_stop_resets_position(self):
        self.player.seek(960)
        self.player.play()
        self.player.stop()

        self.assertFalse(self.player.is_playing)
        self.assertEqual(self.player.current_tick(), 0)

    def test_natural_end_resets_replay(self):
        self.player.seek(960)
        self.player.play()
        self.lib.fluid_player_get_status.return_value = (
            FLUID_PLAYER_DONE
        )

        self.assertTrue(self.player.poll_finished())
        self.assertFalse(self.player.is_playing)
        self.assertEqual(self.player.current_tick(), 0)

        self.lib.fluid_player_seek.reset_mock()

        self.player.play()

        self.assertTrue(self.player.is_playing)
        self.lib.fluid_player_seek.assert_not_called()

    def test_initial_seek_failure_prevents_play(self):
        self.player.seek(960)
        self.lib.fluid_player_seek.return_value = -1

        self.player.play()

        self.assertFalse(self.player.is_playing)
        self.assertEqual(self.player.current_tick(), 960)
        self.lib.fluid_player_play.assert_not_called()

    def test_native_play_failure(self):
        self.player.seek(960)
        self.lib.fluid_player_play.return_value = -1

        self.player.play()

        self.assertFalse(self.player.is_playing)
        self.assertEqual(self.player.current_tick(), 960)


    def test_restart_resets_state(self):
        self.player.play()
        self.player.stop()
        self.lib.fluid_synth_system_reset.reset_mock()
        self.player.play()
        self.assertTrue(self.player.is_playing)
        self.lib.fluid_synth_system_reset.assert_called_once_with(100)

    def test_resume_does_not_reset_state(self):
        self.player.play()
        self.lib.fluid_player_get_current_tick.return_value = 480
        self.player.pause()
        self.lib.fluid_synth_system_reset.reset_mock()
        self.player.play()
        self.assertTrue(self.player.is_playing)
        self.lib.fluid_synth_system_reset.assert_not_called()


if __name__ == "__main__":
    unittest.main()
