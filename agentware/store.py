from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    source_id TEXT PRIMARY KEY,
    generation TEXT NOT NULL,
    active_from TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    source_url TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_candidates (
    fingerprint TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    source_url TEXT NOT NULL,
    prior_generation TEXT NOT NULL,
    new_generation TEXT NOT NULL,
    prior_active_from TEXT NOT NULL,
    new_active_from TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS run_traces (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    trace_json TEXT NOT NULL
);
"""


def change_fingerprint(
    source_id: str,
    prior_active_from: str,
    new_active_from: str,
    prior_generation: str,
    new_generation: str,
) -> str:
    import hashlib

    blob = "|".join(
        [source_id, prior_active_from, new_active_from, prior_generation, new_generation]
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class AuditStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        with self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            for table in ("snapshots", "review_candidates"):
                columns = self._conn.execute(f"PRAGMA table_info({table})")
                if not any(column["name"] == "details_json" for column in columns):
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN details_json TEXT")

    def close(self) -> None:
        self._conn.close()

    def get_snapshot(self, source_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM snapshots WHERE source_id = ?", (source_id,)
        ).fetchone()
        return self._record(row) if row else None

    @staticmethod
    def _record(row: sqlite3.Row) -> dict[str, Any]:
        record = dict(row)
        details = record.pop("details_json")
        if details is not None:
            record["details"] = json.loads(details)
        return record

    def upsert_snapshot(
        self,
        source_id: str,
        generation: str,
        active_from: str,
        content_hash: str,
        source_url: str,
        updated_at: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO snapshots (
              source_id, generation, active_from, content_hash, source_url, updated_at, details_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_id) DO UPDATE SET
              generation=excluded.generation,
              active_from=excluded.active_from,
              content_hash=excluded.content_hash,
              source_url=excluded.source_url,
              updated_at=excluded.updated_at,
              details_json=excluded.details_json
            """,
            (source_id, generation, active_from, content_hash, source_url, updated_at,
             json.dumps(details) if details is not None else None),
        )
        self._conn.commit()

    def insert_candidate(
        self,
        fingerprint: str,
        source_id: str,
        source_url: str,
        prior_generation: str,
        new_generation: str,
        prior_active_from: str,
        new_active_from: str,
        effective_date: str,
        reason: str,
        created_at: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> bool:
        """Returns True if inserted, False if duplicate (idempotent)."""
        cur = self._conn.execute(
            """
            INSERT OR IGNORE INTO review_candidates (
              fingerprint, source_id, source_url, prior_generation, new_generation,
              prior_active_from, new_active_from, effective_date, reason, created_at, details_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                fingerprint,
                source_id,
                source_url,
                prior_generation,
                new_generation,
                prior_active_from,
                new_active_from,
                effective_date,
                reason,
                created_at,
                json.dumps(details) if details is not None else None,
            ),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def candidate_count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS n FROM review_candidates").fetchone()
        return int(row["n"])

    def list_candidates(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM review_candidates ORDER BY created_at"
        ).fetchall()
        return [self._record(row) for row in rows]

    def save_trace(
        self,
        run_id: str,
        started_at: str,
        finished_at: str | None,
        status: str,
        trace: dict[str, Any],
    ) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO run_traces (run_id, started_at, finished_at, status, trace_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (run_id, started_at, finished_at, status, json.dumps(trace, indent=2)),
        )
        self._conn.commit()

    def get_trace(self, run_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT trace_json FROM run_traces WHERE run_id = ?", (run_id,)
        ).fetchone()
        if not row:
            return None
        return json.loads(row["trace_json"])
