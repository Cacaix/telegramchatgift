"""Opt-in Linux acceptance tests. Run with python -m tests.native_acceptance.

Uses a local, private temporary workspace and never makes a live API call.
"""

from __future__ import annotations

import json
import os
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path

from studio.adapters.files import lock_file
from studio.adapters.native import NativeHost, environment
from studio.adapters.verify import OutputVerifier, check_observations
from studio.errors import Problem
from studio.wire import Snapshot, canonical

from .test_staging import EXAMPLES, ROOT, example


class NativeAcceptance(unittest.TestCase):
    @classmethod
    def invoke(cls, *args, expected=0):
        proc = sp.run(
            cls.cmd + list(map(str, args)), capture_output=True, timeout=420, cwd=ROOT, check=False
        )
        if proc.returncode != expected:
            raise RuntimeError(
                f"CLI failure {proc.returncode}, expected {expected}: "
                + proc.stdout.decode("utf-8", "replace")[-512:]
            )
        return [json.loads(row) for row in proc.stdout.splitlines()]

    @classmethod
    def setUpClass(cls):
        cls.host = NativeHost(Path(os.environ["STUDIO_HOST"]) if os.getenv("STUDIO_HOST") else None)
        cls.host.check()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name)
        cls.cmd = [sys.executable, "-B", "-O", "-m", "studio", "--workspace", str(cls.root), "--json"]
        cls.invoke("import", "--source", "demo")
        cls.original = EXAMPLES / "floris.scene.json"
        cls.j24 = cls.root / "floris-24.json"
        scene = example("floris")
        scene["output"]["fps"] = 24
        cls.j24.write_bytes(canonical(scene))
        cls.marker = "STUDIO_TEST_PRIVATE_CANARY_941226"
        cls.env = {**os.environ, "BOT_TOKEN": cls.marker, "TELEGRAM_TOKEN": cls.marker}
        proc = sp.Popen(
            cls.cmd + ["render", str(cls.original), "--key", "primary"],
            stdout=sp.PIPE,
            stderr=sp.PIPE,
            cwd=ROOT,
            env=cls.env,
        )
        try:
            head = json.loads(proc.stdout.readline())
            cls.accepted = head
            cls.retry = cls.invoke("render", cls.original, "--key", "primary")[0]
            cls.busy = cls.invoke("render", cls.original, "--key", "parallel", expected=3)[0]
            cls.conflict = cls.invoke("render", cls.j24, "--key", "primary", expected=3)[0]
            out, err = proc.communicate(timeout=420)
            cls.logs = out + err
            cls.result = json.loads(out)
            if proc.returncode:
                raise RuntimeError(cls.result)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        cls.bundle = Path(cls.result["paths"]["video"]).parent
        cls.receipt = json.loads((cls.bundle / "receipt.json").read_bytes())
        cls.plan = Snapshot((cls.root / "plans" / (cls.result["planDigest"] + ".json")).read_bytes())
        cls.observations = cls.receipt["observations"]

    def test_primary_native_pipeline_and_parallel_commands(self):
        self.assertEqual(self.accepted["type"], "accepted")
        self.assertEqual(self.result["type"], "result")
        self.assertEqual(self.retry["jobId"], self.accepted["jobId"])
        self.assertEqual(self.retry["type"], "existing")
        self.assertEqual(self.busy["code"], "WORKER_BUSY")
        self.assertEqual(self.conflict["code"], "KEY_CONFLICT")
        self.assertNotIn("paths", self.retry)
        self.assertEqual(self.receipt["checks"]["video"]["frames"], 315)
        self.assertEqual(self.receipt["checks"]["labelFrames"], 315)
        self.assertGreaterEqual(self.receipt["checks"]["giftMotion"]["g1"]["aligned"], 5)
        self.assertEqual(self.observations["schema"], "native-observations.v2")
        self.assertEqual(self.observations["screen"], "org.telegram.ui.ChatActivity")
        self.assertEqual(self.observations["adapter"], "org.telegram.ui.ChatActivity$ChatActivityAdapter")
        self.assertEqual(
            self.observations["rootView"], "org.telegram.ui.ChatActivity$ChatActivityFragmentView"
        )
        self.assertEqual(self.observations["chatDate"], "2025-12-25")
        self.assertLessEqual(self.observations["composerBottom"], self.observations["keyboardTop"])
        self.assertEqual(len(self.observations["animationSamples"]), 8)
        self.assertTrue(all(n > 0 for n in self.observations["animationSamples"]))
        self.assertEqual(len(self.observations["drafts"]), 12)
        self.assertEqual(self.observations["events"][6]["firstFrame"], 197)
        self.assertEqual(self.observations["events"][6]["localRowId"], 7)
        status = self.invoke("status", self.result["jobId"])[0]
        self.assertEqual(
            [x["state"] for x in status["history"]], ["Queued", "Rendering", "Verifying", "Completed"]
        )
        self.assertFalse(any((self.root / "work").iterdir()))
        self.assertNotIn(self.marker.encode(), self.logs)
        for file in self.root.rglob("*"):
            if file.is_file():
                self.assertNotIn(self.marker.encode(), file.read_bytes())
        self.assertNotIn("BOT_TOKEN", environment(self.root))

    def test_reject_incomplete_native_evidence(self):
        for key, invalid in [
            ("screen", "android.app.Activity"),
            ("rootView", "android.view.View"),
            ("adapter", "androidx.recyclerview.widget.RecyclerView$Adapter"),
            ("animationSamples", [0] * len(self.observations["events"])),
            ("composerBottom", self.observations["keyboardTop"] + 1),
            ("chatDate", "2024-01-01"),
        ]:
            with self.subTest(key=key), self.assertRaises(Problem):
                check_observations({**self.observations, key: invalid}, self.plan)

    def test_native_variants(self):
        for name, scene, count in [
            ("floris24", self.j24, 252),
            ("static", EXAMPLES / "static.scene.json", 132),
            ("minimal", EXAMPLES / "minimal.scene.json", 90),
        ]:
            with self.subTest(scene=name):
                result = self.invoke("render", scene, "--key", name)[-1]
                receipt = json.loads(Path(result["paths"]["receipt"]).read_bytes())
                checks = receipt["checks"]
                self.assertEqual(checks["video"]["frames"], count)
                self.assertEqual(checks["labelFrames"], count)
                if name == "minimal":
                    self.assertEqual(checks["giftMotion"], "not_applicable")
                elif name == "floris24":
                    self.assertEqual(receipt["observations"]["events"][6]["firstFrame"], 158)

    def test_device_export_and_optional_label_survive_reverification(self):
        result = self.invoke("render", EXAMPLES / "iphone.scene.json", "--key", "iphone")[-1]
        receipt = json.loads(Path(result["paths"]["receipt"]).read_bytes())
        checks = receipt["checks"]
        video = checks["video"]
        self.assertEqual((video["width"], video["height"], video["fps"]), (1320, 2868, 60))
        self.assertEqual(video["frames"], 330)
        self.assertEqual(checks["labelFrames"], 0)
        self.assertEqual([e["firstFrame"] for e in receipt["observations"]["events"]], [0, 162, 267])
        self.assertTrue(all(receipt["observations"]["animationSamples"]))
        plan = Snapshot((self.root / "plans" / (result["planDigest"] + ".json")).read_bytes())
        folder = Path(result["paths"]["video"]).parent
        with lock_file(self.root / "verify-device") as lease:
            repeat = OutputVerifier(self.host).verify(
                folder, plan, receipt["observations"], lease, contact=False
            )
        self.assertEqual(repeat, checks)

    def test_custom_date_and_grouped_messages(self):
        scene = example()
        scene["chatDate"] = "2024-02-29"
        scene["participants"][1]["name"] = "Я"
        for i, row in enumerate(scene["events"]):
            row.update(senderId="mira", atMs=500 * i)
        path = self.root / "grouped.json"
        path.write_bytes(canonical(scene))
        result = self.invoke("render", path, "--key", "grouped")[-1]
        obs = json.loads(Path(result["paths"]["receipt"]).read_bytes())["observations"]
        self.assertEqual(obs["chatDate"], "2024-02-29")
        self.assertEqual([e["firstFrame"] for e in obs["events"]], [0, 15])
        self.assertFalse(any(e["outgoing"] for e in obs["events"]))

    def test_scrolled_gifts_and_recycled_cells(self):
        scene = example()
        scene["output"].update(fps=24, durationMs=6200)
        scene["events"] = []
        for i in range(13):
            row = {
                "id": f"row{i}",
                "senderId": "sasha" if i % 2 or i == 6 else "mira",
                "atMs": i * 400,
                "chatTime": "19:01",
                "kind": "message",
            }
            if i in (0, 6, 12):
                row.update(kind="gift", asset="moon-demo@1" if i == 6 else "star-demo@1")
            else:
                row["text"] = f"Сообщение {i} из длинной переписки. Проверяем прокрутку."
            scene["events"].append(row)
        path = self.root / "scroll.json"
        path.write_bytes(canonical(scene))
        result = self.invoke("render", path, "--key", "scroll")[-1]
        receipt = json.loads(Path(result["paths"]["receipt"]).read_bytes())
        self.assertEqual(len(receipt["observations"]["animationSamples"]), 13)
        motion = receipt["checks"]["giftMotion"]
        self.assertEqual(set(motion), {"row0", "row6", "row12"})
        self.assertTrue(all(gift["aligned"] >= 5 for gift in motion.values()))

    def test_long_text_fails_safely(self):
        scene = example()
        scene["events"][1]["text"] = "Не помещается на экран. " * 100
        path = self.root / "long.json"
        path.write_bytes(canonical(scene))
        error = self.invoke("render", path, "--key", "long", expected=4)[-1]
        self.assertEqual(error["code"], "LAYOUT_OVERFLOW")
        self.assertEqual(error["eventId"], "m2")
        self.assertEqual(self.invoke("status", error["jobId"])[0]["state"], "Failed")
        self.assertFalse((self.root / "results" / error["jobId"]).exists())

    def _invalid(self, args, expected):
        with tempfile.TemporaryDirectory(dir=self.root) as d:
            folder = Path(d)
            video = folder / "video.mp4"
            cmd = [
                self.host.guard,
                self.host.ffmpeg,
                "-v",
                "error",
                "-nostdin",
                "-i",
                self.bundle / "video.mp4",
            ]
            sp.run([*cmd, *args, video], env=environment(folder), check=True, timeout=120)
            with lock_file(folder / "lock") as lease, self.assertRaises(Problem) as e:
                OutputVerifier(self.host).verify(folder, self.plan, self.observations, lease, contact=False)
            self.assertEqual(e.exception.code, expected)

    def test_truncation(self):
        self._invalid(["-t", "5", "-c", "copy"], "VIDEO_INVALID")

    def test_audio(self):
        self._invalid(
            [
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=8000:cl=mono",
                "-t",
                "10.5",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-shortest",
            ],
            "VIDEO_INVALID",
        )

    def test_one_missing_label(self):
        self._invalid(
            [
                "-vf",
                r"drawbox=x=214:y=106:w=192:h=36:color=black:t=fill:enable=eq(n\,67)",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "17",
                "-threads",
                "2",
            ],
            "LABEL_MISSING",
        )

    def test_frozen_model(self):
        # Replace only the stable model area with the first sampled model frame.
        # The rest of the original stream, including the keyboard, remains live.
        s = self.observations["gifts"]["g1"][0]
        x, y, w, h, n = (s[k] for k in ("x", "y", "w", "h", "frame"))
        last = self.observations["gifts"]["g1"][-1]["frame"]
        chain = (
            f"[0:v]split=2[base][art];[art]trim=start_frame={n}:end_frame={n + 1},"
            f"crop={w}:{h}:{x}:{y}:exact=1,setpts=PTS-STARTPTS[still];"
            f"[base][still]overlay={x}:{y}:repeatlast=1:enable='between(n,{n},{last})'[frozen]"
        )
        self._invalid(
            [
                "-filter_complex",
                chain,
                "-map",
                "[frozen]",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "17",
                "-threads",
                "2",
            ],
            "MOTION_MISSING",
        )

    def test_guard_blocks_ip_sockets(self):
        script = (
            "import socket,errno\n"
            "for family in (socket.AF_INET,socket.AF_INET6):\n"
            " try: socket.socket(family)\n"
            " except OSError as e:\n"
            "  if e.errno != errno.ENETUNREACH: raise\n"
            " else: raise RuntimeError('IP socket allowed')\n"
        )
        sp.run(
            [self.host.guard, sys.executable, "-c", script],
            env=environment(self.root),
            check=True,
            timeout=10,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
