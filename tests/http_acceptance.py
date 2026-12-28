"""Opt-in live Docker tests. Use only a local, dedicated Studio instance."""

from __future__ import annotations

import http.client
import json
import os
import subprocess as sp
import time
import unittest

from .test_staging import EXAMPLES, example


class LiveHTTP(unittest.TestCase):
    def request(self, method="GET", path="/readyz", data=None):
        link = http.client.HTTPConnection(
            "127.0.0.1", int(os.getenv("STUDIO_TEST_PORT", "8080")), timeout=90
        )
        self.addCleanup(link.close)
        link.request(method, path, body=data, headers={"Content-Type": "application/json"})
        response = link.getresponse()
        self.addCleanup(response.close)
        return response

    def render(self, data):
        return self.request("POST", "/v1/render", data)

    def wait_ready(self):
        deadline = time.monotonic() + 85
        while time.monotonic() < deadline:
            response = self.request()
            state = json.loads(response.read())
            if state["ready"] and not state["busy"]:
                return state
            time.sleep(0.25)
        self.fail("Worker did not become ready")

    def test_disconnect_busy_and_recovery(self):
        self.wait_ready()
        response = self.render((EXAMPLES / "floris.scene.json").read_bytes())
        self.assertEqual(response.status, 200)
        self.assertTrue(response.chunked)
        self.assertEqual(response.read(8)[4:], b"ftyp")
        second = self.render((EXAMPLES / "minimal.scene.json").read_bytes())
        self.assertEqual(second.status, 429)
        self.assertEqual(json.loads(second.read())["code"], "WORKER_BUSY")
        response.close()
        self.wait_ready()
        check = self.render((EXAMPLES / "minimal.scene.json").read_bytes())
        self.assertEqual(check.status, 200)
        self.assertIn(b"mdat", check.read())

    def test_bad_request_does_not_consume_slot(self):
        initial = self.wait_ready()
        invalid = self.render(b'{"id":"a","id":"b"}')
        self.assertEqual(invalid.status, 400)
        self.assertEqual(json.loads(invalid.read())["code"], "BAD_INPUT")
        self.assertEqual(json.loads(self.request().read()), initial)

    def test_optional_live_keyboard(self):
        initial = self.wait_ready()
        scene = example()
        scene["keyboard"] = {"mode": "live", "replyIds": ["m2"]}
        scene["output"].update(fps=24, durationMs=1900)
        scene["events"][1]["text"] = "да"
        if not initial.get("liveKeyboard"):
            response = self.render(json.dumps(scene).encode())
            self.assertEqual(response.status, 400)
            self.assertEqual(json.loads(response.read())["code"], "IME_UNAVAILABLE")
            self.assertEqual(json.loads(self.request().read()), initial)
            return
        for text in ("да", "OK, ёж!"):
            scene["events"][1]["text"] = text
            response = self.render(json.dumps(scene).encode())
            self.assertEqual(response.status, 200)
            pixels = sp.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    "pipe:0",
                    "-vf",
                    "crop=720:500:0:1048,scale=180:125",
                    "-pix_fmt",
                    "gray",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ],
                input=response.read(),
                stdout=sp.PIPE,
                check=True,
                timeout=15,
            ).stdout
            size = 180 * 125
            frames = [pixels[i : i + size] for i in range(0, len(pixels), size)]
            self.assertEqual(len(frames), 46)
            # A static keyboard would stay unchanged through the typing interval.
            self.assertGreater(
                max(
                    sum(abs(a - b) > 40 for a, b in zip(frames[0], frame, strict=True))
                    for frame in frames[1:36]
                ),
                50,
            )
            self.assertEqual(self.wait_ready(), initial)

    def test_disconnect_during_live_typing_releases_both_workers(self):
        state = self.wait_ready()
        if not state.get("liveKeyboard"):
            self.skipTest("FlorisBoard is not installed")
        scene = example("live")
        scene["events"][1]["atMs"] = 2200
        response = self.render(json.dumps(scene).encode())
        self.assertEqual(response.status, 200)
        # Consume the first few frames while the IME is still producing the reply.
        fragments = 0
        while fragments < 6:
            header = response.read(8)
            self.assertEqual(len(header), 8)
            size = int.from_bytes(header[:4], "big")
            self.assertTrue(8 <= size <= 16 * 1024 * 1024)
            self.assertEqual(len(response.read(size - 8)), size - 8)
            fragments += header[4:] == b"mdat"
        response.close()
        self.assertEqual(self.wait_ready(), state)
        scene = example()
        scene["events"][1]["text"] = "Новый чат"
        scene["keyboard"] = {"mode": "live", "replyIds": ["m2"]}
        check = self.render(json.dumps(scene).encode())
        self.assertEqual(check.status, 200)
        self.assertIn(b"mdat", check.read())

    def test_new_dialog_changes_title_and_starts_empty(self):
        self.wait_ready()
        titles = []
        for name in ("Мира", "Лиза", "Мира"):
            doc = example()
            doc["participants"][1]["name"] = name
            doc["events"] = doc["events"][:1]
            doc["output"]["durationMs"] = 700
            response = self.render(json.dumps(doc).encode())
            self.assertEqual(response.status, 200)
            result = sp.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    "pipe:0",
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "gray",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ],
                input=response.read(),
                stdout=sp.PIPE,
                check=True,
                timeout=15,
            )
            pixels = result.stdout
            self.assertEqual(len(pixels), 720 * 1600)
            titles.append(bytes(pixels[y * 720 + x] for y in range(65, 103) for x in range(214, 416)))
            # The prior message would leave light text in the last visible row.
            self.assertLess(max(pixels[1340 * 720 : 1430 * 720]), 150)

        def changed(before, after):
            return sum(abs(a - b) > 80 for a, b in zip(before, after, strict=True))

        self.assertGreater(changed(titles[0], titles[1]), 200)
        self.assertLess(changed(titles[0], titles[2]), 15)

    def test_first_row_overflow_returns_json(self):
        self.wait_ready()
        doc = example()
        doc["events"][0].update(atMs=0, text="Не помещается на экран. " * 100)
        response = self.render(json.dumps(doc).encode())
        self.assertEqual(response.status, 422)
        self.assertEqual(json.loads(response.read())["code"], "LAYOUT_OVERFLOW")
        self.wait_ready()

    def test_late_layout_failure_never_finishes_http_body(self):
        self.wait_ready()
        scene = example()
        scene["events"][1]["text"] = "Не помещается на экран. " * 100
        response = self.render(json.dumps(scene).encode())
        self.assertEqual(response.status, 200)
        with self.assertRaises(http.client.IncompleteRead):
            response.read()
        self.wait_ready()


if __name__ == "__main__":
    unittest.main(verbosity=2)
