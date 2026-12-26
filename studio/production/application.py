"""Use cases and outgoing ports for one local production worker."""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
from typing import Protocol

from studio.errors import Problem, storage_error
from studio.wire import Snapshot

from .domain import Job, State, validate_key


class JobRepository(Protocol):
    def exclusive(self) -> AbstractContextManager[int]: ...
    def by_key(self, key: str) -> Job | None: ...
    def get(self, job_id: str) -> Job: ...
    def pending(self) -> list[Job]: ...
    def reserve(self, key: str, sha: str) -> Job: ...
    def save(self, prev: Job, new: Job) -> Job: ...
    def history(self, job_id: str) -> list[dict]: ...


class Materials(Protocol):
    def lock(self) -> AbstractContextManager: ...
    def confirm(self, plan: dict) -> None: ...
    def stage(self, plan: dict, directory: Path) -> None: ...


class FramePipeline(Protocol):
    def check(self) -> dict: ...
    def render(self, plan: Snapshot, work: Path, lease: int) -> dict: ...


class Verifier(Protocol):
    def verify(
        self, folder: Path, snapshot: Snapshot, observations: dict, lease: int, *, contact: bool = True
    ) -> dict: ...


class ResultStore(Protocol):
    results: Path

    def freeze(self, prepared) -> None: ...
    def open_plan(self, job: Job) -> Snapshot: ...
    def start(self, job: Job) -> Path: ...
    def receipt(
        self, job: Job, folder: Path, checks: dict, versions: dict, stats: dict, timings: dict
    ) -> dict: ...
    def publish(self, job: Job, receipt: dict) -> str: ...
    def inspect(self, job: Job) -> tuple[dict, str, dict]: ...
    def paths(self, job: Job) -> dict: ...
    def quarantine(self, job: Job) -> None: ...
    def cleanup(self, job: Job) -> None: ...


class Production:
    def __init__(
        self,
        jobs: JobRepository,
        results: ResultStore,
        media: Materials,
        pipeline: FramePipeline,
        verifier: Verifier,
        *,
        clock,
        storage_exceptions=(OSError,),
    ):
        self.jobs, self.results, self.media = jobs, results, media
        self.pipeline, self.verifier, self.now = pipeline, verifier, clock
        self.storage_exceptions = storage_exceptions

    def _response(self, job, kind):
        data = {"type": kind, "jobId": job.id, "state": job.state, "planDigest": job.plan_sha}
        if job.state == State.COMPLETED:
            data["paths"] = self.results.paths(job)
            data["videoDigest"] = job.video_sha
        if job.state == State.FAILED:
            data.update(code=job.code, stage=job.stage)
        return data

    def status(self, job_id):
        job = self.jobs.get(job_id)
        response = self._response(job, "status")
        response["history"] = self.jobs.history(job.id)[: job.version + 1]
        return response

    def _advance(self, job, target, **kwargs):
        return self.jobs.save(job, job.advance(target, **kwargs))

    def _reconcile(self, lease):
        reconciled = []
        for job in self.jobs.pending():
            completed = False
            if job.state == State.VERIFYING:
                try:
                    receipt, sha, _ = self.results.inspect(job)
                    plan = self.results.open_plan(job)
                    obs = receipt["observations"]
                    self.pipeline.check()
                    actual = self.verifier.verify(
                        self.results.results / job.id, plan, obs, lease, contact=False
                    )
                    if actual != receipt["checks"]:
                        raise ValueError("Revalidation disagrees with receipt")
                    with self.media.lock():
                        self.media.confirm(plan.read())
                        self._advance(job, State.COMPLETED, receipt=receipt, receipt_sha=sha)
                        completed = True
                except Problem as exc:
                    if exc.code in (
                        "HOST_UNAVAILABLE",
                        "WORKER_BUSY",
                        "CHECK_UNAVAILABLE",
                        "STAGE_TIMEOUT",
                    ):
                        raise
                except (FileNotFoundError, KeyError, ValueError, TypeError):
                    pass
            if not completed:
                self.results.quarantine(job)
                error = Problem(
                    "JOB_INTERRUPTED",
                    "Предыдущий процесс не завершил выпуск.",
                    stage="recovery",
                    exit_code=4,
                    job=job.id,
                )
                self._advance(job, State.FAILED, error=error)
            self.results.cleanup(job)
            reconciled.append(job.id)
        return reconciled

    def recover(self):
        with self.jobs.exclusive() as lease:
            return self._reconcile(lease)

    def render(self, prepared, key, report, preparation_ms=0):
        validate_key(key)
        plan = prepared.plan
        existing = self.jobs.by_key(key)
        if existing and existing.match(plan.sha).state in (State.COMPLETED, State.FAILED):
            return self._response(existing, "existing")
        try:
            with self.jobs.exclusive() as lease:
                self._reconcile(lease)
                existing = self.jobs.by_key(key)
                if existing:
                    return self._response(existing.match(plan.sha), "existing")
                self.results.freeze(prepared)
                job = self.jobs.reserve(key, plan.sha)
                return self._execute(job, plan, lease, report, preparation_ms)
        except Problem as exc:
            if exc.code == "WORKER_BUSY" and not exc.job:
                existing = self.jobs.by_key(key)
                if existing:
                    return self._response(existing.match(plan.sha), "existing")
            raise

    def _execute(self, job, plan, lease, report, preparation_ms):
        published = False
        try:
            report(self._response(job, "accepted"))
            start = self.now()
            versions = self.pipeline.check()
            work = self.results.start(job)
            material = plan.read()
            self.media.stage(material, work / "input/assets")
            job = self._advance(job, State.RENDERING)
            report(self._response(job, "progress"))
            execution = self.now()
            stats = self.pipeline.render(plan, work, lease)
            job = self._advance(job, State.VERIFYING)
            report(self._response(job, "progress"))
            verification = self.now()
            checks = self.verifier.verify(work / "bundle", plan, stats, lease)
            timings = {
                "prepare": preparation_ms + round(1000 * (execution - start)),
                "initialize": stats["initializationMs"],
                "capture": stats["captureMs"],
                "encodeDrain": stats["encodeDrainMs"],
                "pipeline": stats["wallMs"],
                "verify": round(1000 * (self.now() - verification)),
            }
            receipt = self.results.receipt(job, work / "bundle", checks, versions, stats, timings)
            with self.media.lock():
                self.media.confirm(material)
                sha = self.results.publish(job, receipt)
                published = True
                job = self._advance(job, State.COMPLETED, receipt=receipt, receipt_sha=sha)
            return self._response(job, "result")
        except (Problem, KeyboardInterrupt, *self.storage_exceptions) as exc:
            if isinstance(exc, Problem):
                error = exc
            elif isinstance(exc, KeyboardInterrupt):
                error = Problem(
                    "JOB_INTERRUPTED", "Выпуск прерван оператором.", stage="render", exit_code=4
                )
            else:
                error = storage_error(job.id)
            error.job = job.id
            if not published and job.state != State.COMPLETED:
                try:
                    if job.state == State.VERIFYING and (self.results.results / job.id).exists():
                        # fsync after rename failed. Reconcile this candidate on the next launch.
                        raise storage_error(job.id)
                    job = self._advance(job, State.FAILED, error=error)
                except self.storage_exceptions as store:
                    raise storage_error(job.id) from store
            raise error from None
        finally:
            if job.state in (State.COMPLETED, State.FAILED):
                self.results.cleanup(job)
