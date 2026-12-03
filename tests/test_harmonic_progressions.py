import unittest
from fractions import Fraction as F

from midi_studio.midi.measure_map import build_measure_map
from midi_studio.score.vertical import VerticalObservation
from midi_studio.score.harmony import (
    HarmonyMode, HarmonyStatus, HarmonicAnalysis,
    HarmonicObservation, HarmonicInterpretation,
)
from midi_studio.score.harmonic_progressions import (
    build_timelines, analyze_progressions,
)


def fixture(rows):
    obs = []
    for i, (a, b, root, pcs) in enumerate(rows):
        pcs = tuple(sorted(pcs))
        pitches = tuple(60+p for p in pcs)
        v = VerticalObservation(
            start_tick=F(a), end_tick=F(b),
            note_indices=(i,) if pcs else (),
            pitches=pitches, pitch_classes=pcs,
            bass_pitch=pitches[0] if pcs else None,
            bar_1=1,
        )
        h = None
        if root is not None:
            h = HarmonicInterpretation(
                pitches, "fixture", "fixture",
                root, pcs[0], 0, "",
            )
        status = (
            HarmonyStatus.CLASSIFIED if h
            else HarmonyStatus.SINGLE_CLASS if pcs
            else HarmonyStatus.SILENT
        )
        obs.append(HarmonicObservation(v, status, h))
    return HarmonicAnalysis(
        HarmonyMode.COMPACT, None, tuple(obs),
        0, 0, 0,
    )


def triads(roots, step=480):
    return fixture([
        (i*step, (i+1)*step, r,
         tuple((r+p)%12 for p in (0,4,7)))
        for i, r in enumerate(roots)
    ])


class HarmonicProgressionTests(unittest.TestCase):

    def test_empty(self):
        t = build_timelines(fixture([]))
        self.assertEqual(t.interpreted, ())
        self.assertEqual(t.collections, ())

    def test_exact_merge(self):
        t = build_timelines(triads([0,0,7]))
        self.assertEqual(len(t.interpreted), 2)
        self.assertEqual(
            t.interpreted[0].observation_indices, (0,1)
        )
        self.assertEqual(t.interpreted[0].duration, 960)

    def test_symmetrical_collection(self):
        t = build_timelines(fixture([
            (0,94,6,(0,3,6,9)),
            (94,96,9,(0,3,6,9)),
        ]))
        self.assertEqual(len(t.interpreted), 2)
        self.assertEqual(len(t.collections), 1)
        self.assertEqual(
            t.collections[0].interpreted_indices, (0,1)
        )
        self.assertEqual(
            t.collections[0].observation_indices, (0,1)
        )

    def test_silence_and_unclassified(self):
        t = build_timelines(fixture([
            (0,1,None,()),
            (1,2,None,(2,)),
            (2,3,0,(0,4,7)),
        ]))
        self.assertEqual(
            [r.state for r in t.collections],
            ["silence","unclassified","classified"]
        )

    def test_gap_rejected(self):
        with self.assertRaises(ValueError):
            build_timelines(fixture([
                (0,1,0,(0,4,7)),
                (2,3,7,(2,7,11)),
            ]))

    def test_relative_recurrence(self):
        t = build_timelines(triads([0,5,7,0,2,7,9,2]))
        s = analyze_progressions(
            t, build_measure_map(480,3840), lengths=(4,)
        )
        self.assertEqual(len(s["relative",4].groups),1)
        self.assertFalse(s["absolute",4].groups)

    def test_nonoverlap_required(self):
        t = build_timelines(triads([0,7,0,7,0]))
        s = analyze_progressions(
            t, build_measure_map(480,2400), lengths=(4,)
        )
        self.assertFalse(s["absolute",4].groups)

    def test_overlap_retained(self):
        t = build_timelines(triads([0,7]*4))
        s = analyze_progressions(
            t, build_measure_map(480,3840), lengths=(4,)
        )
        g = s["absolute",4].groups[0]
        self.assertEqual(len(g.occurrences),3)
        self.assertTrue(all(
            o.overlaps_another for o in g.occurrences
        ))

    def test_duration_selection(self):
        t = build_timelines(triads([0,7,0,7]))
        s = analyze_progressions(
            t, build_measure_map(480,1920), lengths=(2,)
        )["absolute",2]
        self.assertEqual(len(s.select(2)),1)
        self.assertFalse(s.select(3))
        self.assertEqual(len(s.groups),1)

    def test_ppqn_normalization(self):
        signatures = []
        for ppqn in (96,192,480):
            t = build_timelines(triads([0,7,0,7],ppqn))
            s = analyze_progressions(
                t, build_measure_map(ppqn,4*ppqn),
                lengths=(2,)
            )
            signatures.append(s["absolute",2].groups[0].signature)
        self.assertEqual(signatures[0],signatures[1])
        self.assertEqual(signatures[1],signatures[2])

    def test_same_root_structure_change(self):
        t = build_timelines(fixture([
            (i,i+1,0,(0,4,7) if i%2==0 else (0,3,7))
            for i in range(4)
        ]))
        s = analyze_progressions(
            t, build_measure_map(480,4), lengths=(2,)
        )["absolute",2]
        self.assertEqual(len(s.groups),1)
        self.assertFalse(s.select(require_root_diversity=True))

    def test_fractional_position(self):
        t = build_timelines(fixture([
            (F(i,2),F(i+1,2),r,(r,(r+4)%12,(r+7)%12))
            for i,r in enumerate([0,7,0,7])
        ]))
        s = analyze_progressions(
            t, build_measure_map(5,2), lengths=(2,)
        )
        o = s["absolute",2].groups[0].occurrences[-1]
        self.assertEqual(o.denominator_position,F(1,5))

    def test_unclassified_barrier(self):
        t = build_timelines(fixture([
            (0,1,0,(0,4,7)),
            (1,2,None,(2,)),
            (2,3,7,(2,7,11)),
        ]))
        s = analyze_progressions(
            t, build_measure_map(480,3), lengths=(2,)
        )
        self.assertEqual(s["relative",2].eligible_windows,0)





