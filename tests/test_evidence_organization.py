import tempfile
import unittest

from pathlib import Path

from midi_studio.engine.evidence_store import (
    AnalysisIdentity,
    EvidenceStore,
    SourceIdentity,
)

from midi_studio.engine.evidence_organization import (
    MusicalLocations,
    occurrence_id,
    pattern_id,
    pattern_occurrences,
    recurrence_records,
    sequence_records,
)


MEASURES = [
    {"index":0,"start_tick":0,"end_tick":100},
    {"index":1,"start_tick":100,"end_tick":200},
    {"index":2,"start_tick":200,"end_tick":300},
]


class OrganizationTests(unittest.TestCase):

    def setUp(self):

        self.locations = MusicalLocations(MEASURES)

    def test_half_open_extent(self):

        self.assertEqual(
            self.locations.extent(10,100),(1,1)
        )

        self.assertEqual(
            self.locations.extent(90,101),(1,2)
        )

    def test_boundary_point(self):

        self.assertEqual(self.locations.point(100),2)
        self.assertEqual(self.locations.point(300),3)

    def test_fractional_boundary(self):

        location = MusicalLocations([
            {
                "index":0,
                "start_tick":0,
                "end_tick":{"$fraction":[201,2]},
            },
            {
                "index":1,
                "start_tick":{"$fraction":[201,2]},
                "end_tick":200,
            },
        ])

        self.assertEqual(
            location.extent(
                100,{"$fraction":[201,2]}
            ),
            (1,1),
        )

    def test_invalid_extent(self):

        for a,b in ((5,4),(-1,1),(1,301)):

            with self.assertRaises(ValueError):
                self.locations.extent(a,b)

    def test_discontinuous_map(self):

        with self.assertRaises(ValueError):

            MusicalLocations([
                {"index":0,"start_tick":0,"end_tick":10},
                {"index":1,"start_tick":11,"end_tick":20},
            ])

    def recurrence(self):

        return {
            "representation":"relative_melodic_pitch",
            "length":4,
            "groups":[{
                "signature":[0,2,-1,4],
                "independent_count":2,
                "low_information":False,
                "occurrences":[
                    {
                        "channel":0,
                        "start_tick":20,
                        "end_tick":60,
                        "sequence":"a",
                    },
                    {
                        "channel":1,
                        "start_tick":190,
                        "end_tick":230,
                        "sequence":"b",
                    },
                ],
            }],
        }

    def test_recurrence_preservation(self):

        data = self.recurrence()

        records = list(recurrence_records(
            "fixture",data,self.locations
        ))

        parent = pattern_id("fixture",0)

        self.assertEqual(len(records),4)

        self.assertEqual(records[1].record_id,parent)

        self.assertEqual(
            records[3].record_id,
            occurrence_id(parent,1),
        )

        self.assertEqual(
            records[3].payload["native"],
            data["groups"][0]["occurrences"][1],
        )

        self.assertEqual(
            (records[3].measure_start,records[3].measure_end),
            (2,3),
        )

    def test_pattern_navigation(self):

        with tempfile.TemporaryDirectory() as directory:

            store = EvidenceStore(
                Path(directory)/"evidence.sqlite3"
            )

            source = SourceIdentity("a"*64,10)

            identity = AnalysisIdentity.create(
                source.source_id,"theory","fixture"
            )

            store.publish(
                source,identity,
                recurrence_records(
                    "fixture",
                    self.recurrence(),
                    self.locations,
                ),
            )

            aid = identity.analysis_id
            parent = pattern_id("fixture",0)

            first = pattern_occurrences(
                store,aid,parent,limit=1
            )

            second = pattern_occurrences(
                store,aid,parent,
                offset=first["next_offset"],
            )

            self.assertEqual(
                first["records"][0].channel,0
            )

            self.assertEqual(
                second["records"][0].channel,1
            )

            self.assertIsNone(second["next_offset"])

            blocked = pattern_occurrences(
                store,aid,parent,max_payload_bytes=1
            )

            self.assertEqual(blocked["records"],[])
            self.assertEqual(blocked["next_offset"],0)

    def test_sequence_subdivision(self):

        events = [
            {
                "start_tick":i*3,
                "end_tick":i*3+2,
                "source_index":i,
                "pitch":60,
            }
            for i in range(70)
        ]

        data = {
            "sequences":[{
                "identity":"sequence-a",
                "channel":2,
                "events":events,
            }],
            "excluded_percussion_indices":[],
            "excluded_zero_duration_indices":[],
            "excluded_overlapping_indices":[],
        }

        records = list(sequence_records(
            data,self.locations
        ))

        portions = [
            r.payload["events"]
            for r in records
            if r.category=="melodic-events"
        ]

        self.assertEqual(
            [len(p) for p in portions],[64,6]
        )

        self.assertEqual(
            [event for p in portions for event in p],
            events,
        )


if __name__=="__main__":
    unittest.main()
