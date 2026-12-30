"""Local streaming HTTP adapter for one warm, offline Telegram renderer."""

from __future__ import annotations

import hmac
import json
import logging
import os
import signal
import tempfile
import threading
import time
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from studio.adapters.catalog import LocalMedia
from studio.adapters.demo import demo_materials
from studio.adapters.imported import ImportedMedia
from studio.adapters.live import runtime
from studio.adapters.materials import read_material
from studio.adapters.native import NativeHost, elapsed_ms
from studio.adapters.scene import decode_scene, scene_schema
from studio.errors import Problem
from studio.gift_transport import INTERNAL_PATH, MAX_ENVELOPE, SIGNATURE, encode, signature
from studio.media.application import Catalog
from studio.media.domain import BOT, MIRROR, check
from studio.render_stream import ERROR_HEADER, EXPORT_TYPE, error_frame
from studio.staging.application import prepare
from studio.wire import parse

MAX_BODY = 1024 * 1024
MAX_DURATION = 120_000
MAX_ROWS = 200
LOG = logging.getLogger("studio.http")


def scene(raw):
    doc = decode_scene(raw)
    if doc["output"]["durationMs"] > MAX_DURATION or len(doc["events"]) > MAX_ROWS:
        raise Problem("SCENE_LIMIT", "Для HTTP допустимо до 120 секунд и 200 строк.", stage="read")
    if any(len(actor["name"]) > 128 for actor in doc["participants"]) or any(
        len(row.get("text", "")) > 4096 for row in doc["events"]
    ):
        raise Problem("SCENE_LIMIT", "Слишком длинное имя или сообщение.", stage="read")
    return doc


def warmup():
    # A real, disposable render exercises the complete path, including the decoder.
    return {
        "schema": "scene.v1",
        "id": "warmup",
        "purpose": "private-demo",
        "participants": [{"id": "a", "name": "А"}, {"id": "b", "name": "Б"}],
        "selfId": "a",
        "keyboard": {"mode": "off"},
        "output": {"profile": "android-xhdpi-dark-v1", "fps": 30, "durationMs": 600},
        "events": [
            {
                "id": "first",
                "kind": "message",
                "senderId": "b",
                "atMs": 0,
                "chatTime": "12:00",
                "text": "Привет",
            }
        ],
    }


def load_gifts(media, root):
    """Import only verified gift bundles. HTTP never exposes paths or source manifests."""
    catalog = []
    if root is None:
        return catalog
    for folder in sorted(root.iterdir()):
        if folder.name.startswith("."):
            continue
        check(folder.is_dir() and not folder.is_symlink(), "Неверная папка подарка.")
        material = read_material(folder / "manifest.json", folder.name)
        record = material.revision
        check(
            record["source"] in (BOT, MIRROR)
            and record["kind"] in ("regular", "collectible")
            and record["purposes"] == ["private-demo"],
            "Недопустимый источник подарка.",
        )
        media.publish(material)
        info = record["metadata"]
        item = {
            "asset": record["ref"],
            "kind": record["kind"],
            "title": info["title"],
            "source": record["source"],
        }
        if record["kind"] == "regular":
            item["stars"] = info["stars"]
        else:
            item.update(model=info["model"], pattern=info["pattern"], backdrop=info["backdrop"]["name"])
        catalog.append(item)
    return catalog


