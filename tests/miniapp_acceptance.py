"""Opt-in Telegram-mode gateway test using local fixtures, never the Telegram network."""

import hashlib
import http.client
import json
import os
import subprocess
import time
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from miniapp.server import Gateway

from .test_miniapp import SITE, TOKEN, serve, signed


class MiniAppLive(unittest.TestCase):
    def request(self, path, body=None, authorize=True):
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
        self.assertEqual(response.status, 200)
        return response

    def test_telegram_preview_and_verified_download(self):
        self.gateway = self.enterContext(
            serve(
                Gateway(
                    ("127.0.0.1", 0),
                    "http://127.0.0.1:8080",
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
            raw = Path("docs/examples/gifts.scene.json").read_bytes()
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
            print(f"firstBytesMs={first:.0f} bytes={len(data)} sha256={hashlib.sha256(data).hexdigest()}")
        finally:
            for _, path in self.gateway.downloads.items.values():
                path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
