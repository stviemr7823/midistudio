from types import SimpleNamespace
import pytest
from midi_studio.inquiry.protocol import InquiryProtocol, validate_notation_scope
from midi_studio.midi.measure_map import build_measure_map

@pytest.fixture
def protocol():
    return InquiryProtocol(SimpleNamespace(mapping=build_measure_map(480, 19200)))

def request(p, op, **args):
    return p.request({'operation':op,'arguments':args})

@pytest.mark.parametrize('op,args', [
    ('notation_passage',dict(first=1,last=8,channels=[1,16])),
    ('notation_snapshot',dict(measure=1,beat=1)),
    ('notation_snapshot',dict(measure=1,beat=4.5,channels=[3])),
])
def test_valid_scope_not_yet_connected(protocol,op,args):
    validate_notation_scope(protocol.broker.mapping,op,args)
    with pytest.raises(ValueError,match='backend unavailable'):
        request(protocol,op,**args)

@pytest.mark.parametrize('args', [
    dict(first=1,last=9,channels=[1]), dict(first=0,last=1,channels=[1]),
    dict(first=2,last=1,channels=[1]),dict(first=True,last=1,channels=[1]),
    dict(first=1,last=11,channels=[1]),dict(first=1,last=1,channels=[]),
    dict(first=1,last=1,channels=[10]),dict(first=1,last=1,channels=[1,1]),
    dict(first=1,last=1,channels=[True]),dict(first=1,last=1,channels=[17]),
    dict(first=1,last=1,channels=[1],path='/tmp/file'),dict(first=1,last=1),
])
def test_invalid_passage(protocol,args):
    with pytest.raises(ValueError) as error:
        request(protocol,'notation_passage',**args)
    assert 'backend unavailable' not in str(error.value)

@pytest.mark.parametrize('args', [dict(measure=1,beat=5),dict(measure=1,beat=0),
    dict(measure=1,beat=True),dict(measure=1,beat='2'),dict(measure=1,beat=float('nan')),
    dict(measure=11,beat=1),dict(measure=1,beat=1,channels=None),dict(measure=1),
    dict(measure=1,beat=1,html='x')])
def test_invalid_snapshot(protocol,args):
    with pytest.raises(ValueError) as error:
        request(protocol,'notation_snapshot',**args)
    assert 'backend unavailable' not in str(error.value)
