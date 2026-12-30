from __future__ import annotations

import base64
import http.client
import io
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

from studio.adapters.live import Capture, export_progress, fragments
from studio.errors import Problem
from studio.gift_transport import INTERNAL_PATH, SIGNATURE, signature
from studio.http import MAX_BODY, Handler, Service, scene, warmup
from studio.render_stream import ERROR_HEADER, EXPORT_TYPE, error_frame, progress_frame
from studio.wire import Snapshot, canonical

from .test_staging import example


def box(kind, payload=b""):
    return (len(payload) + 8).to_bytes(4, "big") + kind + payload


INIT = box(b"ftyp") + box(b"moov")
CHUNK = box(b"moof") + box(b"mdat", b"video")
INDEX = box(b"mfra")


class FragmentTest(unittest.TestCase):
    def test_export_progress_survives_split_lines_and_excludes_the_final_size(self):
        data = (
            b"frame=1\ntotal_size=48\nprogress=continue\n"
            b"frame=1\ntotal_size=48\nprogress=continue\n"
            b"frame= 3\nfps=25.3\ntotal_size=1024\nprogress=continue\n"
            b"frame=6\ntotal_size=2048\nprogress=end\n"
        )
        for step in (1, 7, len(data)):
            blocks = (data[i : i + step] for i in range(0, len(data), step))
            self.assertEqual(
                list(export_progress(blocks, 6)), [progress_frame(1, 48), progress_frame(3, 1024)]
            )
        with self.assertRaises(Problem):
            list(export_progress([data], 7))
        with self.assertRaises(Problem):
            list(export_progress([b"x" * 4097], 1))

    def test_fragment_boundaries_are_independent_of_pipe_reads(self):
        movie = INIT + CHUNK * 2 + INDEX
        for width in range(1, len(movie) + 1):
            blocks = (movie[i : i + width] for i in range(0, len(movie), width))
            self.assertEqual(list(fragments(blocks)), [INIT + CHUNK, CHUNK, INDEX])

    def test_first_yield_requires_a_complete_media_payload(self):
        seen = []

        def source():
            for block in (INIT, CHUNK[:-1], CHUNK[-1:], INDEX):
                seen.append(block)
                yield block

        stream = fragments(source())
        self.assertEqual(next(stream), INIT + CHUNK)
        self.assertEqual(len(seen), 3)
        self.assertEqual(list(stream), [INDEX])

    def test_invalid_or_truncated_media_is_rejected(self):
        for bad in (
            b"",
            INIT,
            CHUNK,
            INIT + CHUNK[:-1],
            INIT + CHUNK + b"x",
            INIT + box(b"moof") + box(b"mdat"),
            INIT + b"\xff\xff\xff\xffmoof",
            INIT + CHUNK + INDEX + CHUNK,
        ):
            with self.subTest(stream=bad), self.assertRaises(Problem):
                list(fragments([bad]))

    def test_layout_failure_during_pipe_read_precedes_the_empty_mp4_error(self):
        with tempfile.TemporaryDirectory() as root:
            work = Path(root)
            jvm = Mock()
            jvm.poll.return_value = None
            capture = Capture(None, None, work, jvm)

            def empty_video(*_):
                # The renderer reports the clipped row, closes its FIFO and wakes up FFmpeg.
                (work / "layout-error.txt").write_text("first")
                return INIT + INDEX

            with (
                patch("studio.adapters.live.selectors.DefaultSelector"),
                patch("studio.adapters.live.os.read", side_effect=empty_video),
                self.assertRaises(Problem) as failure,
            ):
                list(fragments(capture._read(Mock(), work, float("inf"))))
            self.assertEqual(failure.exception.code, "LAYOUT_OVERFLOW")
            self.assertEqual(failure.exception.event, "first")

    def test_completed_capture_does_not_restart_the_workers_on_verification_error(self):
        with tempfile.TemporaryDirectory() as root:
            host, jvm, ime = Mock(), Mock(), Mock()
            host.render_timeout.return_value = 30
            capture = Capture(host, Mock(), Path(root), jvm, ime)
            plan = Snapshot.freeze({"output": {}, "keyboard": {"mode": "off"}})

            def complete(encoder, work, deadline):
                (work / "observations.json").write_text("{}")
                yield INIT + CHUNK

            with (
                patch("studio.adapters.live.process"),
                patch.object(capture, "_read", side_effect=complete),
                patch("studio.adapters.live._stop") as stop,
                patch(
                    "studio.adapters.live.OutputVerifier.verify",
                    side_effect=Problem("MOTION_MISSING", "Test"),
                ),
                self.assertRaises(Problem),
            ):
                capture.render(plan, Mock())
            stop.assert_not_called()
            self.assertFalse(list(Path(root).iterdir()))

    def test_interrupting_an_active_writer_still_restarts_both_workers(self):
        with tempfile.TemporaryDirectory() as root:
            host, jvm, ime = Mock(), Mock(), Mock()
            host.render_timeout.return_value = 30
            capture = Capture(host, Mock(), Path(root), jvm, ime)
            plan = Snapshot.freeze({"output": {}, "keyboard": {"mode": "off"}})
            with (
                patch("studio.adapters.live.process"),
                patch.object(capture, "_read", side_effect=BrokenPipeError),
                patch("studio.adapters.live._stop") as stop,
                self.assertRaises(BrokenPipeError),
            ):
                capture.render(plan, Mock())
            self.assertEqual([call.args[0] for call in stop.call_args_list], [jvm, ime])
            self.assertFalse(list(Path(root).iterdir()))


