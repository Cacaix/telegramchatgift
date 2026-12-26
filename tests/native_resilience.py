"""Opt-in real process/pipe and recovery tests on the prepared Linux host."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess as sp
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from studio.adapters.catalog import LocalMedia
from studio.adapters.jobs import Jobs
from studio.adapters.native import NativeHost
from studio.adapters.results import Results
from studio.adapters.verify import OutputVerifier
from studio.errors import Problem
from studio.media.application import Catalog
from studio.production.application import Production
from studio.staging.application import prepare

from .test_staging import EXAMPLES, ROOT, example


def _running(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().split(") ")[1][0] not in "ZX"
    except FileNotFoundError:
        return False


class ProcessChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.host = NativeHost(Path(os.environ["STUDIO_HOST"]) if os.getenv("STUDIO_HOST") else None)
        self.host.check()
        self.media = LocalMedia(self.root)
        self.jobs = Jobs(self.root)
        self.service = Production(
            self.jobs,
            Results(self.root),
            self.media,
            self.host,
            OutputVerifier(self.host),
            clock=time.monotonic,
            storage_exceptions=(OSError, sqlite3.Error),
        )

    def render(self, key, duration=3000):
        scene = example()
        scene["output"]["durationMs"] = duration
        return self.service.render(prepare(scene, Catalog(self.media)), key, lambda event: None)

    def test_deadline_and_process_errors(self):
        def partial(job, sha, fd):
            return [
                self.host.guard,
                Path(sys.executable).absolute(),
                "-c",
                f"import os; os.write({fd}, b'x'*173)",
            ]

        for key, name, replacement, expected in [
            ("deadline", "timeout", 0, "STAGE_TIMEOUT"),
            ("encoder", "_encoder_args", lambda *_: [self.host.guard, "/bin/false"], "ENCODE_FAILED"),
            ("jvm", "_java_args", lambda *_: [self.host.guard, "/bin/false"], "RENDER_FAILED"),
            ("partial", "_java_args", partial, "ENCODE_FAILED"),
        ]:
            with self.subTest(key=key), patch.object(self.host, name, replacement):
                with self.assertRaises(Problem) as e:
                    self.render(key)
                self.assertEqual(e.exception.code, expected)
                job = self.jobs.by_key(key)
                self.assertEqual(job.state, "Failed")
                self.assertEqual(job.code, expected)
                self.assertNotIn("paths", self.service.status(job.id))
                self.assertFalse((self.root / "results" / job.id).exists())
                self.assertFalse((self.root / "work" / job.id).exists())

    def test_coordinator_killed_during_capture(self):
        marker = b"STUDIO_PRIVATE_TEST_FAILURE_164130"
        cmd = [
            sys.executable,
            "-B",
            "-O",
            "-m",
            "studio",
            "--json",
            "--workspace",
            str(self.root),
            "render",
            str(EXAMPLES / "minimal.scene.json"),
            "--key",
            "crash",
        ]
        with sp.Popen(
            cmd, stdout=sp.PIPE, stderr=sp.PIPE, cwd=ROOT, env={**os.environ, "BOT_TOKEN": marker.decode()}
        ) as proc:
            try:
                accepted = json.loads(proc.stdout.readline())
                job_id = accepted["jobId"]
                # Wait until both children have exec'd and the encoder receives real frames.
                video = self.root / "work" / job_id / "bundle/video.mp4"
                deadline = time.monotonic() + 80
                while not video.exists() and time.monotonic() < deadline and proc.poll() is None:
                    time.sleep(0.01)
                self.assertTrue(video.is_file())
                children = Path(f"/proc/{proc.pid}/task/{proc.pid}/children").read_text().split()
                self.assertEqual(len(children), 2)
                for pid in children:
                    for part in ("cmdline", "environ"):
                        self.assertNotIn(marker, Path(f"/proc/{pid}/{part}").read_bytes())
            finally:
                if proc.poll() is None:
                    proc.kill()
                output, err = proc.communicate(timeout=10)
        self.assertNotIn(marker, output + err)
        deadline = time.monotonic() + 5
        while any(_running(pid) for pid in children) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(any(_running(pid) for pid in children))
        self.assertEqual(self.service.recover(), [job_id])
        self.assertEqual(self.service.recover(), [])
        status = self.service.status(job_id)
        self.assertEqual((status["state"], status["code"]), ("Failed", "JOB_INTERRUPTED"))
        self.assertNotIn("paths", status)
        self.assertFalse(video.exists())
        for file in self.root.rglob("*"):
            if file.is_file():
                self.assertNotIn(marker, file.read_bytes())

    def test_backpressure_and_duration(self):
        # FFmpeg -re paces input to the media clock even on a faster renderer.
        original = self.host._encoder_args

        def paced(*args):
            command = original(*args)
            command.insert(command.index("-i"), "-re")
            return command

        capacities = []
        with patch.object(self.host, "_encoder_args", paced):
            for duration in (3000, 30000):
                data = self.render(f"paced-{duration}", duration)
                receipt = json.loads(Path(data["paths"]["receipt"]).read_bytes())
                stats = receipt["observations"]
                capacities.append(stats["pipeCapacityBytes"])
                self.assertGreater(capacities[-1], 0)
                self.assertLess(capacities[-1], 720 * 1600 * 4)
                self.assertGreater(stats["rendererPeakRssKiB"], 0)
                self.assertGreater(stats["encoderPeakRssKiB"], 0)
                self.assertEqual(stats["missed"], 0)
                self.assertEqual(stats["frames"], duration * 30 // 1000)
                self.assertEqual(stats["frames"], receipt["checks"]["video"]["frames"])
                self.assertEqual(receipt["checks"]["video"]["durationMs"], duration)
                self.assertEqual(len(list(self.root.rglob("*.png"))), len(capacities))
                print(
                    json.dumps(
                        {
                            k: stats[k]
                            for k in (
                                "frames",
                                "pipeCapacityBytes",
                                "rendererPeakRssKiB",
                                "encoderPeakRssKiB",
                                "wallMs",
                                "missed",
                            )
                        }
                        | {"timingsMs": receipt["timingsMs"]}
                    ),
                    flush=True,
                )
        self.assertEqual(capacities[0], capacities[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
