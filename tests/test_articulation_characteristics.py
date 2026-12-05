import unittest
from types import SimpleNamespace as NS
import numpy as np
from midi_studio.midi.models import NOTE_DTYPE
from midi_studio.score.articulation_characteristics import qualify, pedal_intervals, articulation_characteristics, select
from midi_studio.engine.theory_report import articulation_characteristics_lines

def fixture(pitches, gaps=480, durations=240, velocities=70, channel=0, bpm=120):
    n=len(pitches)
    gaps=[gaps]*(n-1) if isinstance(gaps,int) else gaps
    durations=[durations]*n if isinstance(durations,int) else durations
    velocities=[velocities]*n if isinstance(velocities,int) else velocities
    ticks=[0]+list(np.cumsum(gaps))
    return np.array([(channel,p,velocities[i],ticks[i],durations[i],ticks[i]*60/(480*bpm),durations[i]*60/(480*bpm),1+ticks[i]//1920) for i,p in enumerate(pitches)],dtype=NOTE_DTYPE)


def controls():
    ordinary=[60,62,64,65,67,69]
    cases=[
      ('detached',fixture(ordinary),{},'articulation',['detached']),
      ('sustained',fixture(ordinary,durations=420),{},'articulation',['sustained']),
      ('connected',fixture(ordinary,durations=480),{},'articulation',['connected']),
      ('ambiguous ratio',fixture(ordinary,durations=340),{},'articulation',[]),
      ('long rests',fixture(ordinary,gaps=1920),{},'articulation',[]),
      ('pedal',fixture(ordinary),{0:[(0,3000)]},'articulation',[]),
      ('overlap',fixture(ordinary,durations=520),{},'articulation',[]),
      ('accent',fixture(ordinary,velocities=[70,72,95,70,71,70]),{},'accents',['local_accent']),
      ('velocity ramp',fixture(ordinary,velocities=[50,60,70,80,90,100]),{},'accents',[]),
      ('trill',fixture([60,62]*4,gaps=60,durations=55),{},'ornaments',['trill_like']),
      ('slow alternation',fixture([60,62]*4,gaps=480),{},'ornaments',[]),
      ('slow tempo alternation',fixture([60,62]*4,gaps=120,durations=100,bpm=40),{},'ornaments',[]),
      ('wide alternation',fixture([60,64]*4,gaps=60,durations=55),{},'ornaments',[]),
      ('upper mordent',fixture([60,62,60],gaps=60,durations=[55,55,240]),{},'ornaments',['upper_mordent_like']),
      ('lower mordent',fixture([60,59,60],gaps=60,durations=[55,55,240]),{},'ornaments',['lower_mordent_like']),
      ('turn',fixture([62,60,59,60],gaps=60,durations=[55,55,55,240]),{},'ornaments',['turn_like']),
      ('grace',fixture([59,60],gaps=40,durations=[35,240]),{},'ornaments',['grace_note_like']),
      ('ordinary scale',fixture(ordinary),{},'ornaments',[]),
      ('rapid equal scale',fixture(ordinary,gaps=60,durations=55),{},'ornaments',[]),
      ('percussion',fixture([60,62]*4,gaps=60,durations=55,channel=9),{},'ornaments',[]),
    ]
    for name,notes,pedal,bucket,expected in cases:
        actual=[x['kind'] for x in qualify(notes,480,pedal)[bucket]]
        assert actual==expected,(name,actual,expected)
        print('PASS',name,actual)
    print(f'CONTROLS_PASS={len(cases)}/{len(cases)}')

def pedal_controls():
    def cc(delta, value, channel=0, control=64):
        return NS(type='control_change', time=delta, control=control, value=value, channel=channel)
    end = NS(type='end_of_track', time=100)
    cases = [
        ([[]], {}),
        ([[cc(10,127),cc(5,100),cc(20,0),end]], {0:[(10,35)]}),
        ([[cc(10,127),end]], {0:[(10,110)]}),
        ([[cc(10,127),cc(20,0,control=121),end]], {0:[(10,30)]}),
        ([[cc(10,127),end],[cc(20,127,1),cc(20,0,1),end]], {0:[(10,140)],1:[(20,40)]}),
        ([[cc(10,127),end],[cc(10,0),end]], {0:[(0,110)]}),
    ]
    for tracks, expected in cases:
        actual, _ = pedal_intervals(NS(type=1,tracks=tracks))
        assert actual == expected, (actual,expected)
    print('PEDAL_ADAPTER_CONTROLS=6/6',flush=True)



class ArticulationTests(unittest.TestCase):
    def test_recognition(self):
        controls()
    def test_pedal(self):
        pedal_controls()
    def test_native_integration(self):
        source = NS(notes=fixture([60,62,64,65,67,69]), ticks_per_beat=480,
                    raw_midi=NS(type=1,tracks=[[]]), channel_programs={0:0}, errors=[])
        result = articulation_characteristics(source)
        self.assertEqual(result['coverage']['retained_notes'],6)
        self.assertEqual(len(result['selected']['detached']),1)
        self.assertNotIn('source_indices',result['selected']['detached'][0])
        self.assertEqual(result,articulation_characteristics(source))
    def test_extended_alternation(self):
        source = NS(notes=fixture([60,62]*10,gaps=60,durations=55), ticks_per_beat=480,
                    raw_midi=NS(type=1,tracks=[[]]), channel_programs={0:0}, errors=[])
        result = articulation_characteristics(source)
        self.assertEqual(result['extended_alternation_count'],1)
        self.assertEqual(result['selected']['trill_like'],[])
    def test_no_evidence_report(self):
        source = NS(notes=fixture([60,62],durations=520), ticks_per_beat=480,
                    raw_midi=NS(type=1,tracks=[[]]), channel_programs={0:0}, errors=[])
        text = '\n'.join(articulation_characteristics_lines(articulation_characteristics(source),{}))
        self.assertIn('0 of 2 notes',text)
        self.assertIn('does not establish absence',text)


    def test_serialization_independent_report_order(self):
        import json

        categories = (
            'detached',
            'sustained',
            'connected',
            'local_accent',
            'trill_like',
            'mordent_like',
            'turn_like',
            'grace_note_like',
        )

        selected = {}

        for i, category in enumerate(categories):
            row = {
                'kind': (
                    'upper_mordent_like'
                    if category == 'mordent_like'
                    else category
                ),
                'channel': 0,
                'measures': [i + 1, i + 1],
                'interval_count': 4,
                'mean_ratio': 0.5,
                'velocity': 100,
                'neighbor_median': 70,
                'pitches': [60, 62, 60],
                'span_seconds': 0.25,
            }

            selected[category] = [row]

        evidence = {
            'coverage': {
                'retained_notes': 40,
                'source_notes': 50,
            },
            'coverage_fraction': 0.8,
            'extended_alternation_count': 0,
            'selected': selected,
        }

        recovered = json.loads(
            json.dumps(evidence, sort_keys=True)
        )

        self.assertNotEqual(
            list(evidence['selected']),
            list(recovered['selected']),
        )

        published = articulation_characteristics_lines(
            evidence, {}
        )

        reconstructed = articulation_characteristics_lines(
            recovered, {}
        )

        self.assertEqual(published, reconstructed)

        observations = [
            line for line in published
            if line.startswith('- ')
        ]

        self.assertEqual(len(observations), 8)

        expected_labels = (
            'Detached',
            'Sustained',
            'Connected',
            'Local accent',
            'Trill-like',
            'Upper mordent-like',
            'Turn-like',
            'Grace-note-like',
        )

        for line, label in zip(
            observations, expected_labels
        ):
            self.assertIn(label, line)