class HTTPLimitsTest(unittest.TestCase):
    def test_existing_scenes_and_warmup(self):
        for doc in (example(), example("floris"), example("static"), example("live"), warmup()):
            self.assertEqual(scene(canonical(doc)), doc)

    def test_profile_photos_and_statuses(self):
        doc = warmup()
        actor = doc["participants"][1]

        def photo(size, fmt="JPEG"):
            with io.BytesIO() as data:
                Image.new("RGB", size).save(data, fmt)
                return "data:image/" + fmt.lower() + ";base64," + base64.b64encode(data.getvalue()).decode()

        for status in ("online", "demo", "recently", "long_ago", "very_long_ago"):
            actor.update(status=status, avatar=photo((256, 256)))
            doc["participants"][0]["avatar"] = photo((512, 512), "PNG")
            self.assertEqual(scene(canonical(doc)), doc)
        actor["status"] = "custom"
        with self.assertRaises(Problem):
            scene(canonical(doc))
        del actor["status"]
        for invalid in (
            "https://example.org/a.jpg",
            "data:image/png;base64,QQ==",
            photo((513, 513)),
            photo((32, 16)),
            photo((32, 32)).replace("jpeg", "png"),
            "data:image/png;base64," + "A" * 175000,
        ):
            actor["avatar"] = invalid
            with self.assertRaises(Problem) as failure:
                scene(canonical(doc))
            self.assertEqual(failure.exception.field, "/participants/1/avatar")

    def test_resource_limits_apply_only_to_http(self):
        doc = example()
        doc["output"]["durationMs"] = 120001
        with self.assertRaises(Problem) as e:
            scene(canonical(doc))
        self.assertEqual(e.exception.code, "SCENE_LIMIT")
        doc = example()
        doc["events"][0]["text"] = "x" * 4097
        with self.assertRaises(Problem):
            scene(canonical(doc))
        doc = example()
        doc["events"] *= 101
        with self.assertRaises(Problem):
            scene(canonical(doc))


class WireTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def setUp(self):
        self.service = self.server.service = Service(None, None)

    def send(self, path="/v1/render", body=None, headers=None):
        link = http.client.HTTPConnection(*self.server.server_address, timeout=4)
        self.addCleanup(link.close)
        link.request(
            "GET" if body is None else "POST",
            path,
            body=body,
            headers=headers or {"Content-Type": "application/json"},
        )
        response = link.getresponse()
        self.addCleanup(response.close)
        return response

    def test_readiness_and_schema(self):
        self.assertEqual(self.send("/healthz").status, 200)
        self.assertEqual(self.send("/readyz").status, 503)
        self.assertEqual(
            json.loads(self.send("/v1/scene.schema.json").read())["$id"], "urn:telegramchat:scene:v1"
        )
        self.assertEqual(self.send("/missing").status, 404)
        self.service.ready.set()
        self.assertEqual(json.loads(self.send("/readyz").read()), {"ready": True, "busy": False})

    def test_unavailable_keyboard_rejects_live_without_starting_capture(self):
        jvm = Mock()
        jvm.poll.return_value = None
        with tempfile.TemporaryDirectory() as root:
            self.service.capture = Capture(None, None, Path(root), jvm)
            self.service.ready.set()
            result = self.send(body=canonical(example("live")))
            self.assertEqual(result.status, 400)
            self.assertEqual(json.loads(result.read())["code"], "IME_UNAVAILABLE")
            self.assertEqual(list(Path(root).iterdir()), [])
            jvm.stdin.write.assert_not_called()
            self.assertEqual(json.loads(self.send("/readyz").read()), {"ready": True, "busy": False})

    def test_import_channel_authenticates_the_actual_packet(self):
        body = canonical({"scene": warmup(), "gifts": {}})
        with patch.dict("os.environ", STUDIO_BRIDGE_KEY=""):
            self.assertEqual(self.send(INTERNAL_PATH, body).status, 404)
        key = "ab" * 32
        headers = {"Content-Type": "application/json", SIGNATURE: signature(key, body)}
        with patch.dict("os.environ", STUDIO_BRIDGE_KEY=key):
            self.assertEqual(self.send(INTERNAL_PATH, body).status, 403)
            self.assertEqual(self.send(INTERNAL_PATH, body + b" ", headers).status, 403)
            self.assertEqual(self.send(INTERNAL_PATH, body, headers).status, 503)

    def test_busy_and_cold_requests_do_not_queue(self):
        raw = canonical(example())
        self.assertEqual(self.send(body=raw).status, 503)
        self.service.ready.set()
        with self.service.slot:
            response = self.send(body=raw)
            self.assertEqual(response.status, 429)
            self.assertEqual(response.getheader("Retry-After"), "1")
            self.assertEqual(json.loads(response.read())["code"], "WORKER_BUSY")

    def test_request_framing_and_bad_json(self):
        self.service.ready.set()
        self.service.capture = Mock()
        self.service.capture.jvm.poll.return_value = None
        self.assertEqual(self.send(body=b"x", headers={"Content-Type": "text/plain"}).status, 415)
        for header, code in [
            ({"Content-Length": str(MAX_BODY + 1)}, 413),
            ({"Transfer-Encoding": "chunked"}, 411),
        ]:
            response = self.send(body=b"", headers={"Content-Type": "application/json", **header})
            self.assertEqual(response.status, code)
        self.assertEqual(self.send(body=b'{"schema":"scene.v1","schema":"scene.v1"}').status, 400)
        self.service.capture.render.assert_not_called()
        self.assertFalse(self.service.slot.locked())

    def test_optional_error_record_is_sanitized_and_the_stream_remains_incomplete(self):
        problem = Problem("MOTION_MISSING", "private text", stage="verify", event="gift-2")

        def render(raw, emit, *, download):
            self.assertFalse(download)
            emit(INIT + CHUNK)
            raise problem

        with patch.object(self.service, "render", side_effect=render):
            for opt_in in (False, True):
                headers = {"Content-Type": "application/json"}
                if opt_in:
                    headers[ERROR_HEADER] = "1"
                response = self.send(body=b"fail", headers=headers)
                self.assertEqual(response.getheader(ERROR_HEADER), "1" if opt_in else None)
                with self.assertRaises(http.client.IncompleteRead) as interrupted:
                    response.read()
                data = interrupted.exception.partial
                self.assertEqual(data, INIT + CHUNK + (error_frame(problem) if opt_in else b""))
                self.assertNotIn(b"private", data)

    def test_download_progress_and_file_are_opt_in(self):
        def render(raw, emit, *, download):
            self.assertTrue(download)
            emit(progress_frame(2, 5))
            emit(b"video")
            return {"video": {"frames": 2}}

        with patch.object(self.service, "render", side_effect=render):
            result = self.send(
                body=b"ok", headers={"Content-Type": "application/json", "Accept": EXPORT_TYPE}
            )
            self.assertEqual(result.status, 200)
            self.assertEqual(result.getheader("Content-Type"), EXPORT_TYPE)
            self.assertEqual(result.read(), progress_frame(2, 5) + b"video")

    def test_stream_and_failure_after_headers(self):
        def render(raw, emit, *, download):
            self.assertFalse(download)
            emit(INIT + CHUNK)
            if raw == b"fail":
                raise Problem("VIDEO_INVALID", "Ошибка.", stage="verify")
            emit(CHUNK)
            return {"video": {"frames": 2}}

        with patch.object(self.service, "render", side_effect=render):
            result = self.send(body=b"ok")
            self.assertEqual(result.status, 200)
            self.assertTrue(result.chunked)
            self.assertEqual(result.getheader("Content-Type"), "video/mp4")
            self.assertEqual(result.read(), INIT + CHUNK * 2)
            failure = self.send(body=b"fail")
            with self.assertRaises(http.client.IncompleteRead):
                failure.read()
