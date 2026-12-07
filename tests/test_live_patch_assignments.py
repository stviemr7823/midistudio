import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from midi_studio.audio.patch_assignments import PatchAssignment, PatchAssignments
from midi_studio.playback.live_player import LiveFluidPlayer


class LivePatchTests(unittest.TestCase):
    def setUp(self):
        with patch.object(LiveFluidPlayer, '_init_library'):
            self.player = LiveFluidPlayer()
        self.lib = self.player._lib = Mock()
        self.player._synth = 22
        self.player._settings = 11
        for name in ('fluid_synth_program_select', 'fluid_synth_handle_midi_event',
                     'fluid_synth_system_reset', 'fluid_player_add',
                     'fluid_player_set_playback_callback', 'fluid_player_stop',
                     'fluid_player_join'):
            getattr(self.lib, name).return_value = 0
        self.lib.new_fluid_player.return_value = 33
        self.lib.new_fluid_audio_driver.return_value = 44
        self.player._resolved_patches = {0: (7, 0, 0), 1: (3, 0, 40)}

    def event(self, kind, ch=0, control=0):
        self.lib.fluid_midi_event_get_type.return_value = kind
        self.lib.fluid_midi_event_get_channel.return_value = ch
        self.lib.fluid_midi_event_get_control.return_value = control
        return self.player._playback_callback(22, 99)

    def test_program_and_bank_are_intercepted(self):
        for kind, control in ((0xC0, 0), (0xB0, 0), (0xB0, 32)):
            self.assertEqual(self.event(kind, control=control), 0)
        self.lib.fluid_synth_handle_midi_event.assert_not_called()

    def test_performance_events_pass(self):
        for kind, control in ((0x90, 0), (0x80, 0), (0xE0, 0), (0xB0, 7), (0xB0, 11), (0xB0, 64)):
            self.assertEqual(self.event(kind, control=control), 0)
        self.assertEqual(self.lib.fluid_synth_handle_midi_event.call_count, 6)
        self.lib.fluid_synth_program_select.assert_not_called()

    def test_unassigned_channel_passes(self):
        self.event(0xC0, ch=2)
        self.lib.fluid_synth_handle_midi_event.assert_called_once_with(22, 99)

    def test_empty_registry_preserves_program_changes(self):
        self.player._resolved_patches = {}
        self.event(0xC0)
        self.lib.fluid_synth_handle_midi_event.assert_called_once_with(22, 99)

    def test_muting(self):
        self.player._muted[0] = True
        self.event(0x90)
        self.lib.fluid_synth_handle_midi_event.assert_not_called()

    def test_sysex_restore(self):
        self.event(0xF0)
        self.lib.fluid_synth_handle_midi_event.assert_called_once_with(22, 99)
        self.lib.fluid_synth_program_select.assert_any_call(22, 0, 7, 0, 0)
        self.lib.fluid_synth_program_select.assert_any_call(22, 1, 3, 0, 40)

    def test_reset_and_recreation(self):
        self.assertTrue(self.player._create_player(Path('test.mid'), reset_state=True))
        names = [c[0] for c in self.lib.mock_calls]
        self.assertLess(names.index('fluid_synth_system_reset'), names.index('fluid_synth_program_select'))
        self.assertLess(names.index('fluid_synth_program_select'), names.index('new_fluid_player'))
        self.lib.fluid_synth_program_select.reset_mock()
        self.assertTrue(self.player._create_player(Path('test.mid')))
        self.assertEqual(self.lib.fluid_synth_program_select.call_count, 2)

    def test_selection_failure_blocks_creation(self):
        self.lib.fluid_synth_program_select.return_value = -1
        self.assertFalse(self.player._create_player(Path('test.mid')))
        self.lib.new_fluid_player.assert_not_called()

    def test_callback_failure_is_retained(self):
        self.lib.fluid_synth_program_select.return_value = -1
        self.assertEqual(self.event(0xF0), -1)
        self.assertIsNotNone(self.player._patch_error)
        self.lib.fluid_synth_handle_midi_event.reset_mock()
        self.assertEqual(self.event(0x90), -1)
        self.lib.fluid_synth_handle_midi_event.assert_not_called()

    def test_load_resolves_current_ids(self):
        from types import SimpleNamespace
        paths = ['piano.sf2', 'other.sf2']
        self.player._loaded_sfs = paths
        self.player._loaded_sf_ids = [9, 4]
        registry = PatchAssignments((PatchAssignment(0, paths[0], 0, 0),))
        with patch.object(self.player, '_ensure_synth', return_value=True):
            self.assertTrue(self.player.load_midi(Path('test.mid'), SimpleNamespace(soundfonts=paths), assignments=registry))
        self.assertEqual(self.player._resolved_patches, {0: (9, 0, 0)})

    def test_missing_stack_member_rejected(self):
        from types import SimpleNamespace
        registry = PatchAssignments((PatchAssignment(0, 'missing.sf2', 0, 0),))
        with patch.object(self.player, '_ensure_synth') as ensure:
            self.assertFalse(self.player.load_midi(Path('test.mid'), SimpleNamespace(soundfonts=['other.sf2']), assignments=registry))
            ensure.assert_not_called()

if __name__ == '__main__':
    unittest.main()
