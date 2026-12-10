"""Persistent, immutable analytical evidence snapshots.

The store does not perform musical analysis or audio rendering.
Theory, MIDI performance and acoustic evidence remain separate
analytical domains sharing a content-identified MIDI source.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import tempfile
import os

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


SCHEMA_VERSION = 2

DOMAINS = {
    "theory",
    "performance",
    "acoustic",
    "melodic",
}

SHA256 = re.compile(r"[0-9a-f]{64}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    byte_count INTEGER NOT NULL CHECK(byte_count >= 0)
);

CREATE TABLE IF NOT EXISTS analyses (
    analysis_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    domain TEXT NOT NULL
        CHECK(domain IN ('theory','performance','acoustic','melodic')),
    method_version TEXT NOT NULL,
    configuration_json TEXT NOT NULL,
    realization_id TEXT,
    evidence_count INTEGER NOT NULL CHECK(evidence_count >= 0),
    evidence_sha256 TEXT NOT NULL,
    CHECK(
        (domain = 'acoustic' AND realization_id IS NOT NULL)
        OR
        (domain != 'acoustic' AND realization_id IS NULL)
    )
);

CREATE TABLE IF NOT EXISTS evidence (
    analysis_id TEXT NOT NULL
        REFERENCES analyses(analysis_id),
    record_id TEXT NOT NULL,
    category TEXT NOT NULL,
    ordinal INTEGER NOT NULL CHECK(ordinal >= 0),
    measure_start INTEGER,
    measure_end INTEGER,
    channel INTEGER,
    payload_json TEXT NOT NULL,

    PRIMARY KEY(analysis_id,record_id),
    UNIQUE(analysis_id,ordinal),

    CHECK(
        (measure_start IS NULL AND measure_end IS NULL)
        OR
        (
            measure_start >= 1
            AND measure_end >= measure_start
        )
    ),

    CHECK(channel IS NULL OR channel BETWEEN 0 AND 15)
);

CREATE INDEX IF NOT EXISTS analysis_source_domain
ON analyses(source_id,domain);

CREATE INDEX IF NOT EXISTS evidence_category
ON evidence(analysis_id,category,ordinal);

CREATE INDEX IF NOT EXISTS evidence_location
ON evidence(analysis_id,measure_start,measure_end);

CREATE INDEX IF NOT EXISTS evidence_channel
ON evidence(analysis_id,channel,ordinal);
"""


def require_digest(value,label):

    if not isinstance(value,str) or not SHA256.fullmatch(value):
        raise ValueError(f"Invalid {label}")


def require_text(value,label):

    if (
        not isinstance(value,str)
        or not value.strip()
        or len(value)>256
    ):
        raise ValueError(f"Invalid {label}")


def canonical_json(value):

    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",",":"),
    )


def digest_json(value):

    return hashlib.sha256(
        canonical_json(value).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True,slots=True)
class SourceIdentity:

    source_id: str
    byte_count: int

    def __post_init__(self):

        require_digest(self.source_id,"source identity")

        if type(self.byte_count) is not int or self.byte_count<0:
            raise ValueError("Invalid source byte count")


@dataclass(frozen=True,slots=True)
class AnalysisIdentity:

    source_id: str
    domain: str
    method_version: str
    configuration_json: str
    realization_id: str | None = None

    def __post_init__(self):

        require_digest(self.source_id,"source identity")
        require_text(self.method_version,"method version")

        if self.domain not in DOMAINS:
            raise ValueError("Invalid analytical domain")

        if self.domain=="acoustic":

            require_digest(
                self.realization_id,
                "acoustic realization identity",
            )

        elif self.realization_id is not None:

            raise ValueError(
                "Nonacoustic analysis cannot have realization identity"
            )

        config = json.loads(self.configuration_json)

        if not isinstance(config,dict):
            raise ValueError("Configuration must be an object")

        if canonical_json(config)!=self.configuration_json:
            raise ValueError("Noncanonical configuration")

    @classmethod
    def create(
        cls,source_id,domain,method_version,
        configuration=None,realization_id=None,
    ):

        return cls(
            source_id,
            domain,
            method_version,
            canonical_json(
                {} if configuration is None
                else configuration
            ),
            realization_id,
        )

    @property
    def analysis_id(self):

        return digest_json({
            "identity_version":1,
            "source_id":self.source_id,
            "domain":self.domain,
            "method_version":self.method_version,
            "configuration":
                json.loads(self.configuration_json),
            "realization_id":self.realization_id,
        })


