import sqlite3
from contextlib import closing
import tempfile
import unittest

from pathlib import Path

from midi_studio.engine.evidence_store import (
    SourceIdentity,
    AnalysisIdentity,
    EvidenceRecord,
    EvidenceStore,
    EvidenceConflictError,
)


class EvidenceStoreTests(unittest.TestCase):

    def setUp(self):

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        self.path = Path(tmp.name)/"evidence.sqlite3"
        self.store = EvidenceStore(self.path)

        self.source = SourceIdentity("a"*64,1234)

        self.identity = AnalysisIdentity.create(
            self.source.source_id,
            "theory",
            "fixture-v1",
        )

        self.records = [
            EvidenceRecord(
                "overview","composition",
                {"notes":42},
            ),
            EvidenceRecord(
                "measure-1","measure",
                {"pitches":[60,64,67]},
                1,1,
            ),
            EvidenceRecord(
                "melody-1","melody",
                {"intervals":[2,-1,4]},
                1,2,0,
            ),
        ]

    def publish(self):

        return self.store.publish(
            self.source,
            self.identity,
            self.records,
        )

    def test_publication_and_readback(self):

        self.assertTrue(self.publish())

        self.assertEqual(
            list(self.store.iter_records(
                self.identity.analysis_id
            )),
            self.records,
        )

    def test_persistent_reopen(self):

        self.publish()

        reopened = EvidenceStore(self.path)

        self.assertEqual(
            list(reopened.iter_records(
                self.identity.analysis_id
            )),
            self.records,
        )

    def test_identical_publication(self):

        self.assertTrue(self.publish())
        self.assertFalse(self.publish())

    def test_changed_evidence_rejected(self):

        self.publish()

        with self.assertRaises(EvidenceConflictError):

            self.store.publish(
                self.source,
                self.identity,
                [
                    EvidenceRecord(
                        "overview","composition",
                        {"notes":99},
                    )
                ],
            )

        self.assertEqual(
            list(self.store.iter_records(
                self.identity.analysis_id
            )),
            self.records,
        )

    def test_iterator_failure_rollback(self):

        def failing():

            yield self.records[0]

            raise RuntimeError("Controlled failure")

        with self.assertRaises(RuntimeError):

            self.store.publish(
                self.source,
                self.identity,
                failing(),
            )

        self.assertIsNone(
            self.store.analysis(
                self.identity.analysis_id
            )
        )

        self.assertEqual(
            self.store.analyses(
                self.source.source_id
            ),
            [],
        )

    def test_duplicate_record_rollback(self):

        with self.assertRaises(ValueError):

            self.store.publish(
                self.source,
                self.identity,
                [self.records[0]]*2,
            )

        self.assertIsNone(
            self.store.analysis(
                self.identity.analysis_id
            )
        )

    def test_nonfinite_payload_rollback(self):

        with self.assertRaises(ValueError):

            self.store.publish(
                self.source,
                self.identity,
                [
                    self.records[0],
                    EvidenceRecord(
                        "bad","fixture",
                        {"value":float("nan")},
                    ),
                ],
            )

        self.assertIsNone(
            self.store.analysis(
                self.identity.analysis_id
            )
        )

    def test_domain_independence(self):

        self.publish()

        performance = AnalysisIdentity.create(
            self.source.source_id,
            "performance",
            "fixture-v1",
        )

        self.store.publish(
            self.source,
            performance,
            self.records,
        )

        self.assertNotEqual(
            performance.analysis_id,
            self.identity.analysis_id,
        )

        self.assertEqual(
            len(self.store.analyses(
                self.source.source_id
            )),
            2,
        )

    def test_soundfont_realization_independence(self):

        self.publish()

        for realization in ("b"*64,"c"*64):

            acoustic = AnalysisIdentity.create(
                self.source.source_id,
                "acoustic",
                "fixture-v1",
                realization_id=realization,
            )

            self.store.publish(
                self.source,
                acoustic,
                self.records,
            )

        self.assertEqual(
            len(self.store.analyses(
                self.source.source_id,"acoustic"
            )),
            2,
        )

        self.assertEqual(
            len(self.store.analyses(
                self.source.source_id,"theory"
            )),
            1,
        )

    def test_realization_required(self):

        with self.assertRaises(ValueError):

            AnalysisIdentity.create(
                self.source.source_id,
                "acoustic",
                "fixture-v1",
            )

    def test_theory_realization_rejected(self):

        with self.assertRaises(ValueError):

            AnalysisIdentity.create(
                self.source.source_id,
                "theory",
                "fixture-v1",
                realization_id="b"*64,
            )

    def test_configuration_identity(self):

        def identity(config):

            return AnalysisIdentity.create(
                self.source.source_id,
                "theory",
                "fixture-v1",
                configuration=config,
            )

        self.assertEqual(
            identity({"a":1,"b":2}),
            identity({"b":2,"a":1}),
        )

        self.assertNotEqual(
            identity({"a":1}).analysis_id,
            identity({"a":2}).analysis_id,
        )

    def test_version_identity(self):

        newer = AnalysisIdentity.create(
            self.source.source_id,
            "theory",
            "fixture-v2",
        )

        self.assertNotEqual(
            newer.analysis_id,
            self.identity.analysis_id,
        )

    def test_source_identity(self):

        changed = AnalysisIdentity.create(
            "d"*64,
            "theory",
            "fixture-v1",
        )

        self.assertNotEqual(
            changed.analysis_id,
            self.identity.analysis_id,
        )

    def test_invalid_location(self):

        for a,b,c in (
            (0,1,None),
            (2,1,None),
            (1,None,None),
            (1,2,16),
            (1,2,True),
        ):

            with self.subTest(a=a,b=b,c=c):

                with self.assertRaises(ValueError):

                    EvidenceRecord(
                        "bad","fixture",{},
                        a,b,c,
                    )

    def test_schema_version_rejection(self):

        with closing(sqlite3.connect(self.path)) as db, db:

            db.execute("PRAGMA user_version=99")

        with self.assertRaises(ValueError):

            EvidenceStore(self.path)

    def test_integrity(self):

        self.publish()

        self.assertTrue(
            self.store.integrity()["valid"]
        )


if __name__=="__main__":
    unittest.main()
