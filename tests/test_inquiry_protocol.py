import json
import pytest
from test_inquiry_broker import broker
from test_inquiry_references import inspection
from midi_studio.inquiry.protocol import InquiryProtocol

def call(p, op, **args):
    return json.loads(p.request({'operation':op,'arguments':args}))

def test_registry_and_reference_roundtrip():
    b=broker([(0,p,t,d) for p,t,d in [(67,0,40),(67,120,40),(67,240,40),(63,360,480)]])
    p=InquiryProtocol(b)
    ref=call(p,'extract_motive',first=1,last=1,channels=[1])['evidence']['candidates'][0]
    r=call(p,'search_motive',reference=ref,first=1,last=2,channels=[1],mode='descending_third_shape')
    assert r['evidence']['collective_statements']==1 and r['evidence']['reference']==ref
    assert call(p,'composition_overview')['snapshot']==b.identity
    for op,args in [('__class__',{}),('composition_overview',{'extra':True}),('examine_harmony',{'first':1,'last':1,'channels':[1],'family':'strings'}),('search_motive',{'reference':ref,'first':1,'last':2,'channels':[1],'_on_match':None})]:
        with pytest.raises(ValueError): call(p,op,**args)

def test_budget_preserves_counts_and_marks_omissions():
    p=InquiryProtocol(broker([(0,60+i,t,40) for i,t in enumerate(range(0,1200,100))]))
    q={'operation':'examine_harmony','arguments':{'first':1,'last':1,'channels':[1]}}
    full=json.loads(p.request(q,max_bytes=6000)); compact=p.request(q,max_bytes=1100); r=json.loads(compact)
    assert len(compact)<=1100 and r['omitted']['voicings']>0
    assert r['evidence']['total_attacks']==full['evidence']['total_attacks']==12
    assert r['evidence']['truncated'] and r['evidence']['count_definition']==full['evidence']['count_definition']
    with pytest.raises(ValueError): p.request(q,max_bytes=512)

def test_attribution_and_provenance():
    b=broker([(0,60,0,100),(0,64,120,100)])
    p=InquiryProtocol(b,inspection(),source_sha256='a'*64,source_error_count=0)
    r=call(p,'examine_harmony',first=1,last=1,family='strings')
    assert r['source_sha256']=='a'*64 and r['evidence']['instruments'][0]['program']==48
    assert r['snapshot']==b.identity and r['evidence']['snapshot']!=b.identity
    with pytest.raises(ValueError): call(InquiryProtocol(b),'examine_harmony',first=1,last=1,family='strings')
