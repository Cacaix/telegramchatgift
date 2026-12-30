"""Exercise background exports without contacting Telegram or starting the Android runtime."""

import http.client
import io
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from miniapp.exports import ExportError, copy_video
from miniapp.server import Gateway
from studio.errors import Problem
from studio.gift_transport import INTERNAL_PATH, SIGNATURE
from studio.render_stream import (
    ERROR_HEADER,
    ERROR_TYPE,
    EXPORT_TYPE,
    MAX_ERROR,
    error_frame,
    progress_frame,
)
from tests.test_miniapp import SITE, TOKEN, serve, signed


def box(name, data=b""):
    return (len(data) + 8).to_bytes(4, "big") + name + data


INIT = box(b"ftyp", b"isom0000") + box(b"moov", b"sample-table")
MEDIA = box(b"mdat", b"video-trun-frames")
VIDEO = INIT + box(b"free") + MEDIA


def transfer(video=VIDEO):
    return progress_frame(3, 0) + progress_frame(6, len(video)) + video


SCENE = b'{"output":{"durationMs":250,"fps":24}}'
ROUTE = "/app/exports"


class DownloadTests(unittest.TestCase):
    def test_only_faststart_bytes_are_published_with_or_without_padding(self):
        for data in (VIDEO, INIT + MEDIA):
            out = io.BytesIO()
            counts = []
            size = copy_video(
                io.BytesIO(transfer(data)), out, 2048, 6, lambda n, _, seen=counts: seen.append(n)
            )
            self.assertEqual(size, len(data))
            self.assertEqual(counts, [3, 6])
            self.assertEqual(out.getvalue(), data)

    def test_failure_records_are_bounded_and_only_valid_between_boxes(self):
        failure = error_frame(Problem("MOTION_MISSING", "private text", event="card-2"))
        self.assertNotIn(b"private", failure)
        self.assertNotIn(b"private", error_frame(Problem("NOT_VALID!", "secret", event="private text")))
        for record, code, event in (
            (failure, "MOTION_MISSING", "card-2"),
            (box(ERROR_TYPE, b"MOTION_MISSING not an id"), "MOTION_MISSING", None),
            (box(ERROR_TYPE, b"private text"), "VIDEO_INTERRUPTED", None),
            (box(ERROR_TYPE, b"X" * (MAX_ERROR + 1)), "VIDEO_INTERRUPTED", None),
            (box(ERROR_TYPE, b"\xff"), "VIDEO_INTERRUPTED", None),
            (failure[:-1], "VIDEO_INTERRUPTED", None),
        ):
            out = io.BytesIO()
            with self.assertRaises(ExportError) as error:
                copy_video(io.BytesIO(transfer() + record), out, 2048, 6, Mock(), diagnostics=True)
            self.assertEqual((error.exception.code, error.exception.event), (code, event))
            self.assertEqual(out.getvalue(), VIDEO)
        with self.assertRaises(ExportError) as error:
            copy_video(io.BytesIO(transfer() + failure), io.BytesIO(), 2048, 6, Mock())
        self.assertEqual(error.exception.code, "VIDEO_INVALID")
        # A compressed video payload can contain any bytes, including an error record.
        stream = VIDEO.replace(b"video-trun-frames", failure[:17])
        out = io.BytesIO()
        copy_video(io.BytesIO(transfer(stream)), out, 2048, 6, Mock(), diagnostics=True)
        self.assertEqual(out.getvalue(), stream)

    def test_rejects_missing_invalid_and_excess_samples_before_publish(self):
        for data in (
            b"",
            VIDEO,
            transfer()[:4],
            transfer()[:19],
            transfer()[:-1],
            transfer() + b"bad",
            progress_frame(0, 0) + transfer(),
            progress_frame(3, 0) + transfer(),
            progress_frame(7, len(VIDEO)) + VIDEO,
            progress_frame(6, len(VIDEO) + 1) + VIDEO,
            progress_frame(6, len(VIDEO) - 1) + VIDEO,
            progress_frame(6, len(VIDEO)) + progress_frame(6, len(VIDEO)) + VIDEO,
            transfer(INIT + box(b"moof", b"fragment") + MEDIA),
            transfer(INIT + box(b"mdat")),
            transfer(INIT + MEDIA + MEDIA),
            transfer(INIT + box(b"free") * 2 + MEDIA),
            transfer(MEDIA + INIT),
            transfer(INIT + progress_frame(3, 0) + MEDIA),
        ):
            with self.subTest(length=len(data)), self.assertRaises(ExportError):
                copy_video(io.BytesIO(data), io.BytesIO(), 100000, 6, Mock())
        with self.assertRaises(ExportError) as error:
            copy_video(io.BytesIO(transfer()), io.BytesIO(), len(VIDEO) - 1, 6, Mock())
        self.assertEqual(error.exception.code, "VIDEO_LIMIT")


