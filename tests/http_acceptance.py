"""Opt-in live Docker tests. Use only a local, dedicated Studio instance."""

from __future__ import annotations

import http.client
import json
import os
import subprocess as sp
import time
import unittest

from PIL import Image, ImageChops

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

    def test_portrait_exports_include_animated_status_and_restore_presence(self):
        self.wait_ready()
        for device, width, height, show, compatible in (
            ("iphone-se-3", 750, 1334, True, False),
            ("social-9-16", 1080, 1920, True, False),
            ("iphone-16", 1179, 2556, False, False),
            ("iphone-16", 1180, 2556, True, True),
            ("iphone-17-pro-max", 1320, 2868, False, False),
        ):
            with self.subTest(device=device, compatible=compatible):
                doc = example()
                doc["output"]["evenWidth"] = compatible
                doc["participants"][1]["status"] = "recently"
                doc["events"] = doc["events"][:1]
                doc["events"][0]["atMs"] = 1100
                doc["output"].update(device=device, fps=60, showLabel=show, typingMs=900, durationMs=1450)
                response = self.render(json.dumps(doc).encode())
                self.assertEqual(response.status, 200)
                mp4 = response.read()
                probe = sp.run(
                    ["ffprobe", "-v", "error", "-show_streams", "-of", "json", "pipe:0"],
                    input=mp4,
                    stdout=sp.PIPE,
                    check=True,
                    timeout=30,
                )
                (stream,) = json.loads(probe.stdout)["streams"]
                self.assertEqual((stream["width"], stream["height"]), (width, height))
                self.assertEqual(stream["avg_frame_rate"], "60/1")
                self.assertEqual(stream["pix_fmt"], "yuv444p" if width % 2 else "yuv420p")
                data = sp.run(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-i",
                        "pipe:0",
                        "-vf",
                        "scale=720:-2:flags=area,crop=264:150:204:0",
                        "-vsync",
                        "0",
                        "-pix_fmt",
                        "rgb24",
                        "-f",
                        "rawvideo",
                        "pipe:1",
                    ],
                    input=mp4,
                    stdout=sp.PIPE,
                    check=True,
                    timeout=30,
                ).stdout
                stride = 264 * 150 * 3
                self.assertEqual(len(data), stride * 87)
                frames = [
                    Image.frombytes("RGB", (264, 150), data[n : n + stride])
                    for n in range(0, len(data), stride)
                ]

                # The label region and the subtitle are independent. Detect the
                # moving blue dots separately from the status text to their right.
                def blue(frame, x0, x1):
                    box = frame.crop((x0, 110, x1, 142))
                    return sum(b > 135 and b - r > 55 for r, _, b in box.get_flattened_data())

                for n, frame in enumerate(frames):
                    self.assertEqual(
                        frame.crop((62, 8, 250, 40)).convert("L").getextrema()[1] > 100, show, n
                    )
                    self.assertEqual(blue(frame, 55, 190) > 160, 12 <= n < 66, n)
                for i in range(3):
                    x = 16 + 12 * i
                    peak = 12 + 19 + 9 * i
                    self.assertGreater(
                        blue(frames[peak], x - 5, x + 5), blue(frames[12], x - 5, x + 5) + 15
                    )
                resting = (12, 108, 230, 143)
                diff = ImageChops.difference(frames[0].crop(resting), frames[-1].crop(resting))
                self.assertLess(sum(v > 45 for v in diff.convert("L").get_flattened_data()), 40)

    def test_short_display_fits_collectible_above_keyboard(self):
        state = self.wait_ready()
        doc = example("static")
        reply, gift = doc["events"][1:3]
        doc["events"] = [gift, reply]
        gift.update(atMs=100, chatTime="19:00", asset="moon-demo@1")
        reply.update(atMs=1700, chatTime="19:01", text="Спасибо")
        if state.get("liveKeyboard"):
            doc["keyboard"] = {"mode": "live", "replyIds": [reply["id"]]}
        doc["output"].update(device="iphone-se-2", fps=60, showLabel=False, durationMs=2100)
        response = self.render(json.dumps(doc).encode())
        self.assertEqual(response.status, 200)
        # A clipped cell used to interrupt the response before the final
        # validation of gift motion, keyboard placement and 126 decoded frames.
        self.assertIn(b"mdat", response.read())
        self.assertTrue(self.wait_ready()["ready"])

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
        for text in ("да", "OK, ёж!", "50%  @a_1 — 👍🏽", "🇷🇺 👩‍💻 1️⃣", "OK!"):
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

    def test_custom_typing_speed_matches_composer_frames(self):
        state = self.wait_ready()
        if not state.get("liveKeyboard"):
            self.skipTest("FlorisBoard is not installed")
        # Expected frames in the decoded video, including the two send/clear events.
        cases = [
            (24, 1, 12, 2001, 205, [*range(4, 101, 24), 121, *range(158, 181, 2), 181]),
            (30, 2, 10, 0, 195, [*range(18, 90, 15), 90, *range(131, 165, 3), 165]),
            (
                60,
                3,
                11,
                0,
                390,
                [
                    86,
                    106,
                    126,
                    146,
                    166,
                    180,
                    267,
                    272,
                    278,
                    283,
                    289,
                    294,
                    300,
                    305,
                    311,
                    316,
                    322,
                    327,
                    330,
                ],
            ),
        ]
        for fps, slow, fast, delay, count, expected in cases:
            with self.subTest(fps=fps):
                scene = example("typing-speed")
                scene["keyboard"].update(keysPerSecond=fast, replySpeeds={"on-my-way": slow})
                scene["output"]["fps"] = fps
                scene["output"]["durationMs"] += delay
                for event in scene["events"][1:]:
                    event["atMs"] += delay
                response = self.render(json.dumps(scene).encode())
                self.assertEqual(response.status, 200)
                video = response.read()
                self.assertEqual(self.wait_ready(), state)
                # Isolate the composer from the send button and the IME popups.
                frames = self._gray_crop(video, count, 380, 46, 100, 960)
                changes = {
                    i
                    for i in range(1, count)
                    if sum(ImageChops.difference(frames[i - 1], frames[i]).histogram()[46:]) > 250
                }
                # A space only moves the cursor. If it was blinking, the changed area
                # can be identical to one blink. Check the actual spacebar release.
                space = self._gray_crop(video, count, 48, 20, 280, 1470)
                spaces = {expected[i] for i in (3, 9, 11)}
                for i in spaces:
                    down = sum(space[i - 1].get_flattened_data())
                    up = sum(space[i].get_flattened_data())
                    self.assertGreater(down - up, 20 * 48 * 20, f"No spacebar release at {i}")
                self.assertEqual(changes | spaces, set(expected))

    def test_keyboard_timeline_is_visible_only_in_the_scheduled_intervals(self):
        if not self.wait_ready().get("liveKeyboard"):
            self.skipTest("FlorisBoard is not installed")
        doc = example("keyboard-timeline")
        response = self.render(json.dumps(doc).encode())
        self.assertEqual(response.status, 200)
        video = response.read()
        # The lower part of the space bar is a solid, light grey tile. Once the
        # keyboard slides away, this strip belongs to the dark composer.
        crop = self._gray_crop(video, 222, 48, 20, 280, 1470)

        def mean(i):
            return sum(crop[i].get_flattened_data()) / (48 * 20)

        for i in (0, 18, 87, 95, 115, 135, 213, 221):
            self.assertLess(mean(i), 51, i)
        for i in (24, 30, 169, 186):
            self.assertGreater(mean(i), 58, i)
        # Multiple distinct intermediate frames, not an instantaneous cut.
        for start in (18, 81, 135, 198):
            self.assertGreaterEqual(len({round(mean(i)) for i in range(start, start + 7)}), 3)
        doc["keyboard"]["keysPerSecond"] = 7
        rejected = self.render(json.dumps(doc).encode())
        self.assertEqual(rejected.status, 400)
        problem = json.loads(rejected.read())
        self.assertEqual((problem["code"], problem["eventId"]), ("DRAFT_UNDERSAMPLED", "here"))

    def _gray_crop(self, video, count, width, height, x, y):
        pixels = sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-i",
                "pipe:0",
                "-vf",
                f"crop={width}:{height}:{x}:{y}",
                "-pix_fmt",
                "gray",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            input=video,
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout
        stride = width * height
        self.assertEqual(len(pixels), count * stride)
        return [
            Image.frombytes("L", (width, height), pixels[n : n + stride])
            for n in range(0, len(pixels), stride)
        ]

    def test_emoji_is_visible_on_the_first_release_frame(self):
        state = self.wait_ready()
        if not state.get("liveKeyboard"):
            self.skipTest("FlorisBoard is not installed")
        # A cold Telegram glyph lookup must finish before the first release.
        # Reserve two frames per key. The neutral family is absent from Telegram's
        # emoji pack and must stay a single glyph. FlorisBoard's upstream category
        # parser otherwise drops the # keycap as a comment.
        scene = example()
        scene["keyboard"] = {"mode": "live", "replyIds": ["m2"]}
        scene["output"].update(fps=24, durationMs=1500)
        scene["events"][0]["atMs"] = 0
        scene["events"][1].update(text="🥹🧑‍🧑‍🧒‍🧒👍🏽🇷🇺👩‍💻❤️#️⃣👨‍👩‍👧‍👦", atMs=667)
        response = self.render(json.dumps(scene).encode())
        self.assertEqual(response.status, 200)
        # Grab the composer and the first row of the native emoji tab.
        width, height = 720, 346
        data = sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                "pipe:0",
                "-vf",
                f"crop={width}:{height}:0:952",
                "-frames:v",
                "18",
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            input=response.read(),
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout
        stride = width * height * 3
        self.assertEqual(len(data), stride * 18)
        frames = [
            Image.frombytes("RGB", (width, height), data[n : n + stride])
            for n in range(0, len(data), stride)
        ]
        for i in range(8):
            release = 2 * (i + 1)
            down, up = frames[release - 1], frames[release]
            diff = ImageChops.difference(down, up).convert("L")
            # A 42 px emoji advances the cursor. Its interior must appear in
            # that same frame, even when the IME has already selected another key.
            x = 122 + i * 42
            glyph = diff.crop((x, 12, x + 26, 56))
            self.assertGreater(sum(glyph.histogram()[30:]), 175, f"Missing glyph {i} on frame {release}")
            # Native Recent has eight columns. The key must visibly release.
            pressed = diff.crop((90 * i, 210, 90 * (i + 1), 310))
            self.assertGreater(sum(pressed.histogram()[32:]), 900, f"No feedback on key {i}")
        # Eight single-width keys fit on one line. A split family would push
        # the last glyph well beyond the expected end of the draft.
        tail = ImageChops.difference(frames[16], frames[1]).convert("L").crop((480, 12, 550, 56))
        self.assertLess(sum(tail.histogram()[30:]), 60, "An emoji split into multiple glyphs")
        self.assertEqual(self.wait_ready(), state)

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
