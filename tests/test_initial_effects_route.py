import mido
import pytest
from midi_studio.midi.inspection.controller_route import unique_channel_route


def test_single_route():
    midi = mido.MidiFile(type=1)
    midi.add_track()
    track = midi.add_track()
    track.append(mido.MetaMessage('midi_port', port=2))
    track.append(mido.Message('note_on', channel=3, note=60))
    assert unique_channel_route(midi, 3) == dict(track_index=1, channel=3, midi_port=2)


@pytest.mark.parametrize('mode', ['tracks', 'ports', 'absent'])
def test_ambiguous_or_missing(mode):
    midi = mido.MidiFile(type=1)
    track = midi.add_track()
    track.append(mido.Message('note_on', channel=3))
    if mode == 'tracks':
        track = midi.add_track()
    elif mode == 'ports':
        track.append(mido.MetaMessage('midi_port', port=1))
    if mode != 'absent':
        track.append(mido.Message('control_change', channel=3, control=91))
    with pytest.raises(ValueError):
        unique_channel_route(midi, 4 if mode == 'absent' else 3)
