"""Opt-in Telegram-mode gateway test using local fixtures, never the Telegram network."""

import base64
import hashlib
import http.client
import io
import json
import os
import subprocess
import time
import unittest
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

from miniapp.server import Gateway

from .test_miniapp import SITE, TOKEN, serve, signed


class MiniAppLive(unittest.TestCase):
    def request(self, path, body=None, authorize=True, status=200):
        link = http.client.HTTPConnection("127.0.0.1", self.gateway.server_port, timeout=180)
        self.addCleanup(link.close)
        headers = {"Host": urlsplit(SITE).netloc}
        if authorize:
            headers["Authorization"] = "tma " + signed()
        if body:
            headers.update({"Content-Type": "application/json", "Origin": SITE})
        link.request("POST" if body else "GET", path, body, headers)
        response = link.getresponse()
        self.addCleanup(response.close)
        self.assertEqual(response.status, status)
        return response

    def test_return_to_background_export(self):
        self.gateway = self.enterContext(
            serve(
                Gateway(
                    ("127.0.0.1", 0),
                    os.getenv("STUDIO_TEST_API", "http://127.0.0.1:8080"),
                    os.getenv("STUDIO_GIFT_DIR", ".studio/gifts"),
                    TOKEN,
                    SITE,
                    [25],
                )
            )
        )
        features = json.loads(self.request("/app/features").read())
        name = "live-gift" if features["liveKeyboard"] else "minimal"
        scene = json.loads(Path(f"docs/examples/{name}.scene.json").read_bytes())
        scene["output"]["fps"] = 24
        route = "/app/exports"
        start = self.request(route, json.dumps(scene).encode(), status=202)
        job_id = json.loads(start.read())["id"]
        start.close()
        try:
            deadline = time.monotonic() + 180
            previous = 0
            while time.monotonic() < deadline:
                # Each visit uses a new HTTP connection and a fresh launch signature.
                with self.request(route) as current:
                    job = json.loads(current.read())["exports"][0]
                self.assertEqual(job["id"], job_id)
                self.assertGreaterEqual(job["frames"], previous)
                previous = job["frames"]
                if job["status"] == "ready":
                    break
                self.assertIn(job["status"], ("preparing", "rendering", "verifying"), job.get("code"))
                self.assertNotIn("downloadUrl", job)
                time.sleep(0.35)
            else:
                self.fail("Background export timed out")
            data = self.request(urlsplit(job["downloadUrl"]).path, authorize=False).read()
            self.assertEqual(len(data), job["bytes"])
            names = []
            offset = 0
            while offset < len(data):
                size = int.from_bytes(data[offset : offset + 4], "big")
                self.assertGreaterEqual(size, 8)
                names.append(data[offset + 4 : offset + 8])
                offset += size
            self.assertEqual(offset, len(data))
            self.assertEqual([n for n in names if n != b"free"], [b"ftyp", b"moov", b"mdat"])
            self.assertEqual(job["frames"], job["totalFrames"])
            decoded = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-count_frames",
                    "-select_streams",
                    "v",
                    "-show_entries",
                    "stream=nb_frames,nb_read_frames",
                    "-of",
                    "csv=p=0",
                    "pipe:0",
                ],
                input=data,
                capture_output=True,
                timeout=90,
                check=True,
            )
            self.assertEqual(list(map(int, decoded.stdout.strip().split(b","))), [job["frames"]] * 2)
            self.assertEqual(job["frames"], scene["output"]["durationMs"] * 24 // 1000)
            if name == "live-gift":
                self.check_scrolled_header(data, 24)
        finally:
            for item in self.gateway.downloads.items.values():
                item.path.unlink(missing_ok=True)

    def test_scrolled_header_during_typing_at_30_fps(self):
        # Floats can reappear for a single frame when the IME changes the layout.
        # Test both clocks. At 30 fps this used to happen at frames 101–103, 123–124 and 127.
        url = urlsplit(os.getenv("STUDIO_TEST_API", "http://127.0.0.1:8080"))
        with closing(http.client.HTTPConnection(url.hostname, url.port, timeout=180)) as link:
            link.request("GET", "/readyz")
            if not json.loads(link.getresponse().read()).get("liveKeyboard"):
                self.skipTest("FlorisBoard is not installed")
        with closing(http.client.HTTPConnection(url.hostname, url.port, timeout=180)) as link:
            scene = Path("docs/examples/live-gift.scene.json").read_bytes()
            link.request("POST", "/v1/render", scene, {"Content-Type": "application/json"})
            with link.getresponse() as response:
                self.assertEqual(response.status, 200)
                self.check_scrolled_header(response.read(), 30)

    def check_scrolled_header(self, video, fps):
        # With the IME open, a gift pushes the date past the header while the first
        # text is still visible. The final message then scrolls that first row away.
        width, height = 720, 256
        raw = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                "pipe:0",
                "-vf",
                "crop=720:256:0:0",
                "-vsync",
                "0",
                "-pix_fmt",
                "gray",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            input=video,
            capture_output=True,
            timeout=90,
            check=True,
        ).stdout
        stride = width * height
        self.assertEqual(len(raw), 9 * fps * stride)
        # Count bright lettering between the two native insertion transitions.
        # Allow isolated confetti and codec noise in the otherwise empty strip.
        for n in range((3350 * fps + 999) // 1000, 9 * fps):
            frame = Image.frombytes("L", (width, height), raw[n * stride : (n + 1) * stride])
            if n * 1000 < 6500 * fps:
                text = sum(frame.crop((45, 205, 520, 240)).histogram()[175:])
                floating_date = sum(frame.crop((255, 182, 460, 200)).histogram()[180:])
                self.assertGreater(text, 2000, f"Hidden first message at frame {n}")
                self.assertLess(floating_date, 500, f"Overlapping date at frame {n}")
            if n >= 7 * fps:
                header = sum(frame.crop((265, 45, 455, 56)).histogram()[52:])
                self.assertLess(header, 80, f"Message behind the header at frame {n}")

    def test_telegram_preview_and_verified_download(self):
        self.gateway = self.enterContext(
            serve(
                Gateway(
                    ("127.0.0.1", 0),
                    os.getenv("STUDIO_TEST_API", "http://127.0.0.1:8080"),
                    os.getenv("STUDIO_GIFT_DIR", ".studio/gifts"),
                    TOKEN,
                    SITE,
                    [25],
                )
            )
        )
        try:
            catalog = json.loads(self.request("/app/catalog").read())
            self.assertEqual(catalog["user"], "25")
            gifts = {g["asset"]: g for g in catalog["gifts"]}
            self.assertIn("palette", gifts["diamond-ring-silver@1"])
            for path in ("gifts/love-heart@1", "patterns/diamond-ring-silver@1"):
                self.assertIn("layers", json.loads(self.request("/app/" + path).read()))
            scene = json.loads(Path("docs/examples/gifts.scene.json").read_bytes())
            with io.BytesIO() as image:
                Image.new("RGB", (192, 192), (30, 214, 127)).save(image, format="PNG")
                avatar = "data:image/png;base64," + base64.b64encode(image.getvalue()).decode()
            peer = next(p for p in scene["participants"] if p["id"] != scene["selfId"])
            peer.update(status="very_long_ago", avatar=avatar)
            next(e for e in scene["events"] if e["id"] == "ring")["senderId"] = peer["id"]
            raw = json.dumps(scene).encode()
            start = time.monotonic()
            response = self.request("/app/render", raw)
            self.assertTrue(response.chunked)
            prefix = response.read(8)
            self.assertEqual(prefix[4:], b"ftyp")
            first = (time.monotonic() - start) * 1000
            url = response.getheader("X-Download-URL")
            self.assertTrue(url.startswith(SITE + "/downloads/"))
            data = prefix + response.read()
            video = self.request(urlsplit(url).path, authorize=False)
            self.assertEqual(video.getheader("Access-Control-Allow-Origin"), "https://web.telegram.org")
            self.assertEqual(video.getheader("Content-Type"), "video/mp4")
            self.assertEqual(video.read(), data)
            proof = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-count_frames",
                    "-select_streams",
                    "v",
                    "-show_entries",
                    "stream=nb_read_frames,width,height,codec_name",
                    "-of",
                    "json",
                    "pipe:0",
                ],
                input=data,
                capture_output=True,
                timeout=90,
                check=True,
            )
            self.assertEqual(
                json.loads(proof.stdout)["streams"],
                [{"width": 720, "height": 1600, "codec_name": "h264", "nb_read_frames": "270"}],
            )
            # A collectible rebinds the peer in ChatActivity. Check the center of the avatar
            # in every decoded frame, including the first frame after each gift appears.
            samples = subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    "pipe:0",
                    "-vf",
                    "crop=16:16:154:96,scale=1:1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ],
                input=data,
                capture_output=True,
                timeout=90,
                check=True,
            ).stdout
            self.assertEqual(len(samples), 3 * 270)
            for i in range(270):
                rgb = tuple(samples[3 * i : 3 * i + 3])
                self.assertTrue(
                    all(abs(a - b) < 18 for a, b in zip(rgb, (30, 214, 127), strict=True)),
                    f"Profile photo changed at frame {i}: {rgb}",
                )
            # Sample the wallpaper beside the cards, away from the avatar and the gifts
            # themselves. Native confetti uses random positions, so compare colour counts.
            margin = subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    "pipe:0",
                    "-vf",
                    "select='eq(n,15)+eq(n,32)+eq(n,153)',crop=112:880:0:180",
                    "-vsync",
                    "0",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ],
                input=data,
                capture_output=True,
                timeout=90,
                check=True,
            ).stdout
            size = 112 * 880 * 3
            self.assertEqual(len(margin), 3 * size)
            counts = []
            for start in range(0, len(margin), size):
                frame = margin[start : start + size]
                colors = zip(frame[::3], frame[1::3], frame[2::3], strict=True)
                counts.append(sum(max(rgb) > 160 and max(rgb) - min(rgb) > 100 for rgb in colors))
            before, regular, collectible = counts
            self.assertLess(before, 30)
            self.assertGreater(regular, 80)
            self.assertGreater(collectible, 80)
            print(f"firstBytesMs={first:.0f} bytes={len(data)} sha256={hashlib.sha256(data).hexdigest()}")
        finally:
            for item in self.gateway.downloads.items.values():
                item.path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