class VideoRenderer(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.server.data = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.route = self.path
        self.server.signature = self.headers.get(SIGNATURE)
        self.server.authorization = self.headers.get("Authorization")
        mode = self.server.mode
        if mode == "preparing":
            self.server.waiting.set()
            self.server.proceed.wait(4)
            return
        if mode == "reject":
            self.send_response(422)
            self.end_headers()
            self.wfile.write(b'{"code":"LAYOUT_OVERFLOW","eventId":"long","message":"private text"}')
            return
        self.send_response(200)
        self.server.accept = self.headers.get("Accept")
        self.send_header("Content-Type", EXPORT_TYPE if mode != "legacy" else "video/mp4")
        self.send_header("Transfer-Encoding", "chunked")
        if mode == "motion" and self.headers.get(ERROR_HEADER) == "1":
            self.send_header(ERROR_HEADER, "1")
        self.end_headers()
        try:
            if mode == "early_disconnect":
                self.wfile.write(b"8\r\n" + VIDEO[:4])
                return
            # HTTP chunk boundaries deliberately straddle the MP4 headers.
            response = transfer()
            for block in (response[:3], response[3:17], response[17:45], response[45:]):
                self.wfile.write(f"{len(block):x}\r\n".encode() + block + b"\r\n")
            if mode == "motion":
                record = error_frame(Problem("MOTION_MISSING", "private text", event="gift-2"))
                self.wfile.write(f"{len(record):x}\r\n".encode() + record + b"\r\n")
                return
            if mode == "hold":
                self.server.proceed.wait(4)
            if mode != "truncate":
                self.wfile.write(b"0\r\n\r\n")
        except ConnectionError:
            pass


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.api = self.enterContext(serve(ThreadingHTTPServer(("127.0.0.1", 0), VideoRenderer)))
        self.api.mode = "normal"
        self.api.proceed = threading.Event()
        self.api.waiting = threading.Event()
        self.gateway = self.enterContext(
            serve(
                Gateway(
                    ("127.0.0.1", 0),
                    f"http://127.0.0.1:{self.api.server_port}",
                    self.root,
                    TOKEN,
                    SITE,
                    [25, 26],
                    prefix="/telegramchat",
                )
            )
        )
        self.addCleanup(self.cleanup_files)

    def cleanup_files(self):
        self.api.proceed.set()
        with self.gateway.slot:
            for item in self.gateway.downloads.items.values():
                item.path.unlink(missing_ok=True)

    def request(self, path=ROUTE, body=None, uid=25, expected=200, **extra):
        link = http.client.HTTPConnection(*self.gateway.server_address, timeout=4)
        headers = {"Host": "studio.example.org", "Content-Type": "application/json", **extra}
        if uid:
            headers["Authorization"] = "tma " + signed(uid)
        try:
            link.request("GET" if body is None else "POST", path, body, headers)
            response = link.getresponse()
            data = response.read()
            self.assertEqual(response.status, expected, data)
            return json.loads(data) if "json" in response.getheader("Content-Type") else data
        finally:
            link.close()

    def wait_for(self, state):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            job = self.request()["exports"][0]
            if job["status"] == state:
                return job
            time.sleep(0.01)
        self.fail(f"Expected {state}, got {job}")

    def test_disconnect_resume_verified_download_and_expiration(self):
        self.api.mode = "hold"
        pending = self.request(body=SCENE, expected=202)
        self.assertEqual(pending["status"], "preparing")
        self.assertNotIn("downloadUrl", pending)
        verifying = self.wait_for("verifying")
        self.assertEqual(verifying["frames"], 6)
        self.assertNotIn("downloadUrl", verifying)
        self.assertFalse(self.gateway.downloads.items)
        self.assertEqual(self.request(uid=26), {"exports": []})
        self.request(body=SCENE, expected=429)
        self.request("/app/render", SCENE, expected=429)
        self.api.proceed.set()
        job = self.wait_for("ready")
        self.assertEqual(job["id"], pending["id"])
        self.assertEqual(job["bytes"], len(VIDEO))
        self.assertEqual(self.api.accept, EXPORT_TYPE)
        self.assertIsNone(self.api.authorization)
        self.assertTrue(job["downloadUrl"].startswith(SITE + "/telegramchat/downloads/"))
        path = urlsplit(job["downloadUrl"]).path.removeprefix("/telegramchat")
        self.assertEqual(self.request(path, uid=None), VIDEO)
        self.assertEqual(self.request(path, uid=None, Range="bytes=0-7", expected=206), VIDEO[:8])
        self.assertEqual(self.request(uid=26), {"exports": []})
        with patch("time.monotonic", return_value=time.monotonic() + 601):
            self.assertEqual(self.request(), {"exports": []})
            self.request(path, uid=None, expected=404)

    def test_cancel_only_by_owner_and_no_leaked_slot_or_file(self):
        self.api.mode = "hold"
        job = self.request(body=SCENE, expected=202)
        path = f"{ROUTE}/{job['id']}/cancel"
        self.wait_for("verifying")
        self.request(path, b"{}", uid=None, expected=401)
        self.request(path, b"{}", uid=26, expected=404)
        self.request(path, b'{"uid":"25"}', expected=400)
        self.assertEqual(self.request(path, b"{}")["status"], "cancelling")
        self.wait_for("cancelled")
        self.assertFalse(self.gateway.downloads.items)
        self.assertEqual(self.request(path, b"{}")["status"], "cancelled")
        self.api.proceed.set()
        self.request(body=SCENE, expected=202)
        self.wait_for("ready")

    def test_cancel_before_renderer_sends_headers_frees_the_slot(self):
        self.api.mode = "preparing"
        job = self.request(body=SCENE, expected=202)
        self.assertTrue(self.api.waiting.wait(2))
        self.assertEqual(self.request()["exports"][0]["status"], "preparing")
        self.request(f"{ROUTE}/{job['id']}/cancel", b"{}")
        self.wait_for("cancelled")
        self.assertFalse(self.gateway.slot.locked())
        self.assertFalse(self.gateway.downloads.items)
        self.api.mode = "normal"
        self.request(body=SCENE, expected=202)
        self.wait_for("ready")

    def test_connection_setup_failure_does_not_block_the_next_job(self):
        with patch.object(self.gateway, "upstream", side_effect=OSError("unavailable")):
            self.request(body=SCENE, expected=202)
            job = self.wait_for("failed")
            self.assertEqual(job["code"], "NOT_READY")
            self.assertFalse(self.gateway.slot.locked())
        self.request(body=SCENE, expected=202)
        self.wait_for("ready")

    def test_no_partial_results_or_private_details_in_history(self):
        for mode, code in (
            ("early_disconnect", "VIDEO_INTERRUPTED"),
            ("legacy", "VIDEO_INVALID"),
            ("truncate", "VIDEO_INTERRUPTED"),
            ("reject", "LAYOUT_OVERFLOW"),
        ):
            self.api.mode = mode
            self.request(body=SCENE, expected=202)
            job = self.wait_for("failed")
            self.assertEqual(job["code"], code)
            self.assertNotIn("downloadUrl", job)
            self.assertNotIn("private text", str(job))
            self.assertFalse(self.gateway.downloads.items)
        self.assertEqual(job["eventId"], "long")

    def test_late_gift_failure_identifies_the_row_and_never_publishes_the_file(self):
        self.api.mode = "motion"
        self.request(body=SCENE, expected=202)
        job = self.wait_for("failed")
        self.assertEqual((job["code"], job["eventId"]), ("MOTION_MISSING", "gift-2"))
        self.assertEqual(job["frames"], job["totalFrames"])
        self.assertNotIn("downloadUrl", job)
        self.assertNotIn("private text", str(job))
        self.assertFalse(self.gateway.downloads.items)
        self.assertFalse(self.gateway.slot.locked())
        self.assertEqual(self.request(uid=26), {"exports": []})

    def test_video_metadata_is_frozen_for_each_job(self):
        for device, width, height in [
            ("iphone-16", 1179, 2556),
            ("iphone-16", 1180, 2556),
            ("iphone-16e", 1170, 2532),
        ]:
            output = {
                "device": device,
                "durationMs": 100,
                "fps": 60,
                "showLabel": False,
                "evenWidth": width == 1180,
            }
            pending = self.request(body=json.dumps({"output": output}).encode(), expected=202)
            job = self.wait_for("ready")
            for item in (pending, job):
                self.assertEqual(item["device"], device)
                self.assertEqual((item["width"], item["height"]), (width, height))
                self.assertEqual((item["fps"], item["totalFrames"]), (60, 6))
        self.assertEqual([j["width"] for j in self.request()["exports"]], [1170, 1180, 1179])

    def test_request_validation_and_auth(self):
        self.request(uid=None, expected=401)
        self.request(body=SCENE, uid=None, expected=401)
        self.request(body=SCENE, uid=98, expected=403)
        self.request(body=SCENE, Origin="https://elsewhere.example", expected=403)
        for data in (
            b"[]",
            b"{}",
            b"bad",
            SCENE.replace(b"250", b"true"),
            SCENE.replace(b"24", b"120"),
            b'{"output":{"durationMs":100,"fps":60,"device":"unknown"}}',
        ):
            self.request(body=data, expected=400)
            self.assertFalse(self.gateway.slot.locked())
        self.assertEqual(self.request(), {"exports": []})

    def test_import_uses_same_signed_render_channel_and_eviction(self):
        self.gateway.imports = Mock()
        self.gateway.imports.packet.return_value = (b"signed-packet", "signature")
        with patch("miniapp.server.MAX_SAVED", len(VIDEO)):
            for _ in range(2):
                self.request(body=SCENE, expected=202)
                self.wait_for("ready")
            self.assertEqual(len(self.request()["exports"]), 1)
        self.gateway.imports.packet.assert_called_with("25", SCENE)
        self.assertEqual(self.api.route, INTERNAL_PATH)
        self.assertEqual(self.api.signature, "signature")
        self.assertEqual(self.api.data, b"signed-packet")
        self.assertIsNone(self.api.authorization)