@dataclass(frozen=True,slots=True)
class EvidenceRecord:

    record_id: str
    category: str
    payload: object
    measure_start: int | None = None
    measure_end: int | None = None
    channel: int | None = None

    def __post_init__(self):

        require_text(self.record_id,"record identifier")
        require_text(self.category,"evidence category")

        a,b = self.measure_start,self.measure_end

        if a is not None or b is not None:

            if (
                type(a) is not int
                or type(b) is not int
                or not 1<=a<=b
            ):
                raise ValueError("Invalid musical extent")

        if self.channel is not None:

            if (
                type(self.channel) is not int
                or not 0<=self.channel<=15
            ):
                raise ValueError("Invalid MIDI channel")


class EvidenceConflictError(RuntimeError):
    """Different evidence supplied under an existing identity."""


class EvidenceStore:

    def __init__(self,path):

        self.path = Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)

        with closing(self._connect()) as db:

            version = db.execute(
                "PRAGMA user_version"
            ).fetchone()[0]

            if version==0:

                existing = db.execute(
                    """
                    SELECT name FROM sqlite_master
                    WHERE type='table'
                    AND name NOT LIKE 'sqlite_%'
                    """
                ).fetchall()

                if existing:

                    raise ValueError(
                        "Unrecognized existing database"
                    )

                db.executescript(
                    "BEGIN IMMEDIATE;\n"
                    + SCHEMA
                    + f"\nPRAGMA user_version={SCHEMA_VERSION};"
                    + "\nCOMMIT;"
                )

            elif version == 1:
                self._migrate_v1(db)

            elif version!=SCHEMA_VERSION:

                raise ValueError(
                    f"Unsupported evidence schema: {version}"
                )

    def _migrate_v1(self, db):
        """Upgrade only the recognized v1 schema; retain a consistent v1 backup."""
        old_schema = SCHEMA.replace(
            "('theory','performance','acoustic','melodic')",
            "('theory','performance','acoustic')",
        )
        def inventory(conn):
            return [tuple(r) for r in conn.execute(
                "SELECT type,name,tbl_name,sql FROM sqlite_master "
                "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
            )]
        with closing(sqlite3.connect(':memory:')) as reference:
            reference.executescript(old_schema)
            expected = inventory(reference)
        db.execute('PRAGMA foreign_keys=OFF')
        backup = None
        try:
            db.execute('BEGIN IMMEDIATE')
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version == SCHEMA_VERSION:
                db.rollback()
                return
            if version != 1 or inventory(db) != expected:
                raise ValueError('Unrecognized v1 evidence schema')
            if ([r[0] for r in db.execute('PRAGMA integrity_check')] != ['ok']
                    or db.execute('PRAGMA foreign_key_check').fetchone() is not None):
                raise ValueError('Invalid v1 evidence database')
            fd, name = tempfile.mkstemp(prefix=self.path.name+'.v1-', suffix='.bak', dir=self.path.parent)
            os.close(fd)
            backup = Path(name)
            # A separate read connection sees the committed snapshot while
            # BEGIN IMMEDIATE prevents competing writers during the backup.
            try:
                with closing(sqlite3.connect(str(self.path), timeout=30)) as src, \
                     closing(sqlite3.connect(str(backup))) as dst:
                    src.backup(dst)
                    if (dst.execute('PRAGMA user_version').fetchone()[0] != 1
                            or dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok'):
                        raise ValueError('Invalid v1 backup')
                with backup.open('rb') as f:
                    os.fsync(f.fileno())
                directory_fd = os.open(str(backup.parent), os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except BaseException:
                backup.unlink(missing_ok=True)
                raise
            # Rebuild the parent table without changing child rows or ordinals.
            ddl = SCHEMA.split('CREATE TABLE IF NOT EXISTS analyses (', 1)[1].split(';', 1)[0]
            db.execute('CREATE TABLE analyses_v2 (' + ddl)
            db.execute('INSERT INTO analyses_v2 SELECT * FROM analyses')
            if db.execute('SELECT COUNT(*) FROM analyses_v2').fetchone()[0] != db.execute('SELECT COUNT(*) FROM analyses').fetchone()[0]:
                raise ValueError('Analysis count changed during migration')
            db.execute('DROP TABLE analyses')
            db.execute('ALTER TABLE analyses_v2 RENAME TO analyses')
            db.execute('CREATE INDEX analysis_source_domain ON analyses(source_id,domain)')
            if (db.execute('PRAGMA foreign_key_check').fetchone() is not None
                    or [r[0] for r in db.execute('PRAGMA integrity_check')] != ['ok']):
                raise ValueError('Migrated database integrity failure')
            db.execute(f'PRAGMA user_version={SCHEMA_VERSION}')
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.execute('PRAGMA foreign_keys=ON')

    def _connect(self):

        db = sqlite3.connect(
            str(self.path),timeout=30
        )

        db.row_factory = sqlite3.Row

        db.execute("PRAGMA foreign_keys=ON")

        return db

    def publish(
        self,
        source: SourceIdentity,
        identity: AnalysisIdentity,
        records: Iterable[EvidenceRecord],
        *, replace=False,
    ):

        """Atomically publish a complete analytical snapshot.

        Returns False for identical evidence already present,
        True for a newly published snapshot.

        A different record collection under the same analysis
        identity is a conflict unless replacement is explicitly requested.
        """

        if source.source_id!=identity.source_id:

            raise ValueError(
                "Analysis and source identities differ"
            )

        analysis_id = identity.analysis_id

        with closing(self._connect()) as db:

            with db:

                db.execute("BEGIN IMMEDIATE")

                db.execute(
                    """
                    INSERT OR IGNORE INTO sources
                    VALUES (?,?)
                    """,
                    (
                        source.source_id,
                        source.byte_count,
                    ),
                )

                size = db.execute(
                    """
                    SELECT byte_count FROM sources
                    WHERE source_id=?
                    """,
                    (source.source_id,),
                ).fetchone()[0]

                if size!=source.byte_count:

                    raise EvidenceConflictError(
                        "Source byte count conflict"
                    )

                previous = db.execute(
                    """
                    SELECT evidence_count,evidence_sha256
                    FROM analyses WHERE analysis_id=?
                    """,
                    (analysis_id,),
                ).fetchone()

                if previous is None:

                    db.execute(
                        """
                        INSERT INTO analyses VALUES
                        (?,?,?,?,?,?,?,?)
                        """,
                        (
                            analysis_id,
                            source.source_id,
                            identity.domain,
                            identity.method_version,
                            identity.configuration_json,
                            identity.realization_id,
                            0,
                            "pending",
                        ),
                    )

                if previous is not None and replace:
                    db.execute("DELETE FROM evidence WHERE analysis_id=?", (analysis_id,))
                    previous = None

                digest = hashlib.sha256()
                count = 0
                seen = set()

                for ordinal,record in enumerate(records):

                    if not isinstance(record,EvidenceRecord):

                        raise TypeError(
                            "Expected EvidenceRecord"
                        )

                    if record.record_id in seen:

                        raise ValueError(
                            "Duplicate evidence record identifier"
                        )

                    seen.add(record.record_id)

                    payload = canonical_json(
                        record.payload
                    )

                    values = (
                        record.record_id,
                        record.category,
                        ordinal,
                        record.measure_start,
                        record.measure_end,
                        record.channel,
                        payload,
                    )

                    encoded = canonical_json(
                        values
                    ).encode("utf-8")

                    digest.update(encoded)
                    digest.update(b"\n")

                    count += 1

                    if previous is None:

                        db.execute(
                            """
                            INSERT INTO evidence VALUES
                            (?,?,?,?,?,?,?,?)
                            """,
                            (analysis_id,*values),
                        )

                checksum = digest.hexdigest()

                if previous is not None:

                    if (
                        previous["evidence_count"]!=count
                        or previous["evidence_sha256"]!=checksum
                    ):

                        raise EvidenceConflictError(
                            "Existing analysis evidence differs"
                        )

                    return False

                db.execute(
                    """
                    UPDATE analyses
                    SET evidence_count=?,
                        evidence_sha256=?
                    WHERE analysis_id=?
                    """,
                    (count,checksum,analysis_id),
                )

                return True

    def analysis(self,analysis_id):

        require_digest(
            analysis_id,"analysis identity"
        )

        with closing(self._connect()) as db:

            row = db.execute(
                """
                SELECT * FROM analyses
                WHERE analysis_id=?
                """,
                (analysis_id,),
            ).fetchone()

            return dict(row) if row else None

    def analyses(self,source_id,domain=None):

        require_digest(source_id,"source identity")

        sql = """
            SELECT * FROM analyses
            WHERE source_id=?
        """

        args = [source_id]

        if domain is not None:

            if domain not in DOMAINS:
                raise ValueError("Invalid analytical domain")

            sql += " AND domain=?"
            args.append(domain)

        sql += " ORDER BY domain,analysis_id"

        with closing(self._connect()) as db:

            return [
                dict(row)
                for row in db.execute(sql,args)
            ]

    def iter_records(self,analysis_id):

        require_digest(
            analysis_id,"analysis identity"
        )

        with closing(self._connect()) as db:

            rows = db.execute(
                """
                SELECT * FROM evidence
                WHERE analysis_id=?
                ORDER BY ordinal
                """,
                (analysis_id,),
            )

            for row in rows:

                yield EvidenceRecord(
                    record_id=row["record_id"],
                    category=row["category"],
                    payload=json.loads(
                        row["payload_json"]
                    ),
                    measure_start=row["measure_start"],
                    measure_end=row["measure_end"],
                    channel=row["channel"],
                )

    def categories(self, analysis_id):

        """Inventory available evidence without decoding payloads."""

        require_digest(analysis_id, "analysis identity")

        with closing(self._connect()) as db:

            return [
                dict(row) for row in db.execute(
                    """
                    SELECT category,
                           COUNT(*) AS record_count,
                           SUM(LENGTH(CAST(payload_json AS BLOB)))
                               AS payload_bytes,
                           MIN(measure_start) AS first_measure,
                           MAX(measure_end) AS last_measure,
                           MAX(LENGTH(CAST(payload_json AS BLOB)))
                               AS largest_payload_bytes
                    FROM evidence
                    WHERE analysis_id=?
                    GROUP BY category
                    ORDER BY category
                    """,
                    (analysis_id,),
                )
            ]

    def record(self, analysis_id, record_id, *,
               max_payload_bytes=65536):

        """Retrieve one explicitly selected evidence record."""

        require_digest(analysis_id, "analysis identity")
        require_text(record_id, "record identifier")

        if (
            type(max_payload_bytes) is not int
            or max_payload_bytes < 1
        ):
            raise ValueError("Invalid payload budget")

        with closing(self._connect()) as db:

            row = db.execute(
                """
                SELECT record_id,category,
                       measure_start,measure_end,channel,
                       LENGTH(CAST(payload_json AS BLOB))
                           AS payload_bytes,
                       CASE
                           WHEN LENGTH(CAST(payload_json AS BLOB)) <= ?
                           THEN payload_json
                           ELSE NULL
                       END AS payload_json
                FROM evidence
                WHERE analysis_id=? AND record_id=?
                """,
                (
                    max_payload_bytes,
                    analysis_id,
                    record_id,
                ),
            ).fetchone()

        if row is None:
            return None

        if row["payload_json"] is None:
            raise ValueError(
                "Evidence exceeds payload budget: "
                f"{row['payload_bytes']} bytes"
            )

        return EvidenceRecord(
            row["record_id"],
            row["category"],
            json.loads(row["payload_json"]),
            row["measure_start"],
            row["measure_end"],
            row["channel"],
        )

    def _selection(
        self, analysis_id, *,
        category=None,
        measure_start=None,
        measure_end=None,
        channel=None,
        include_unlocated=False,
    ):

        require_digest(analysis_id, "analysis identity")

        clauses = ["analysis_id=?"]
        args = [analysis_id]

        if category is not None:

            require_text(category, "evidence category")
            clauses.append("category=?")
            args.append(category)

        a, b = measure_start, measure_end

        if a is not None or b is not None:

            if (
                type(a) is not int
                or type(b) is not int
                or not 1 <= a <= b
            ):
                raise ValueError("Invalid query extent")

            condition = (
                "(measure_start <= ? AND measure_end >= ?)"
            )

            if include_unlocated:

                condition = (
                    "(" + condition
                    + " OR measure_start IS NULL)"
                )

            clauses.append(condition)
            args.extend((b, a))

        if channel is not None:

            if type(channel) is not int or not 0 <= channel <= 15:
                raise ValueError("Invalid query channel")

            clauses.append("channel=?")
            args.append(channel)

        return " AND ".join(clauses), args

    def catalog(
        self, analysis_id, *,
        category=None,
        measure_start=None,
        measure_end=None,
        channel=None,
        include_unlocated=False,
        limit=100,
        offset=0,
    ):

        """Return bounded record metadata in musical order.

        Located records precede unlocated records.
        Musical extents are inclusive and one-based.
        Channel filters require an explicitly matching channel.
        """

        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Invalid record limit")

        if type(offset) is not int or offset < 0:
            raise ValueError("Invalid record offset")

        where, args = self._selection(
            analysis_id,
            category=category,
            measure_start=measure_start,
            measure_end=measure_end,
            channel=channel,
            include_unlocated=include_unlocated,
        )

        with closing(self._connect()) as db:

            rows = db.execute(
                f"""
                SELECT record_id,category,ordinal,
                       measure_start,measure_end,channel,
                       LENGTH(CAST(payload_json AS BLOB))
                           AS payload_bytes
                FROM evidence
                WHERE {where}
                ORDER BY
                    measure_start IS NULL,
                    measure_start,
                    measure_end,
                    ordinal
                LIMIT ? OFFSET ?
                """,
                (*args, limit + 1, offset),
            ).fetchall()

        more = len(rows) > limit
        rows = rows[:limit]

        return {
            "analysis_id": analysis_id,
            "offset": offset,
            "records": [dict(row) for row in rows],
            "next_offset": (
                offset + len(rows) if more else None
            ),
        }

    def query(
        self, analysis_id, *,
        category=None,
        measure_start=None,
        measure_end=None,
        channel=None,
        include_unlocated=False,
        limit=100,
        offset=0,
        max_payload_bytes=65536,
    ):

        """Retrieve a chronological prefix within explicit budgets.

        Oversized records are never silently omitted.
        A blocked record can be inspected through its metadata
        and explicitly retrieved with a larger budget.
        """

        if (
            type(max_payload_bytes) is not int
            or max_payload_bytes < 1
        ):
            raise ValueError("Invalid payload budget")

        page = self.catalog(
            analysis_id,
            category=category,
            measure_start=measure_start,
            measure_end=measure_end,
            channel=channel,
            include_unlocated=include_unlocated,
            limit=limit,
            offset=offset,
        )

        results = []
        used = 0
        blocked = None

        for metadata in page["records"]:

            size = metadata["payload_bytes"]

            if used + size > max_payload_bytes:

                blocked = metadata
                break

            record = self.record(
                analysis_id,
                metadata["record_id"],
                max_payload_bytes=max_payload_bytes-used,
            )

            if record is None:
                raise RuntimeError(
                    "Published evidence disappeared"
                )

            results.append(record)
            used += size

        return {
            "analysis_id": analysis_id,
            "records": results,
            "payload_bytes": used,
            "blocked_record": blocked,
            "next_offset": (
                offset + len(results)
                if blocked is not None
                else page["next_offset"]
            ),
        }

    def verify_snapshot(self, analysis_id):

        """Recompute the published ordered evidence checksum."""

        require_digest(analysis_id, "analysis identity")

        with closing(self._connect()) as db:

            metadata = db.execute(
                """
                SELECT evidence_count,evidence_sha256
                FROM analyses
                WHERE analysis_id=?
                """,
                (analysis_id,),
            ).fetchone()

            if metadata is None:
                return None

            rows = db.execute(
                """
                SELECT record_id,category,ordinal,
                       measure_start,measure_end,channel,
                       payload_json
                FROM evidence
                WHERE analysis_id=?
                ORDER BY ordinal
                """,
                (analysis_id,),
            )

            digest = hashlib.sha256()
            count = 0

            for row in rows:

                digest.update(
                    canonical_json(tuple(row)).encode("utf-8")
                )

                digest.update(b"\n")
                count += 1

        checksum = digest.hexdigest()

        return {
            "analysis_id": analysis_id,
            "record_count": count,
            "expected_record_count": metadata["evidence_count"],
            "evidence_sha256": checksum,
            "expected_sha256": metadata["evidence_sha256"],
            "valid": (
                count == metadata["evidence_count"]
                and checksum == metadata["evidence_sha256"]
            ),
        }

    def integrity(self):

        with closing(self._connect()) as db:

            database_check = [
                r[0] for r in db.execute(
                    "PRAGMA integrity_check"
                )
            ]

            foreign_key_errors = [
                tuple(r) for r in db.execute(
                    "PRAGMA foreign_key_check"
                )
            ]

            count_errors = [
                r[0] for r in db.execute(
                    """
                    SELECT a.analysis_id
                    FROM analyses a
                    WHERE a.evidence_count != (
                        SELECT COUNT(*)
                        FROM evidence e
                        WHERE e.analysis_id=a.analysis_id
                    )
                    """
                )
            ]

        return {
            "database_check":database_check,
            "foreign_key_errors":foreign_key_errors,
            "count_errors":count_errors,
            "valid":(
                database_check==["ok"]
                and not foreign_key_errors
                and not count_errors
            ),
        }
