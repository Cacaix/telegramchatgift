"""Durable input snapshots and publication of a verified, complete directory."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from studio.errors import Problem
from studio.wire import Snapshot, canonical, digest, parse

from .files import atomic_write, sha_file, sync_dir


class Results:
    def __init__(self, base):
        self.root = Path(base).resolve()
        self.work = self.root / "work"
        self.results = self.root / "results"

    def freeze(self, prepared):
        for kind, snap in (("scenes", prepared.scene), ("plans", prepared.plan)):
            atomic_write(self.root / kind / (snap.sha + ".json"), snap.data)

    def open_plan(self, job) -> Snapshot:
        path = self.root / "plans" / (job.plan_sha + ".json")
        snap = Snapshot(path.read_bytes())
        if path.is_symlink() or snap.sha != job.plan_sha:
            raise ValueError("Corrupt plan")
        return snap

    def start(self, job):
        folder = self.work / job.id
        folder.mkdir(parents=True, mode=0o700, exist_ok=False)
        return folder

    @staticmethod
    def receipt(job, folder, checks, versions, stats, timings):
        return {
            "schema": "render-receipt.v1",
            "jobId": job.id,
            "planDigest": job.plan_sha,
            "videoDigest": sha_file(folder / "video.mp4"),
            "contactDigest": sha_file(folder / "contact.png"),
            "checks": checks,
            "versions": versions,
            "timingsMs": timings,
            "observations": stats,
            "paths": {"video": "video.mp4", "contact": "contact.png", "receipt": "receipt.json"},
        }

    def publish(self, job, receipt):
        bundle = self.work / job.id / "bundle"
        self.results.mkdir(parents=True, exist_ok=True)
        target = self.results / job.id
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        data = canonical(receipt)
        atomic_write(bundle / "receipt.json", data)
        for file in ("video.mp4", "contact.png"):
            with (bundle / file).open("r+b") as f:
                os.fsync(f.fileno())
        sync_dir(bundle)
        os.rename(bundle, target)
        sync_dir(self.results)
        sync_dir(bundle.parent)
        return digest(data)

    def inspect(self, job):
        folder = self.results / job.id
        paths = {
            name: folder / file
            for name, file in (
                ("video", "video.mp4"),
                ("contact", "contact.png"),
                ("receipt", "receipt.json"),
            )
        }
        if (
            folder.is_symlink()
            or not folder.is_dir()
            or any(not p.is_file() or p.is_symlink() for p in paths.values())
        ):
            raise ValueError("Missing required files")
        raw = paths["receipt"].read_bytes()
        receipt = parse(raw)
        sha = digest(raw)
        if (
            receipt.get("schema") != "render-receipt.v1"
            or receipt.get("jobId") != job.id
            or receipt.get("planDigest") != job.plan_sha
            or receipt["checks"]["automatic"] != "passed"
            or (job.receipt_sha and job.receipt_sha != sha)
            or (job.video_sha and job.video_sha != receipt["videoDigest"])
            or sha_file(paths["video"]) != receipt["videoDigest"]
            or sha_file(paths["contact"]) != receipt["contactDigest"]
        ):
            raise ValueError("Invalid receipt")
        return receipt, sha, {k: str(p) for k, p in paths.items()}

    def paths(self, job):
        try:
            return self.inspect(job)[2]
        except (Problem, OSError, ValueError, TypeError, KeyError) as exc:
            raise Problem(
                "RESULT_UNAVAILABLE",
                "Готовый комплект отсутствует или повреждён.",
                stage="storage",
                exit_code=5,
                job=job.id,
            ) from exc

    def quarantine(self, job):
        target = self.results / job.id
        if target.exists() or target.is_symlink():
            quarantine = self.root / "quarantine"
            quarantine.mkdir(exist_ok=True)
            os.rename(target, quarantine / job.id)
            sync_dir(quarantine)
            sync_dir(self.results)

    def cleanup(self, job):
        # IDs are allocated by Jobs, never by client paths or scenario names.
        import re

        folder = self.work / job.id
        if re.fullmatch("job-[a-f0-9]{32}", job.id) and folder.is_dir() and not folder.is_symlink():
            shutil.rmtree(folder, ignore_errors=True)
