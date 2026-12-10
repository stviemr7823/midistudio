import sqlite3, tempfile, unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from midi_studio.engine.evidence_store import (EvidenceStore, SourceIdentity, AnalysisIdentity, EvidenceRecord, SCHEMA)

class MigrationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'evidence.sqlite3'
        self.source=SourceIdentity('a'*64,42)
        self.records=[EvidenceRecord('z','fixture',{'x':1},1,2,0),EvidenceRecord('a','fixture',{'x':2})]
    def legacy(self):
        import midi_studio.engine.evidence_store as mod
        old=SCHEMA.replace("('theory','performance','acoustic','melodic')", "('theory','performance','acoustic')")
        with patch.object(mod,'SCHEMA',old),patch.object(mod,'SCHEMA_VERSION',1):
            store=EvidenceStore(self.path)
            ids=[]
            for domain in ('theory','performance','acoustic'):
                identity=AnalysisIdentity.create(self.source.source_id,domain,'fixture',realization_id='b'*64 if domain=='acoustic' else None)
                store.publish(self.source,identity,self.records); ids.append(identity.analysis_id)
            return ids
    def rows(self,path):
        with closing(sqlite3.connect(path)) as db:
            return [db.execute('SELECT * FROM '+t+' ORDER BY 1,2').fetchall() for t in ('sources','analyses','evidence')]
    def version(self,path):
        with closing(sqlite3.connect(path)) as db: return db.execute('PRAGMA user_version').fetchone()[0]
    def test_migration_and_backup(self):
        ids=self.legacy(); before=self.rows(self.path)
        store=EvidenceStore(self.path)
        self.assertEqual(self.version(self.path),2); self.assertEqual(self.rows(self.path),before)
        backups=list(self.path.parent.glob('*.bak')); self.assertEqual(len(backups),1)
        self.assertEqual(self.version(backups[0]),1); self.assertEqual(self.rows(backups[0]),before)
        for i in ids:
            self.assertTrue(store.verify_snapshot(i)['valid']); self.assertEqual(list(store.iter_records(i)),self.records)
        self.check_melodic(store)
        EvidenceStore(self.path); self.assertEqual(len(list(self.path.parent.glob('*.bak'))),1)
    def check_melodic(self,store):
        identity=AnalysisIdentity.create(self.source.source_id,'melodic','fixture')
        self.assertTrue(store.publish(self.source,identity,self.records)); self.assertTrue(store.verify_snapshot(identity.analysis_id)['valid'])
        self.assertEqual(list(store.iter_records(identity.analysis_id)),self.records)
        with self.assertRaises(ValueError): AnalysisIdentity.create(self.source.source_id,'melodic','fixture',realization_id='b'*64)
    def test_fresh(self):
        self.check_melodic(EvidenceStore(self.path)); self.assertEqual(self.version(self.path),2)
        self.assertFalse(list(self.path.parent.glob('*.bak')))
    def test_unrecognized_schema(self):
        self.legacy()
        with closing(sqlite3.connect(self.path)) as db: db.execute('CREATE TABLE extra(x)'); db.commit()
        before=self.rows(self.path)
        with self.assertRaises(ValueError): EvidenceStore(self.path)
        self.assertEqual(self.version(self.path),1); self.assertEqual(self.rows(self.path),before)
    def test_backup_failure(self):
        self.legacy(); before=self.rows(self.path)
        with patch('midi_studio.engine.evidence_store.tempfile.mkstemp',side_effect=OSError('fixture')):
            with self.assertRaises(OSError): EvidenceStore(self.path)
        self.assertEqual(self.version(self.path),1); self.assertEqual(self.rows(self.path),before)
    def test_transaction_failure(self):
        self.legacy(); before=self.rows(self.path)
        # Fail the rename after the old parent has been dropped.
        original=EvidenceStore._connect
        def connection(store):
            db=original(store)
            db.set_authorizer(lambda action,*args: sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_ALTER_TABLE else sqlite3.SQLITE_OK)
            return db
        with patch.object(EvidenceStore,'_connect',connection):
            with self.assertRaises(sqlite3.DatabaseError): EvidenceStore(self.path)
        self.assertEqual(self.version(self.path),1); self.assertEqual(self.rows(self.path),before)
        self.assertEqual(len(list(self.path.parent.glob('*.bak'))),1)
    def test_wal_snapshot(self):
        ids=self.legacy()
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute('PRAGMA journal_mode=WAL')
            writer.execute('PRAGMA wal_autocheckpoint=0')
            writer.execute('INSERT INTO sources VALUES (?,?)',('c'*64,7)); writer.commit()
            before=self.rows(self.path)
            store=EvidenceStore(self.path)
            self.assertEqual(self.rows(self.path),before)
            backup=next(self.path.parent.glob('*.bak'))
            self.assertEqual(self.rows(backup),before)
            self.assertEqual(self.version(backup),1)
            for i in ids: self.assertTrue(store.verify_snapshot(i)['valid'])
