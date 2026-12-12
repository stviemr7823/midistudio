import pytest
from test_midi_controller_insert import fixture
from midi_studio.midi.inspection.controller_destinations import insertion_plans

@pytest.mark.parametrize('tick,track', [(0,0),(120,1),(480,1)])
def test_split_track(tick,track):
    plans = insertion_plans(fixture(), channel=2, midi_port=0, controller=91, value=40, tick=tick)
    assert len(plans)==1 and plans[0].track_index==track

def test_outside():
    with pytest.raises(ValueError):
        insertion_plans(fixture(), channel=2, midi_port=0, controller=91, value=40, tick=481)