class Service:
    def __init__(self, host, media, gifts=None):
        self.gifts = load_gifts(media, gifts)
        self.host = host
        self.media = media
        self.catalog = Catalog(media)
        self.slot = threading.Lock()
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.capture = None

    def supervise(self):
        # The offline guard ties the JVM lifetime to the spawning thread. Keep that
        # thread alive across HTTP connections, including idle periods.
        while not self.stop.is_set():
            try:
                with runtime(self.host, self.media) as capture:
                    start = time.monotonic()
                    capture.render(prepare(warmup(), self.catalog).plan, lambda _: None)
                    self.capture = capture
                    self.ready.set()
                    LOG.info("worker ready after %d ms", elapsed_ms(start))
                    try:
                        while capture.running() and not self.stop.wait(0.2):
                            pass
                    finally:
                        self.ready.clear()
                        with self.slot:
                            self.capture = None
            except Exception as exc:
                LOG.error("worker initialization failed (%s)", getattr(exc, "code", type(exc).__name__))
            self.stop.wait(1)

    def render(self, raw, emit, *, imported=False, download=False):
        if not self.ready.is_set():
            raise Problem("WARMING_UP", "Идёт прогрев исполнителя.", stage="render")
        if not self.slot.acquire(blocking=False):
            raise Problem("WORKER_BUSY", "Исполнитель занят.", stage="render")
        try:
            if not self.ready.is_set() or self.capture is None or not self.capture.running():
                raise Problem("WARMING_UP", "Идёт прогрев исполнителя.", stage="render")
            if imported:
                packet = parse(raw)
                if set(packet) != {"scene", "gifts"} or len(encode(packet["scene"])) > MAX_BODY:
                    raise Problem("BAD_INPUT", "Неверная сцена.", stage="read")
                doc = scene(encode(packet["scene"]))
                media = ImportedMedia(self.media, doc, packet["gifts"])
                return self.capture.render(
                    prepare(doc, Catalog(media)).plan, emit, media=media, download=download
                )
            plan = prepare(scene(raw), self.catalog).plan
            return self.capture.render(plan, emit, download=download)
        finally:
            if self.capture is not None and not self.capture.running():
                self.ready.clear()
            self.slot.release()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "TelegramChat"
    sys_version = ""
    timeout = 15

    def log_message(self, *args):
        # Do not log request content, query strings, participant names or credentials.
        pass

    def _json(self, status, value):
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        if status in (429, 503):
            self.send_header("Retry-After", "1")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        service = self.server.service
        if self.path == "/healthz":
            self._json(200, {"alive": True})
        elif self.path == "/v1/gifts":
            self._json(200, {"purpose": "private-demo", "gifts": service.gifts})
        elif self.path == "/v1/scene.schema.json":
            self._json(200, scene_schema())
        elif self.path == "/readyz":
            ready = service.ready.is_set()
            state = {"ready": ready, "busy": service.slot.locked()}
            if ready and getattr(service.capture, "ime", None) is not None:
                state["liveKeyboard"] = True
            self._json(200 if ready else 503, state)
        else:
            self._json(404, {"code": "NOT_FOUND"})

    def _body(self, limit=MAX_BODY):
        if self.headers.get_content_type() != "application/json":
            raise Problem("CONTENT_TYPE", "Ожидается application/json.", stage="read")
        sizes = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(sizes) != 1:
            raise Problem("LENGTH_REQUIRED", "Укажите один Content-Length.", stage="read")
        size = sizes[0]
        if not size.isascii() or not size.isdigit() or len(size) > 10 or int(size) > limit:
            raise Problem("BODY_LIMIT", "Слишком большой запрос.", stage="read")
        data = self.rfile.read(int(size))
        if len(data) != int(size):
            raise Problem("BAD_INPUT", "Неполное тело запроса.", stage="read")
        return data

    def do_POST(self):
        start = time.monotonic()
        self.close_connection = True
        key = os.getenv("STUDIO_BRIDGE_KEY", "")
        internal = self.path == INTERNAL_PATH and bool(key)
        if self.path != "/v1/render" and not internal:
            self._json(404, {"code": "NOT_FOUND"})
            return
        first = None
        diagnostics = self.headers.get(ERROR_HEADER) == "1"
        download = self.headers.get("Accept") == EXPORT_TYPE

        def emit(fragment):
            nonlocal first
            if first is None:
                first = elapsed_ms(start)
                self.send_response(200)
                self.send_header("Content-Type", EXPORT_TYPE if download else "video/mp4")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Transfer-Encoding", "chunked")
                self.send_header("Connection", "close")
                self.send_header("X-Accel-Buffering", "no")
                if diagnostics:
                    self.send_header(ERROR_HEADER, "1")
                self.send_header("Server-Timing", f"first_fragment;dur={first}")
                self.end_headers()
            self.wfile.write(f"{len(fragment):X}\r\n".encode("ascii") + fragment + b"\r\n")

        try:
            if internal:
                raw = self._body(MAX_ENVELOPE)
                if not hmac.compare_digest(
                    self.headers.get(SIGNATURE, "").encode(), signature(key, raw).encode()
                ):
                    self._json(403, {"code": "ACCESS_DENIED"})
                    return
                checks = self.server.service.render(raw, emit, imported=True, download=download)
            else:
                checks = self.server.service.render(self._body(), emit, download=download)
            # Finish chunked framing only after decoding and verifying the entire MP4.
            self.wfile.write(b"0\r\n\r\n")
            LOG.info(
                "verified frames=%d first_ms=%d total_ms=%d",
                checks["video"]["frames"],
                first,
                elapsed_ms(start),
            )
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            LOG.warning("client disconnected or timed out")
        except Exception as exc:
            problem = (
                exc
                if isinstance(exc, Problem)
                else Problem("INTERNAL_ERROR", "Ошибка обработки запроса.", stage="render")
            )
            LOG.warning("capture failed code=%s started=%s", problem.code, first is not None)
            # Only the background-export reader understands this record. Other
            # clients still see an incomplete response. Never send a zero chunk.
            if first is not None and diagnostics:
                with suppress(OSError):
                    emit(error_frame(problem))
            if first is None:
                status = {
                    "CONTENT_TYPE": 415,
                    "BODY_LIMIT": 413,
                    "LENGTH_REQUIRED": 411,
                    "WORKER_BUSY": 429,
                    "WARMING_UP": 503,
                    "STAGE_TIMEOUT": 504,
                    "LAYOUT_OVERFLOW": 422,
                }.get(problem.code, 500 if problem.stage in {"render", "encode", "verify"} else 400)
                self._json(status, problem.public())


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    host = NativeHost(Path(os.environ["STUDIO_HOST"]) if os.getenv("STUDIO_HOST") else None)
    host.check()
    with tempfile.TemporaryDirectory(prefix="telegramchat-media-") as directory:
        media = LocalMedia(Path(directory))
        for item in demo_materials(host.root):
            media.publish(item)
        gifts = os.getenv("STUDIO_GIFTS")
        service = Service(host, media, Path(gifts) if gifts else None)
        LOG.info("loaded %d catalog gifts", len(service.gifts))
        with ThreadingHTTPServer((os.getenv("STUDIO_BIND", "127.0.0.1"), 8080), Handler) as server:
            server.service = service
            thread = threading.Thread(target=service.supervise, daemon=True)
            thread.start()
            signal.signal(signal.SIGTERM, lambda *_: service.stop.set())
            server.timeout = 0.25
            try:
                while not service.stop.is_set():
                    server.handle_request()
            except KeyboardInterrupt:
                pass
            finally:
                service.stop.set()
                thread.join(timeout=5)


if __name__ == "__main__":
    main()