from midi_studio.score.tonality import (
    TonalWindow,
    TonalInterpretation,
    TonalEvidence,
    TonalCandidate,
    TonalWeighting,
    TonalStatus,
)
from midi_studio.score.harmonic_progressions import (
    TonalQualificationPolicy,
    select_tonal_window,
    describe_tonally,
    qualify_progressions,
    compare_tonal_candidates,
    compare_transpositions,
)


def candidate(pc, mode="major", correlation=.9):
    return TonalCandidate(str(pc),pc,mode,correlation)


def window(a,b,*candidates):
    evidence = TonalEvidence(
        F(a), F(b),
        TonalWeighting.VERTICAL_DURATION,
        (F(1),)*12,
    )

    interpretation = TonalInterpretation(
        evidence,
        TonalStatus.INTERPRETED,
        tuple(candidates),
    )

    return TonalWindow(1,1,interpretation)


def transposed_fixture():
    t = build_timelines(
        triads([0,5,7,0,2,7,9,2])
    )
    scans = analyze_progressions(
        t, build_measure_map(480,3840),
        lengths=(4,)
    )

    return t, scans["relative",4]


class TonalProgressionTests(unittest.TestCase):

    def test_full_coverage_required(self):
        w = [window(0,100,candidate(0))]
        self.assertIsNone(select_tonal_window(w,F(50),F(101)))

    def test_midpoint_selection(self):
        w = [
            window(0,200,candidate(0)),
            window(50,170,candidate(2)),
        ]
        self.assertEqual(
            select_tonal_window(w,F(80),F(140))[0],1
        )

    def test_earliest_start_tiebreak(self):
        w = [
            window(50,150,candidate(0)),
            window(0,200,candidate(2)),
        ]
        self.assertEqual(
            select_tonal_window(w,F(80),F(120))[0],1
        )

    def test_original_index_tiebreak(self):
        w = [
            window(0,200,candidate(0)),
            window(0,200,candidate(2)),
        ]
        self.assertEqual(
            select_tonal_window(w,F(80),F(120))[0],0
        )

    def test_empty_candidates(self):
        self.assertIsNone(
            select_tonal_window(
                [window(0,200)],F(80),F(120)
            )
        )

    def test_threshold_and_margin(self):
        t = build_timelines(triads([7,0]))
        d = describe_tonally(t.interpreted,[
            candidate(0,correlation=.9),
            candidate(7,correlation=.85),
            candidate(5,correlation=.7),
            candidate(2,correlation=.49),
        ])
        self.assertEqual(len(d),2)
        self.assertEqual(d[0].degrees,(7,0))
        self.assertEqual(d[1].degrees,(0,5))
        self.assertEqual(
            d[0].structures,((0,4,7),(0,4,7))
        )

    def test_below_threshold(self):
        t = build_timelines(triads([7,0]))
        self.assertFalse(describe_tonally(
            t.interpreted,[candidate(0,correlation=.49)]
        ))

    def test_qualification_abstention(self):
        t,s = transposed_fixture()
        q = qualify_progressions(t,s,[])
        self.assertTrue(q.groups)
        self.assertTrue(all(
            o.status == "no_covering_window"
            for g in q.groups for o in g.occurrences
        ))

    def test_corresponding_tonic(self):
        t,s = transposed_fixture()
        q = qualify_progressions(t,s,[
            window(0,1920,candidate(0)),
            window(1920,3840,candidate(2)),
        ])
        r = compare_transpositions(q)
        self.assertEqual(r.transposed_groups,1)
        self.assertEqual(len(r.relationships),1)
        self.assertEqual(
            r.relationships[0].states,
            ("corresponding_tonic",)
        )
        self.assertEqual(r.relationships[0].shift,2)

    def test_ambiguous_tonic_relationships(self):
        t,s = transposed_fixture()
        q = qualify_progressions(t,s,[
            window(0,1920,candidate(0)),
            window(1920,3840,
                   candidate(2),
                   candidate(0,correlation=.85),
                   candidate(5,correlation=.84)),
        ])
        r = compare_transpositions(q).relationships[0]
        self.assertEqual(set(r.states),{
            "corresponding_tonic",
            "unchanged_tonic",
            "other_tonic_change",
        })
        self.assertEqual(len(r.candidate_relationships),3)

    def test_mode_change_retains_displacement(self):
        t,s = transposed_fixture()
        q = qualify_progressions(t,s,[
            window(0,1920,candidate(0)),
            window(1920,3840,candidate(2,"minor")),
        ])
        r = compare_transpositions(q).relationships[0]
        self.assertEqual(r.states,("mode_change",))
        c = r.candidate_relationships[0]
        self.assertTrue(c.mode_changed)
        self.assertEqual(c.tonic_displacement,2)

    def test_unavailable_relationship(self):
        t,s = transposed_fixture()
        q = qualify_progressions(t,s,[])
        r = compare_transpositions(q)
        self.assertEqual(
            r.relationships[0].states,("unavailable",)
        )

    def test_pair_budget(self):
        t,s = transposed_fixture()
        q = qualify_progressions(t,s,[])
        r = compare_transpositions(q,pair_budget=0)
        self.assertEqual(r.pairs_examined,0)
        expected = sum(
            len(g.occurrences)*(len(g.occurrences)-1)//2
            for g in q.groups
        )
        self.assertEqual(expected,3)
        self.assertEqual(r.pairs_skipped,expected)
        self.assertEqual(len(r.skipped_group_indices),1)
        self.assertFalse(r.relationships)

    def test_duration_selection(self):
        t,s = transposed_fixture()
        q = qualify_progressions(t,s,[],minimum_quarters=5)
        self.assertFalse(q.groups)
        self.assertTrue(s.groups)

    def test_collection_qualification_rejected(self):
        t = build_timelines(triads([0,7,0,7]))
        s = analyze_progressions(
            t,build_measure_map(480,1920),
            lengths=(2,)
        )["collection",2]
        with self.assertRaises(ValueError):
            qualify_progressions(t,s,[])


if __name__ == "__main__":
    unittest.main()
