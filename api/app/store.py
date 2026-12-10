"""SQLite-backed job store."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    filename TEXT NOT NULL,
    language TEXT NOT NULL,
    transcript_mode TEXT NOT NULL,
    word_timestamps INTEGER NOT NULL,
    media_duration REAL,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    error TEXT,
    translate_to TEXT,
    result_json TEXT
)
"""


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


class JobStore:
    """Small synchronous store; every call is short enough for the event loop."""

    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            self.data_dir / "jobs.db", check_same_thread=False
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock, self._conn:
            self._conn.execute(_SCHEMA)
            columns = {
                row["name"]
                for row in self._conn.execute("PRAGMA table_info(jobs)")
            }
            if "translate_to" not in columns:
                self._conn.execute(
                    "ALTER TABLE jobs ADD COLUMN translate_to TEXT"
                )

    # -- helpers ---------------------------------------------------------
    @staticmethod
    def _row_to_job(row: sqlite3.Row, include_result: bool) -> dict[str, Any]:
        job: dict[str, Any] = {
            "id": row["id"],
            "status": row["status"],
            "filename": row["filename"],
            "language": row["language"],
            "translate_to": row["translate_to"],
            "transcript_mode": row["transcript_mode"],
            "word_timestamps": bool(row["word_timestamps"]),
            "media_duration": row["media_duration"],
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
            "error": row["error"],
        }
        if include_result:
            job["result"] = (
                json.loads(row["result_json"]) if row["result_json"] else None
            )
        return job

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- CRUD ------------------------------------------------------------
    def create(
        self,
        *,
        filename: str,
        language: str,
        transcript_mode: str,
        word_timestamps: bool,
        media_duration: float | None,
        job_id: str | None = None,
        translate_to: str | None = None,
    ) -> dict[str, Any]:
        job_id = job_id or uuid.uuid4().hex
        created_at = utc_now()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO jobs (
                    id, status, filename, language, transcript_mode,
                    word_timestamps, media_duration, created_at, translate_to
                ) VALUES (?, 'queued', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    filename,
                    language,
                    transcript_mode,
                    1 if word_timestamps else 0,
                    media_duration,
                    created_at,
                    translate_to,
                ),
            )
            row = self._conn.execute(
                "SELECT * FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return self._row_to_job(row, include_result=True)

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return self._row_to_job(row, include_result=True) if row else None

    def list(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM jobs
                ORDER BY created_at DESC, rowid DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
        return [self._row_to_job(row, include_result=False) for row in rows]

    def next_queued(self) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT * FROM jobs
                WHERE status = 'queued'
                ORDER BY created_at ASC, rowid ASC
                LIMIT 1
                """
            ).fetchone()
        return self._row_to_job(row, include_result=False) if row else None

    def mark_processing(self, job_id: str) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE jobs SET status = 'processing', started_at = ? WHERE id = ?",
                (utc_now(), job_id),
            )
            return cursor.rowcount > 0

    def mark_completed(self, job_id: str, result: dict[str, Any]) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                """
                UPDATE jobs
                SET status = 'completed', completed_at = ?, result_json = ?,
                    error = NULL
                WHERE id = ?
                """,
                (
                    utc_now(),
                    json.dumps(result, ensure_ascii=False, separators=(",", ":")),
                    job_id,
                ),
            )
            return cursor.rowcount > 0

    def mark_failed(self, job_id: str, error: str) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                """
                UPDATE jobs
                SET status = 'failed', completed_at = ?, error = ?
                WHERE id = ?
                """,
                (utc_now(), error, job_id),
            )
            return cursor.rowcount > 0

    def delete(self, job_id: str) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "DELETE FROM jobs WHERE id = ?", (job_id,)
            )
            return cursor.rowcount > 0

    def requeue_interrupted(self) -> int:
        """Move jobs left in ``processing`` back to ``queued`` (startup)."""

        with self._lock, self._conn:
            cursor = self._conn.execute(
                """
                UPDATE jobs
                SET status = 'queued', started_at = NULL
                WHERE status = 'processing'
                """
            )
            return cursor.rowcount
