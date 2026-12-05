import unittest
from types import SimpleNamespace as NS
from midi_studio.score.scale_characteristics import PROFILES, collection, recognize, scale_characteristics
from midi_studio.engine.theory_report import scale_characteristics_lines


def interpretation(pcs, root=0):
    lead = NS(tonic="C", tonic_pc=root, mode="major", correlation=0.8) if root is not None else None
    return NS(evidence=NS(weights=tuple(10 if p in pcs else 0 for p in range(12)), weighting="vertical_duration"), leading=lead, margin=0.1)

class ScaleCharacteristicsTests(unittest.TestCase):
    def test_all_transpositions(self):
        for name, profile in PROFILES.items():
            for root in range(12):
                pcs=collection(root, profile)
                self.assertEqual(recognize(dict.fromkeys(pcs,10),root)["candidates"][0]["pitch_classes"],sorted(pcs))
    def test_relative_ambiguity(self):
        row=recognize(dict.fromkeys(PROFILES["major"],10))["candidates"][0]
        self.assertEqual(len(row["possible_labels"]),7)
        self.assertFalse(row["tonic_compatible_labels"])
    def test_chromatic_and_sparse(self):
        self.assertFalse(recognize(dict.fromkeys(range(12),10))["candidates"])
        self.assertEqual(recognize({0:10,4:10,7:10})["status"],"insufficient evidence")
    def test_chromatic_departure(self):
        weights=dict.fromkeys(PROFILES["major"],10); weights[1]=1
        self.assertEqual(recognize(weights)["candidates"][0]["outside"],[1])
    def test_reference_is_not_tonic(self):
        data=scale_characteristics(interpretation(PROFILES["major"],2),[],8)
        row=data["global_collection"]["candidates"][0]
        self.assertEqual(row["reference_root_labels"],[{"root":"D","scale":"dorian"}])
        self.assertFalse(row["tonic_compatible_labels"])
    def test_bounded_nonoverlapping_selection(self):
        inter=interpretation(PROFILES["major"])
        windows=[NS(interpretation=inter,start_bar_1=i,end_bar_1=i+7) for i in range(1,100,4)]
        data=scale_characteristics(inter,windows,110)
        rows=data["selected"]
        self.assertEqual(len(rows),6)
        self.assertTrue(all(a["end_measure"]<b["start_measure"] for a,b in zip(rows,rows[1:])))
    def test_report_qualification(self):
        data=scale_characteristics(interpretation(PROFILES["major"]),[],8)
        text="\n".join(scale_characteristics_lines(data))
        self.assertIn("Scales and modal characteristics",text)
        self.assertIn("not modal-tonic determination",text)
        self.assertIn("100.0%",text)
        self.assertIn("D dorian",text)
    def test_legacy_and_empty(self):
        self.assertEqual(scale_characteristics_lines(None),[])
        data=scale_characteristics(interpretation([],None),[],8)
        self.assertIn("insufficient evidence","\n".join(scale_characteristics_lines(data)))
