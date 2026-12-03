import sqlite3
import tempfile
import unittest

from contextlib import closing
from pathlib import Path

from midi_studio.engine.evidence_store import (
    AnalysisIdentity,
    EvidenceRecord,
    EvidenceStore,
    SourceIdentity,
    canonical_json,
)


class RetrievalTests(unittest.TestCase):

    def setUp(self):

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.path = Path(temp.name)/"evidence.sqlite3"

        self.store = EvidenceStore(self.path)

        self.source = SourceIdentity("a"*64, 100)

        self.identity = AnalysisIdentity.create(
            self.source.source_id,
            "theory",
            "retrieval-v1",
        )

        self.aid = self.identity.analysis_id

        # Deliberately publish out of chronological order.
        self.records = [
            EvidenceRecord(
                "later", "melody",
                {"intervals":[2,3]}, 10,12,1,
            ),
            EvidenceRecord(
                "overview", "summary",
                {"text":"Composition overview"},
            ),
            EvidenceRecord(
                "early", "melody",
                {"intervals":[-2,1]}, 1,3,0,
            ),
            EvidenceRecord(
                "crossing", "harmony",
                {"chord":"D minor"}, 3,5,
            ),
            EvidenceRecord(
                "large", "recurrence",
                {"text":"x"*5000}, 4,8,0,
            ),
        ]

        self.store.publish(
            self.source,self.identity,self.records
        )

    def ids(self, page):

        return [
            row["record_id"]
            for row in page["records"]
        ]

    def test_category_inventory(self):

        categories = {
            row["category"]:row
            for row in self.store.categories(self.aid)
        }

        self.assertEqual(
            categories["melody"]["record_count"],2
        )

        self.assertEqual(
            categories["melody"]["first_measure"],1
        )

        self.assertEqual(
            categories["melody"]["last_measure"],12
        )

    def test_exact_record(self):

        self.assertEqual(
            self.store.record(self.aid,"early"),
            self.records[2],
        )

    def test_missing_record(self):

        self.assertIsNone(
            self.store.record(self.aid,"absent")
        )

    def test_chronological_order(self):

        self.assertEqual(
            self.ids(self.store.catalog(self.aid)),
            ["early","crossing","large","later","overview"],
        )

    def test_overlap_boundaries(self):

        result = self.store.catalog(
            self.aid,
            measure_start=3,
            measure_end=4,
        )

        self.assertEqual(
            self.ids(result),
            ["early","crossing","large"],
        )

    def test_unlocated_excluded(self):

        result = self.store.catalog(
            self.aid,
            measure_start=1,
            measure_end=20,
        )

        self.assertNotIn("overview",self.ids(result))

    def test_unlocated_explicit(self):

        result = self.store.catalog(
            self.aid,
            measure_start=1,
            measure_end=2,
            include_unlocated=True,
        )

        self.assertEqual(
            self.ids(result),
            ["early","overview"],
        )

    def test_channel_filter(self):

        self.assertEqual(
            self.ids(self.store.catalog(
                self.aid,channel=0
            )),
            ["early","large"],
        )

    def test_combined_filters(self):

        result = self.store.catalog(
            self.aid,
            category="melody",
            channel=1,
            measure_start=12,
            measure_end=15,
        )

        self.assertEqual(self.ids(result),["later"])

    def test_catalog_pagination(self):

        offset = 0
        result = []

        while offset is not None:

            page = self.store.catalog(
                self.aid,limit=2,offset=offset
            )

            result.extend(self.ids(page))
            offset = page["next_offset"]

        self.assertEqual(
            result,
            ["early","crossing","large","later","overview"],
        )

    def test_bounded_payload(self):

        result = self.store.query(
            self.aid,max_payload_bytes=100,
        )

        self.assertEqual(
            [r.record_id for r in result["records"]],
            ["early","crossing"],
        )

        self.assertEqual(
            result["blocked_record"]["record_id"],
            "large",
        )

        self.assertEqual(result["next_offset"],2)

        self.assertLessEqual(
            result["payload_bytes"],100
        )

    def test_oversized_first_record(self):

        result = self.store.query(
            self.aid,
            category="recurrence",
            max_payload_bytes=100,
        )

        self.assertEqual(result["records"],[])
        self.assertEqual(result["next_offset"],0)

        self.assertEqual(
            result["blocked_record"]["record_id"],
            "large",
        )

    def test_explicit_large_record(self):

        with self.assertRaises(ValueError):

            self.store.record(
                self.aid,"large",max_payload_bytes=100
            )

        self.assertEqual(
            self.store.record(
                self.aid,"large",max_payload_bytes=6000
            ),
            self.records[4],
        )

    def test_exact_payload_accounting(self):

        result = self.store.query(
            self.aid,max_payload_bytes=10000
        )

        expected = sum(
            len(canonical_json(r.payload).encode("utf-8"))
            for r in self.records
        )

        self.assertEqual(
            result["payload_bytes"],expected
        )

        self.assertIsNone(result["next_offset"])

    def test_invalid_parameters(self):

        for kwargs in (
            {"limit":0},
            {"limit":1001},
            {"offset":-1},
            {"channel":True},
            {"channel":16},
            {"measure_start":1},
            {"measure_start":5,"measure_end":4},
        ):

            with self.subTest(kwargs=kwargs):

                with self.assertRaises(ValueError):

                    self.store.catalog(
                        self.aid,**kwargs
                    )

    def test_snapshot_isolation(self):

        other = AnalysisIdentity.create(
            self.source.source_id,
            "performance",
            "retrieval-v1",
        )

        self.store.publish(
            self.source,
            other,
            [EvidenceRecord(
                "different","melody",{},1,3,0
            )],
        )

        self.assertNotIn(
            "different",
            self.ids(self.store.catalog(self.aid)),
        )

    def test_snapshot_checksum(self):

        result = self.store.verify_snapshot(self.aid)

        self.assertTrue(result["valid"])

        self.assertEqual(
            result["record_count"],len(self.records)
        )

    def test_checksum_detects_altered_evidence(self):

        # Deliberately alter the temporary fixture database,
        # bypassing the public immutable publication interface.

        with closing(
            sqlite3.connect(self.path)
        ) as db, db:

            db.execute(
                """
                UPDATE evidence SET payload_json='{}'
                WHERE analysis_id=? AND record_id=?
                """,
                (self.aid,"early"),
            )

        self.assertFalse(
            self.store.verify_snapshot(self.aid)["valid"]
        )

    def test_missing_snapshot(self):

        self.assertIsNone(
            self.store.verify_snapshot("b"*64)
        )

    def test_utf8_payload_budget(self):

        other = AnalysisIdentity.create(
            self.source.source_id,
            "theory",
            "unicode-fixture",
        )

        record = EvidenceRecord(
            "unicode","text",{"text":"♭♯"}
        )

        self.store.publish(
            self.source,other,[record]
        )

        size = len(
            canonical_json(record.payload).encode("utf-8")
        )

        result = self.store.query(
            other.analysis_id,
            max_payload_bytes=size-1,
        )

        self.assertEqual(result["records"],[])

        result = self.store.query(
            other.analysis_id,
            max_payload_bytes=size,
        )

        self.assertEqual(result["records"],[record])
        self.assertEqual(result["payload_bytes"],size)


if __name__=="__main__":
    unittest.main()
