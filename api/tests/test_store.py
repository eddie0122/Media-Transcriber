"""Tests for the job store schema migration and translate_to column."""

from __future__ import annotations

import sqlite3

from app.store import JobStore

_OLD_SCHEMA = """
CREATE TABLE jobs (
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
    result_json TEXT
)
"""


def _insert_old_job(path, job_id="oldjob"):
    conn = sqlite3.connect(path)
    try:
        conn.execute(_OLD_SCHEMA)
        conn.execute(
            """
            INSERT INTO jobs (
                id, status, filename, language, transcript_mode,
                word_timestamps, created_at
            ) VALUES (?, 'completed', 'clip.m4a', 'ko', 'verbatim', 1,
                      '2026-01-01T00:00:00Z')
            """,
            (job_id,),
        )
        conn.commit()
    finally:
        conn.close()


def test_opens_old_database_and_adds_column(tmp_path):
    _insert_old_job(tmp_path / "jobs.db")
    store = JobStore(tmp_path)
    try:
        job = store.get("oldjob")
        assert job is not None
        assert job["translate_to"] is None
        created = store.create(
            filename="new.m4a",
            language="ko",
            transcript_mode="verbatim",
            word_timestamps=True,
            media_duration=1.0,
            translate_to="en",
        )
        assert created["translate_to"] == "en"
        assert store.get(created["id"])["translate_to"] == "en"
    finally:
        store.close()


def test_translate_to_defaults_to_none(tmp_path):
    store = JobStore(tmp_path)
    try:
        job = store.create(
            filename="clip.m4a",
            language="ko",
            transcript_mode="verbatim",
            word_timestamps=False,
            media_duration=None,
        )
        assert job["translate_to"] is None
    finally:
        store.close()


def test_list_and_next_queued_include_translate_to(tmp_path):
    store = JobStore(tmp_path)
    try:
        store.create(
            filename="clip.m4a",
            language="ko",
            transcript_mode="verbatim",
            word_timestamps=False,
            media_duration=None,
            translate_to="ja",
        )
        queued = store.next_queued()
        assert queued is not None
        assert queued["translate_to"] == "ja"
        assert store.list()[0]["translate_to"] == "ja"
    finally:
        store.close()
