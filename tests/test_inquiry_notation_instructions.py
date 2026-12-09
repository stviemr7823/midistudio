import json
from test_inquiry_notation_backend import setup, Q, P
from midi_studio.inquiry.session import InquirySession, INSTRUCTIONS


def test_notation_instruction_contract():
    for phrase in ("notation_snapshot {measure,beat,channels:[...]}",
                   "notation_passage {first,last,channels:[...]}",
                   "maximum eight measures", "use beat 1",
                   "Prioritize notation", "two-retrieval limit",
                   "Do not generate image links", "fresh notation attachment"):
        assert phrase in INSTRUCTIONS


def test_live_session_prompt_and_two_retrievals():
    s = InquirySession(setup(), revision='r')
    actions = iter([
        {'request': {'operation':'examine_harmony','arguments':{'first':1,'last':1,'channels':[1,2]}}},
        {'request': Q},
        {'answer':'At beat one, C sounds in the selected part.', 'basis':'evidence'},
    ])
    trace=[]
    def infer(payload, *, instructions):
        assert instructions == INSTRUCTIONS
        assert 'notation_snapshot' in instructions
        return json.dumps(next(actions))
    s.ask('Show me the harmony in measure 1', revision='r', infer=infer, trace=trace)
    assert len(trace)==3 and len(s.attachments)==1
    assert s.attachments[0].operation=='notation_snapshot'
    assert len(trace[-1]['payload']['retrieved'])==2


def test_passage_then_general():
    s=InquirySession(setup(), revision='r')
    actions=iter([{'request':P},{'answer':'A C sounds.', 'basis':'evidence'},
                  {'answer':'A secondary dominant tonicizes another chord.', 'basis':'general'}])
    def infer(payload, *, instructions):
        assert instructions == INSTRUCTIONS
        return json.dumps(next(actions))
    s.ask('Show the passage',revision='r',infer=infer)
    assert len(s.attachments)==1
    s.ask('What is a secondary dominant?',revision='r',infer=infer)
    assert not s.attachments
