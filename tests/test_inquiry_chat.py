import json
import pytest
from test_inquiry_broker import broker
from midi_studio.inquiry.protocol import InquiryProtocol
from midi_studio.inquiry.chat import ask, ChatError

def run(actions):
    p=InquiryProtocol(broker([(0,60,0,40),(0,64,120,40),(0,67,240,40)]))
    trace=[]
    responses=iter(actions)
    def infer(payload,*,instructions):
        return next(responses)
    return ask(p,'Examine the first measure',infer=infer,trace=trace),trace

Q=json.dumps({'request':{'operation':'examine_harmony','arguments':{'first':1,'last':1,'channels':[1]}}})
Q2=json.dumps({'request':{'operation':'extract_motive','arguments':{'first':1,'last':1,'channels':[1],'length':3}}})
A=json.dumps({'answer':'The retrieved passage contains C, E and G.'})
def test_two_rounds():
    answer,trace=run([Q,Q2,A]); assert len(trace)==3 and 'C, E and G' in answer
    assert len(trace[-1]['payload']['retrieved'])==2
    assert all(r['evidence_bytes']<=2400 for r in trace[:-1])
def test_one_round():
    assert len(run([Q,A])[1])==2
@pytest.mark.parametrize('actions',[[A],['not json'],[Q,Q],[Q,Q2,Q],[json.dumps({'request':{'operation':'unknown','arguments':{}}})],['{"answer":"a","answer":"b"}']])
def test_rejected(actions):
    with pytest.raises(ChatError): run(actions)
