import json
import pytest
from test_notation_snapshot import doc
from test_inquiry_broker import broker
from midi_studio.inquiry.protocol import InquiryProtocol
from midi_studio.inquiry.session import InquirySession, ChatError

def setup():
    d=doc([(0,0,480,60),(1,0,480,64)])
    return InquiryProtocol(broker([(0,60,0,480),(1,64,0,480)]),notation_source=d)

Q={'operation':'notation_snapshot','arguments':{'measure':1,'beat':1,'channels':[1]}}
P={'operation':'notation_passage','arguments':{'first':1,'last':1,'channels':[1]}}

def test_snapshot():
    a=[]; packet=json.loads(setup().request(Q,attachment_sink=a.append))
    assert packet['evidence']['pitches']==[60] and len(a)==1
    assert a[0].excerpt.harmonic_snapshot

def test_passage():
    a=[]; packet=json.loads(setup().request(P,attachment_sink=a.append))
    assert packet['evidence']['status']=='available' and len(a)==1
    assert packet['evidence']['examples'][0]['pitches']==[60]

def test_session_lifecycle():
    s=InquirySession(setup(),revision='r')
    def run(actions):
        it=iter(actions)
        return s.ask('Show chord',revision='r',infer=lambda *a,**k:next(it))
    q=json.dumps({'request':Q})
    run([q,json.dumps({'answer':'C','basis':'evidence'})]); assert len(s.attachments)==1
    with pytest.raises(ChatError): run([q,'bad'])
    assert s.attachments==()
    run([q,json.dumps({'answer':'C','basis':'evidence'})]); s.invalidate(); assert s.attachments==()

def test_general_no_attachment():
    s=InquirySession(setup(),revision='r')
    it=iter([json.dumps({'request':Q}),json.dumps({'answer':'Hello','basis':'general'})])
    s.ask('Question',revision='r',infer=lambda *a,**k:next(it)); assert not s.attachments
