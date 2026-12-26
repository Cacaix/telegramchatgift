from __future__ import annotations

import sqlite3
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from studio.adapters.catalog import LocalMedia
from studio.adapters.jobs import Jobs
from studio.adapters.results import Results
from studio.errors import Problem
from studio.media.application import Catalog
from studio.production.application import Production
from studio.production.domain import Job, State
from studio.staging.application import prepare

from .test_staging import example


class FakeHost:
    calls = 0
    failure = None

    def check(self):
        return {"stub": True}

    def render(self, plan, work, lease):
        self.calls += 1
        (work / "bundle").mkdir()
        (work / "bundle/video.mp4").write_bytes(b"synthetic test payload")
        if self.failure:
            raise self.failure
        return {
            "initializationMs": 1,
            "captureMs": 10,
            "encodeDrainMs": 2,
            "wallMs": 13,
            "planDigest": plan.sha,
        }


class FakeVerifier:
    failure = None

    def verify(self, folder, snapshot, observations, lease, *, contact=True):
        if self.failure:
            raise self.failure
        if observations["planDigest"] != snapshot.sha:
            raise ValueError("Wrong proof")
        if contact:
            (folder / "contact.png").write_bytes(b"contact test data")
        return {"automatic": "passed", "manualReview": "pending"}


class JobsTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.jobs = Jobs(self.root)
        self.store = Results(self.root)
        self.media = LocalMedia(self.root)
        self.host = FakeHost()
        self.verify = FakeVerifier()
        self.system = Production(
            self.jobs,
            self.store,
            self.media,
            self.host,
            self.verify,
            clock=time.monotonic,
            storage_exceptions=(OSError, sqlite3.Error),
        )
        self.prepared = prepare(example(), Catalog(self.media))
        self.messages = []

    def execute(self, key="a"):
        return self.system.render(self.prepared, key, self.messages.append)

    def test_domain_rejects_skipped_transitions_and_missing_proof(self):
        queued = Job("job", "key", "sha")
        with self.assertRaises(ValueError):
            queued.advance(State.VERIFYING)
        with self.assertRaises(ValueError):
            queued.advance(State.FAILED)
        verifying = queued.advance(State.RENDERING).advance(State.VERIFYING)
        with self.assertRaises(ValueError):
            verifying.advance(State.COMPLETED)
        failed = verifying.advance(State.FAILED, error=Problem("VIDEO_INVALID", "Test"))
        with self.assertRaises(ValueError):
            failed.advance(State.RENDERING)

    def test_stale_cas_fails_without_history_change(self):
        job = self.jobs.reserve("one", self.prepared.plan.sha)
        self.jobs.save(job, job.advance(State.RENDERING))
        with self.assertRaises(sqlite3.IntegrityError):
            self.jobs.save(job, job.advance(State.FAILED, error=Problem("TEST", "Test")))
        self.assertEqual(len(self.jobs.history(job.id)), 2)

    def test_success_and_retry(self):
        data = self.execute()
        self.assertEqual([x["state"] for x in self.messages], ["Queued", "Rendering", "Verifying"])
        self.assertTrue(all("paths" not in msg for msg in self.messages))
        self.assertEqual(data["state"], "Completed")
        self.assertTrue(all(Path(p).is_file() for p in data["paths"].values()))
        self.assertEqual(self.execute()["jobId"], data["jobId"])
        self.assertEqual(self.host.calls, 1)
        self.assertEqual(self.system.status(data["jobId"])["videoDigest"], data["videoDigest"])
        self.assertEqual(
            [h["state"] for h in self.jobs.history(data["jobId"])],
            ["Queued", "Rendering", "Verifying", "Completed"],
        )
        other = self.execute("b")
        self.assertNotEqual(data["jobId"], other["jobId"])
        self.assertTrue(Path(data["paths"]["video"]).exists())

    def test_conflict_and_busy(self):
        with self.jobs.exclusive():
            first = self.jobs.reserve("one", self.prepared.plan.sha)
            self.assertEqual(self.execute("one")["jobId"], first.id)
            with self.assertRaises(Problem) as e:
                self.execute("another")
            self.assertEqual(e.exception.code, "WORKER_BUSY")
            self.assertIsNone(self.jobs.by_key("another"))
            self.assertEqual(self.system.status(first.id)["state"], "Queued")
            self.jobs.reserve("different", "a" * 64)
            with self.assertRaises(Problem) as e:
                self.execute("different")
            self.assertEqual(e.exception.code, "KEY_CONFLICT")
        self.assertEqual(self.host.calls, 0)

    def test_tampering_hides_the_result(self):
        for kind in ("contact", "receipt", "video"):
            data = self.execute(kind)
            Path(data["paths"][kind]).write_bytes(b"corrupted")
            for action in (
                lambda data=data: self.system.status(data["jobId"]),
                lambda kind=kind: self.execute(kind),
            ):
                with self.assertRaises(Problem) as ctx:
                    action()
                self.assertEqual(ctx.exception.code, "RESULT_UNAVAILABLE")
            self.assertEqual(self.jobs.get(data["jobId"]).state, "Completed")
        self.assertEqual(self.host.calls, 3)

    def test_failures_are_terminal(self):
        for stage, code in (
            ("render", "RENDER_FAILED"),
            ("encode", "ENCODE_FAILED"),
            ("render", "STAGE_TIMEOUT"),
            ("verify", "VIDEO_INVALID"),
        ):
            error = Problem(code, "Failure", stage=stage, exit_code=4)
            self.verify.failure = error if stage == "verify" else None
            self.host.failure = error if stage != "verify" else None
            with self.assertRaises(Problem) as ctx:
                self.execute(code)
            self.assertIsNotNone(ctx.exception.job)
            data = self.execute(code)
            self.assertEqual(data["state"], "Failed")
            self.assertEqual(data["code"], code)
            self.assertEqual(data["stage"], stage)
            self.assertNotIn("paths", data)
        self.assertEqual(self.host.calls, 4)

    def test_failed_storage_does_not_publish(self):
        with (
            patch.object(self.store, "publish", side_effect=OSError("test disk full")),
            self.assertRaises(Problem) as e,
        ):
            self.execute()
        self.assertEqual(e.exception.exit_code, 5)
        self.assertEqual(self.jobs.by_key("a").state, "Failed")
        self.assertEqual(self.jobs.by_key("a").code, "STORAGE_ERROR")

    def test_orphans_and_repeated_recovery(self):
        orphan_ids = []
        for i in range(3):
            job = self.jobs.reserve("k" + str(i), self.prepared.plan.sha)
            self.store.freeze(self.prepared)
            self.store.start(job)
            orphan_ids.append(job.id)
            for state in [State.RENDERING, State.VERIFYING][:i]:
                job = self.jobs.save(job, job.advance(state))
        self.assertCountEqual(self.system.recover(), orphan_ids)
        self.assertFalse(self.system.recover())
        for job_id in orphan_ids:
            self.assertEqual(self.jobs.get(job_id).code, "JOB_INTERRUPTED")
            self.assertFalse((self.root / "work" / job_id).exists())

    def test_rename_crash_recovers_without_second_render(self):
        original = self.jobs.save

        def fail_final(prev, new):
            if new.state == "Completed":
                raise sqlite3.OperationalError("simulated failure")
            return original(prev, new)

        with patch.object(self.jobs, "save", side_effect=fail_final), self.assertRaises(Problem) as ctx:
            self.execute()
        job_id = ctx.exception.job
        self.assertEqual(self.jobs.get(job_id).state, "Verifying")
        self.assertNotIn("paths", self.system.status(job_id))
        self.assertEqual(self.system.recover(), [job_id])
        self.assertEqual(self.system.status(job_id)["state"], "Completed")
        self.assertFalse(self.system.recover())
        self.assertEqual(self.execute()["jobId"], job_id)
        self.assertEqual(self.host.calls, 1)

    def test_recovery_quarantines_an_invalid_bundle(self):
        def crash_after_publish(*args, **kwargs):
            real(*args, **kwargs)
            raise OSError("fsync failed")

        real = self.store.publish
        with (
            patch.object(self.store, "publish", side_effect=crash_after_publish),
            self.assertRaises(Problem) as ctx,
        ):
            self.execute()
        job_id = ctx.exception.job
        (self.store.results / job_id / "contact.png").unlink()
        self.assertEqual(self.system.recover(), [job_id])
        self.assertEqual(self.jobs.get(job_id).state, "Failed")
        self.assertTrue((self.root / "quarantine" / job_id).exists())
        self.assertFalse(self.system.recover())

    def test_terminal_jobs_never_reopen_when_recovering(self):
        data = self.execute()
        self.assertEqual(self.system.recover(), [])
        self.assertEqual(self.execute()["jobId"], data["jobId"])
        self.assertEqual(self.host.calls, 1)
