import json
import pytest
from test_inquiry_broker import broker
from test_inquiry_chat import Q,Q2,A
from midi_studio.inquiry.protocol import InquiryProtocol
from midi_studio.inquiry.session import InquirySession,ChatError

def session():
    return InquirySession(InquiryProtocol(broker([(0,60,0,40),(0,64,120,40),(0,67,240,40)])),revision='r1')
def turn(s,actions,question='Examine this measure',revision='r1'):
    responses=iter(actions); trace=[]
    answer=s.ask(question,revision=revision,infer=lambda payload,**kw:next(responses),trace=trace)
    return answer,trace

def test_reuse():
    s=session(); turn(s,[Q,A]); _,t=turn(s,[A],'Explain that chord')
    assert len(t)==1 and t[0]['payload']['previous']['evidence'][0]['operation']=='examine_harmony'
def test_fresh_scope_and_bound():
    s=session(); turn(s,[Q,A]); turn(s,[Q2,A]); turn(s,[Q,A]); _,t=turn(s,[A])
    assert len(t[0]['payload']['previous']['evidence'])==2
    assert t[0]['payload']['previous']['evidence'][-1]['operation']=='examine_harmony'
def test_failed_turn_does_not_replace_context():
    s=session(); turn(s,[Q,A], 'original')
    with pytest.raises(ChatError): turn(s,[Q2,'invalid'],'failed')
    _,t=turn(s,[A]); assert t[0]['payload']['previous']['question']=='original'
def test_revision_mismatch_closes_session():
    s=session(); turn(s,[Q,A])
    with pytest.raises(ChatError): turn(s,[],revision='r2')
    with pytest.raises(ChatError): turn(s,[])
def test_no_initial_unsupported_answer():
    with pytest.raises(ChatError): turn(session(),[A])
def test_invalidation_during_inference():
    s=session()
    def infer(*args,**kwargs):
        s.invalidate(); return Q
    with pytest.raises(ChatError): s.ask('Question',revision='r1',infer=infer)
def test_duplicate_and_limit():
    for actions in ([Q,Q],[Q,Q2,Q]):
        with pytest.raises(ChatError): turn(session(),actions)


def test_general_conversation_without_retrieval():
    s=session()
    general=json.dumps({'answer':'Hello! We can discuss the work.','basis':'general'})
    answer,t=turn(s,[general],'Hello there. This is one of my favorite pieces.')
    assert answer.startswith('Hello') and len(t)==1
    _,t=turn(s,[Q,A],'What chord occurs in measure one?')
    assert t[0]['payload']['previous']['evidence']==[]
    assert len(t)==2

def test_general_followup_preserves_evidence():
    s=session(); turn(s,[Q,A])
    turn(s,[json.dumps({'answer':'You are welcome.','basis':'general'})],'Thank you')
    _,t=turn(s,[A],'Explain that chord')
    assert t[0]['payload']['previous']['evidence'][0]['operation']=='examine_harmony'

def test_explicit_evidence_answer_needs_packets():
    with pytest.raises(ChatError):
        turn(session(),[json.dumps({'answer':'A chord occurs.','basis':'evidence'})])

def test_invalid_basis_rejected():
    with pytest.raises(ChatError):
        turn(session(),[json.dumps({'answer':'Hello','basis':'unknown'})])
