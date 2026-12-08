import pytest
from test_inquiry_broker import broker
from test_inquiry_recurrence import figure, run
from midi_studio.inquiry.references import extract_motive
from midi_studio.inquiry.recurrence import qualify_recurrence


def test_shape_accepts_minor_and_major_thirds_and_longer_ending():
    rows = figure(0,0,[67,67,67,63],(40,40,40,420)) + figure(0,800,[65,65,65,62],(80,80,80,900))
    rows += figure(0,1600,[67,67,67,63],(40,40,40,120))
    rows += figure(0,2400,[67,67,67,62],(40,40,40,420))
    r = run(rows,mode='descending_third_shape')
    assert r['count']==2 and r['collective_statements']==2 and r['shape_definition']
    assert run(rows,mode='transposed')['count']==1


def test_shape_rejects_bad_reference():
    with pytest.raises(ValueError,match='Reference does not exhibit'):
        run(figure(0,0,[67,67,67,63],(40,40,40,120)),mode='descending_third_shape')


def test_shape_preserves_reference_validation():
    b=broker(figure(0,0,[67,67,67,63]))
    r=extract_motive(b,1,1,[1]); ref=dict(r['candidates'][0],snapshot=r['snapshot'],tick=1)
    with pytest.raises(ValueError,match='source onset window'):
        qualify_recurrence(b,ref,1,2,[1],mode='descending_third_shape')
