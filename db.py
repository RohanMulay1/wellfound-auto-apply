"""
db.py — local SQLite job tracker.

Ensures the agent never applies to the same job twice across runs.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from models import ApplicationResult, ApplicationStatus
from config import settings

logger = logging.getLogger(__name__)

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    job_key     TEXT    NOT NULL UNIQUE,
    title       TEXT,
    company     TEXT,
    url         TEXT,
    status      TEXT    NOT NULL,
    applied_at  TEXT,
    notes       TEXT
);
"""


class JobDB:
    def __init__(self, db_path: Path | None = None) -> None:
        self._path = db_path or settings.db_path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._conn:
            self._conn.execute(_CREATE_TABLE)
        logger.info("JobDB opened: %s", self._path)

    def is_already_seen(self, job_key: str) -> bool:
        row = self._conn.execute("SELECT id FROM jobs WHERE job_key = ?", (job_key,)).fetchone()
        return row is not None

    def get_stats(self) -> dict[str, int]:
        rows = self._conn.execute("SELECT status, COUNT(*) as cnt FROM jobs GROUP BY status").fetchall()
        return {row["status"]: row["cnt"] for row in rows}

    def record_result(self, result: ApplicationResult) -> None:
        job = result.job
        now = datetime.now().isoformat(timespec="seconds")
        with self._conn:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO jobs (job_key, title, company, url, status, applied_at, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.job_key,
                    job.title,
                    job.company,
                    job.url,
                    result.status.value,
                    now if result.status == ApplicationStatus.APPLIED else None,
                    result.notes[:500] if result.notes else None,
                ),
            )

    def record_seen(self, job) -> None:
        """Mark a job as seen (without a full result) so it isn't re-processed."""
        with self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO jobs (job_key, title, company, url, status, applied_at, notes) "
                "VALUES (?, ?, ?, ?, 'seen', NULL, NULL)",
                (job.job_key, job.title, job.company, job.url),
            )

    def close(self) -> None:
        self._conn.close()
        logger.info("JobDB closed")

    def __enter__(self) -> "JobDB":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
