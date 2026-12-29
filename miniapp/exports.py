"""Short-lived, owner-scoped MP4 exports that outlive a WebView connection."""

import http.client
import json
import secrets
import socket
import tempfile
import threading
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from studio.gift_transport import INTERNAL_PATH, SIGNATURE
from studio.render_stream import ERROR_HEADER, ERROR_TYPE, MAX_ERROR, error_fields
from studio.video import DEVICES, FPS

ACTIVE = {"preparing", "rendering", "verifying", "cancelling"}
HISTORY_LIMIT = 32


class ExportError(Exception):
    def __init__(self, code, event=None):
        self.code, self.event = code, event


def request_render(conn, body, packet, *, diagnostics=False):
    headers = {"Content-Type": "application/json"}
    if diagnostics:
        headers[ERROR_HEADER] = "1"
    if packet:
        body, headers[SIGNATURE] = packet
    conn.request("POST", INTERNAL_PATH if packet else "/v1/render", body, headers)


def renderer_error(response):
    """Only keep machine-readable diagnostics. Do not retain upstream bodies or user text."""
    try:
        problem = json.loads(response.read(65536))
        code, event = error_fields(problem.get("code"), problem.get("eventId"))
        if code:
            return ExportError(code, event)
    except (ValueError, AttributeError, RecursionError):
        pass
    return ExportError("NOT_READY")


def boxes(data):
    """Walk children of a small movie fragment, never scan compressed video for box names."""
    start = 0
    while start < len(data):
        size = int.from_bytes(data[start : start + 4], "big")
        if size < 8 or start + size > len(data):
            raise ExportError("VIDEO_INVALID")
        yield data[start + 4 : start + 8], data[start + 8 : start + size]
        start += size


def sample_count(moof):
    # The native profile has one H.264 track. Each trun starts with flags and a sample count.
    frames = 0
    for kind, traf in boxes(moof):
        if kind == b"traf":
            for name, run in boxes(traf):
                if name == b"trun" and len(run) >= 8:
                    frames += int.from_bytes(run[4:8], "big")
    if not frames:
        raise ExportError("VIDEO_INVALID")
    return frames


def copy_video(response, out, limit, total_frames, progress, *, diagnostics=False):
    """Count complete fragments while streaming to disk, then await the verified HTTP terminator."""
    expected = b"ftyp"
    frames = size = pending = 0
    while header := response.read(8):
        length = int.from_bytes(header[:4], "big")
        kind = header[4:]
        if diagnostics and kind == ERROR_TYPE:
            if not 8 < length <= MAX_ERROR + 8:
                raise ExportError("VIDEO_INTERRUPTED")
            payload = response.read(length - 8)
            if len(payload) != length - 8 or not payload.isascii():
                raise ExportError("VIDEO_INTERRUPTED")
            code, _, event = payload.decode("ascii").partition(" ")
            code, event = error_fields(code, event)
            raise ExportError(code or "VIDEO_INTERRUPTED", event)
        if kind != expected or length < 8 or length > 16 * 1024 * 1024:
            raise ExportError("VIDEO_INVALID")
        if size + length > limit:
            raise ExportError("VIDEO_LIMIT")
        size += length
        out.write(header)
        remaining = length - 8
        if kind == b"moof" and remaining > 65536:
            raise ExportError("VIDEO_INVALID")
        while remaining:
            block = response.read(min(65536, remaining))
            if not block:
                raise ExportError("VIDEO_INTERRUPTED")
            out.write(block)
            remaining -= len(block)
            if kind == b"moof":
                pending = sample_count(block)
        if kind == b"mdat":
            if not pending or length == 8 or frames + pending > total_frames:
                raise ExportError("VIDEO_INVALID")
            frames += pending
            pending = 0
            progress(frames, size)
            expected = b"mfra" if frames == total_frames else b"moof"
        else:
            expected = {b"ftyp": b"moov", b"moov": b"moof", b"moof": b"mdat", b"mfra": None}[kind]
    if frames != total_frames or expected not in (b"mfra", None):
        raise ExportError("VIDEO_INTERRUPTED")
    return size


@dataclass
class Export:
    owner: str
    duration: int
    fps: int
    device: str = "original"
    even_width: bool = False
    id: str = field(default_factory=lambda: secrets.token_hex(16))
    created: int = field(default_factory=lambda: int(time.time()))
    status: str = "preparing"
    frames: int = 0
    size: int = 0
    key: str = ""
    code: str = ""
    event: str | None = None
    deadline: float = float("inf")
    connection: socket.socket | None = None

    @property
    def total_frames(self):
        return (self.duration * self.fps + 999) // 1000

    def describe(self, public_url):
        spec = DEVICES[self.device].for_export(self.even_width)
        result = {
            "id": self.id,
            "createdAt": self.created,
            "status": self.status,
            "durationMs": self.duration,
            "fps": self.fps,
            "device": self.device,
            "width": spec.width,
            "height": spec.height,
            "frames": self.frames,
            "totalFrames": self.total_frames,
            "bytes": self.size,
        }
        if self.status == "ready":
            result["downloadUrl"] = f"{public_url or '.'}/downloads/{self.key}.mp4"
            result["expiresIn"] = max(0, int(self.deadline - time.monotonic()))
        if self.code:
            result["code"] = self.code
        if self.event:
            result["eventId"] = self.event
        return result


