from fractions import Fraction as F
from types import SimpleNamespace
import pytest
from midi_studio.midi.inspection.controller_position import locate, positions


def measure(start, end, n, d):
    return SimpleNamespace(start_tick=F(start), end_tick=F(end), numerator=n, denominator=d)


@pytest.mark.parametrize("ppqn,measures", [
    (192, [measure(0,1152,12,8), measure(1152,1248,3,4)]),
    (7, [measure(0,F(21,2),3,8), measure(F(21,2),25,4,4)]),
    (192, [measure(0,0,4,4)]),
    (1, [measure(0,1,8,32)]),
])
def test_exact_roundtrip(ppqn, measures):
    for tick in range(int(measures[-1].end_tick)+1):
        i, beat, offset = locate(measures, ppqn, tick)
        lo, hi = positions(measures[i], ppqn, terminal=i == len(measures)-1)[beat]
        assert lo + offset == tick <= hi


def test_boundary_and_partial():
    measures = [measure(0,768,4,4), measure(768,900,3,4)]
    assert locate(measures,192,768) == (1,1,0)
    assert positions(measures[1],192,terminal=True) == {1:(768,900)}
    with pytest.raises(ValueError):
        locate(measures,192,901)
