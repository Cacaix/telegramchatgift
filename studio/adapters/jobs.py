"""SQLite owns job identity and history. Each write is a short transaction."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import astuple
from pathlib import Path
from uuid import uuid4

from studio.errors import Problem
from studio.production.domain import Job, State

from .files import lock_file

DDL = """
CREATE TABLE IF NOT EXISTS jobs (
 id TEXT PRIMARY KEY, request_key TEXT NOT NULL UNIQUE, plan_digest TEXT NOT NULL,
 state TEXT NOT NULL, version INTEGER NOT NULL, code TEXT, stage TEXT, receipt_digest TEXT,
 video_digest TEXT, updated_ms INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS job_transitions (
 job_id TEXT NOT NULL REFERENCES jobs(id), version INTEGER NOT NULL, state TEXT NOT NULL,
 at_ms INTEGER NOT NULL, code TEXT, stage TEXT, PRIMARY KEY(job_id,version)
);
"""


class Jobs:
    def __init__(self, base: Path):
        self.base = base / "production"
        self.path = self.base / "jobs.sqlite"
        self.base.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(DDL)

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            with db:
                yield db

    def exclusive(self):
        return lock_file(self.base / "worker.lock", timeout=0.25)

    def _find(self, clause, args=()):
        with self._connect() as db:
            rows = db.execute(
                """SELECT id, request_key, plan_digest, state, version, code, stage,
                                        receipt_digest, video_digest FROM jobs WHERE """
                + clause,
                args,
            ).fetchall()
        return [Job(*r[:3], State(r[3]), *r[4:]) for r in rows]

    def by_key(self, key: str):
        result = self._find("request_key = ?", (key,))
        return result[0] if result else None

    def get(self, job_id: str):
        result = self._find("id = ?", (job_id,))
        if not result:
            raise Problem("JOB_NOT_FOUND", "Нет задания с таким ID.", stage="status", field="/jobId")
        return result[0]

    def pending(self):
        return self._find("state IN ('Queued','Rendering','Verifying')")

    def history(self, job_id):
        with self._connect() as db:
            rows = db.execute(
                """SELECT version,state,at_ms,code,stage FROM job_transitions
                                  WHERE job_id=? ORDER BY version""",
                (job_id,),
            ).fetchall()
            return [dict(zip(("version", "state", "atMs", "code", "stage"), r, strict=True)) for r in rows]

    @staticmethod
    def _history(db, job, now):
        db.execute(
            "INSERT INTO job_transitions VALUES (?,?,?,?,?,?)",
            (job.id, job.version, job.state, now, job.code, job.stage),
        )

    def reserve(self, key, sha):
        job = Job("job-" + uuid4().hex, key, sha)
        now = time.time_ns() // 1_000_000
        with self._connect() as db:
            db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)", (*astuple(job), now))
            self._history(db, job, now)
        return job

    def save(self, prev, new):
        now = time.time_ns() // 1_000_000
        with self._connect() as db:
            cur = db.execute(
                """UPDATE jobs SET state=?,version=?,code=?,stage=?,receipt_digest=?,
                            video_digest=?,updated_ms=? WHERE id=? AND version=? AND state=?""",
                (
                    new.state,
                    new.version,
                    new.code,
                    new.stage,
                    new.receipt_sha,
                    new.video_sha,
                    now,
                    prev.id,
                    prev.version,
                    prev.state,
                ),
            )
            if cur.rowcount != 1:
                raise sqlite3.IntegrityError("Stale job version")
            self._history(db, new, now)
        return new