class Exports:
    """One shared renderer slot, no queue or persistent scene storage."""

    def __init__(self, gateway, limit):
        self.gateway, self.limit = gateway, limit
        self.items = {}
        self.lock = threading.Lock()

    def _reap(self):
        now = time.monotonic()
        downloads = self.gateway.downloads
        with downloads.lock:
            for key, job in list(self.items.items()):
                if job.deadline <= now or (job.key and job.key not in downloads.items):
                    del self.items[key]

    def recent(self, uid):
        with self.lock:
            self._reap()
            return [
                job.describe(self.gateway.public_url)
                for job in reversed(self.items.values())
                if job.owner == uid
            ][:8]

    def reap(self):
        with self.lock:
            self._reap()

    def cancel(self, uid, key):
        with self.lock:
            self._reap()
            job = self.items.get(key)
            if not job or job.owner != uid:
                return None
            if job.status in ACTIVE:
                job.status = "cancelling"
                if job.connection:
                    with suppress(OSError):
                        job.connection.shutdown(socket.SHUT_RDWR)
            return job.describe(self.gateway.public_url)

    def start(self, uid, body, packet):
        # The handler holds the same slot as /app/render until the worker takes ownership.
        output = json.loads(body)["output"]
        duration, fps = output["durationMs"], output["fps"]
        device = output.get("device", "original")
        even_width = output.get("evenWidth", False)
        if (
            type(duration) is not int
            or not 1 <= duration <= 120000
            or type(fps) is not int
            or fps not in FPS
            or not isinstance(device, str)
            or device not in DEVICES
            or type(even_width) is not bool
        ):
            raise ValueError
        job = Export(uid, duration, fps, device, even_width)
        pending = job.describe(self.gateway.public_url)
        with self.lock:
            self._reap()
            while len(self.items) >= HISTORY_LIMIT:
                # Failed attempts must not evict a still downloadable result.
                del self.items[next(k for k, item in self.items.items() if not item.key)]
            self.items[job.id] = job
            try:
                threading.Thread(target=self._run, args=(job, body, packet), daemon=True).start()
            except RuntimeError:
                del self.items[job.id]
                raise
        return pending

    def _run(self, job, body, packet):
        def progress(frames, size):
            with self.lock:
                if job.status == "cancelling":
                    raise ExportError("CANCELLED")
                job.frames, job.size = frames, size
                job.status = "verifying" if frames == job.total_frames else "rendering"

        conn = path = None
        failure = ExportError("NOT_READY")
        try:
            # Connecting to a missing bridge must not occupy the renderer slot for
            # the full video timeout. Register the socket before uploading assets.
            conn = self.gateway.upstream()
            stream_timeout, conn.timeout = conn.timeout, 5
            conn.connect()
            conn.sock.settimeout(stream_timeout)
            with self.lock:
                if job.status == "cancelling":
                    return
                job.connection = conn.sock
            request_render(conn, body, packet, diagnostics=True)
            with conn.getresponse() as response:
                if response.status != 200:
                    raise renderer_error(response)
                if not response.chunked or response.getheader("Content-Type") != "video/mp4":
                    raise ExportError("VIDEO_INVALID")
                failure = ExportError("VIDEO_INTERRUPTED")
                with tempfile.NamedTemporaryFile(delete=False) as out:
                    path = Path(out.name)
                    size = copy_video(
                        response,
                        out,
                        self.limit,
                        job.total_frames,
                        progress,
                        diagnostics=response.getheader(ERROR_HEADER) == "1",
                    )
            with self.lock:
                if job.status != "cancelling":
                    key = secrets.token_hex(24)
                    job.deadline = self.gateway.downloads.publish(key, path, job.owner)
                    job.size, job.status, job.key = size, "ready", key
                    path = None
        except ExportError as exc:
            failure = exc
        except (OSError, ValueError, http.client.HTTPException):
            pass  # The diagnostic depends on whether the server already began a video.
        finally:
            if conn is not None:
                with suppress(OSError):
                    conn.close()
            if path:
                with suppress(OSError):
                    path.unlink(missing_ok=True)
            with self.lock:
                job.connection = None
                if job.status != "ready":
                    if job.status == "cancelling":
                        job.status = "cancelled"
                    else:
                        job.status, job.code, job.event = "failed", failure.code, failure.event
                    job.deadline = time.monotonic() + 600
                self.gateway.slot.release()
