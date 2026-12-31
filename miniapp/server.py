"""Mini App backend. Only this service is intended to sit behind HTTPS."""

import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from miniapp.avatars import AvatarError, Avatars
from miniapp.exports import Exports, request_render
from miniapp.telegram_gifts import NFT, GiftError, TelegramGifts
from miniapp.telegram_gifts import item as gift_item
from studio.errors import Problem
from studio.gift_transport import GIFT_REF
from studio.video import DEVICES, FPS
from studio.wire import parse

STATIC = Path(__file__).parent / "static"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/api.js": ("api.js", "text/javascript; charset=utf-8"),
    "/ui.js": ("ui.js", "text/javascript; charset=utf-8"),
    "/files.js": ("files.js", "text/javascript; charset=utf-8"),
    "/scene-gifts.js": ("scene-gifts.js", "text/javascript; charset=utf-8"),
    "/scene-avatars.js": ("scene-avatars.js", "text/javascript; charset=utf-8"),
    "/videos.js": ("videos.js", "text/javascript; charset=utf-8"),
    "/timeline.js": ("timeline.js", "text/javascript; charset=utf-8"),
    "/keyboard-timeline.js": ("keyboard-timeline.js", "text/javascript; charset=utf-8"),
    "/emoji-picker.js": ("emoji-picker.js", "text/javascript; charset=utf-8"),
    "/gift-events.js": ("gift-events.js", "text/javascript; charset=utf-8"),
    "/gift-actions.json": (
        STATIC.parents[1] / "studio/resources/gift-actions.json",
        "application/json; charset=utf-8",
    ),
    "/emoji.json": (STATIC.parents[1] / "studio/resources/emoji.json", "application/json; charset=utf-8"),
    "/unicode-license.txt": (
        STATIC.parents[1] / "studio/resources/Unicode-LICENSE.txt",
        "text/plain; charset=utf-8",
    ),
    "/scene-tools.js": ("scene-tools.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/player.js": ("player.js", "text/javascript; charset=utf-8"),
    "/wallpaper.svg": ("wallpaper.svg", "image/svg+xml"),
    "/lottie-license.txt": ("lottie-license.txt", "text/plain"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/inter-license.txt": ("inter-license.txt", "text/plain"),
    "/latin.woff2": ("latin.woff2", "font/woff2"),
    "/cyrillic.woff2": ("cyrillic.woff2", "font/woff2"),
}
ASSET = re.compile(r"[a-z][a-z0-9_-]{0,63}@[1-9][0-9]{0,63}")
DOWNLOAD = re.compile(r"/downloads/([a-f0-9]{48})\.(mp4|json)")
DOCUMENTS = {"mp4": ("chat.mp4", "video/mp4"), "json": ("chat.scene.json", "application/json")}
MAX_SCENE = 1024 * 1024
LINK_TTL = 600
CANCEL = re.compile(r"/app/exports/([a-f0-9]{32})/cancel")
MAX_VIDEO = int(os.getenv("MINIAPP_VIDEO_MIB", "96")) * 1024 * 1024
MAX_SAVED = int(os.getenv("MINIAPP_CACHE_MIB", "240")) * 1024 * 1024
if not 0 < MAX_VIDEO <= MAX_SAVED:
    raise ValueError("Invalid video and download cache limits")
MAX_AGE = 3600
MAX_DOCUMENT = 50_000_000
TELEGRAM_WEB = "https://web.telegram.org"


def byte_range(value, size):
    """Return one inclusive byte interval, or None to serve the entire file."""
    match = re.fullmatch(r"bytes=(\d{0,19})-(\d{0,19})", value.strip(), re.IGNORECASE)
    if not match or not any(match.groups()):
        return None
    left, right = match.groups()
    if left:
        start = int(left)
        end = min(int(right), size - 1) if right else size - 1
    else:
        start, end = max(0, size - int(right)), size - 1
    if start > end:
        raise ValueError("Unsatisfiable range")
    return start, end


def send_to_chat(token, uid, stream, size, kind):
    """Send only to the requesting user's private chat, with a server-selected file type."""
    filename, mime = DOCUMENTS[kind]
    video = kind == "mp4"
    method, part = ("sendVideo", "video") if video else ("sendDocument", "document")
    boundary = secrets.token_hex(24)
    options = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="supports_streaming"\r\n\r\ntrue\r\n'
        if video
        else ""
    )
    header = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{uid}\r\n'
        f'{options}--{boundary}\r\nContent-Disposition: form-data; name="{part}"; filename="{filename}"\r\n'
        f"Content-Type: {mime}\r\n\r\n"
    ).encode()
    trailer = f"\r\n--{boundary}--\r\n".encode()
    conn = http.client.HTTPSConnection("api.telegram.org", timeout=90)
    try:
        conn.putrequest("POST", f"/bot{token}/{method}")
        conn.putheader("Content-Type", f"multipart/form-data; boundary={boundary}")
        conn.putheader("Content-Length", str(len(header) + size + len(trailer)))
        conn.endheaders(header)
        while chunk := stream.read(65536):
            conn.send(chunk)
        conn.send(trailer)
        with conn.getresponse() as response:
            if response.status in (400, 403):
                return "BOT_CHAT_UNAVAILABLE"
            if response.status == 200 and json.loads(response.read(65536)).get("ok") is True:
                return "SENT"
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        conn.close()
    return "DELIVERY_FAILED"


def verify_init(data, token, now):
    """Authenticate raw Telegram initData. Only a verified ID may select a draft."""
    if not token or not data or len(data) > 16384:
        raise ValueError
    pairs = parse_qsl(data, keep_blank_values=True, strict_parsing=True, errors="strict", max_num_fields=40)
    fields = dict(pairs)
    if len(pairs) != len(fields) or any("\n" in k + v or "\r" in k + v for k, v in pairs):
        raise ValueError
    received = fields.pop("hash", "")
    check = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not re.fullmatch("[a-f0-9]{64}", received) or not hmac.compare_digest(received, expected):
        raise ValueError
    age = now - int(fields.get("auth_date", "0"))
    if not -30 <= age <= MAX_AGE:
        raise ValueError
    user = json.loads(fields.get("user", "{}"))
    if not isinstance(user, dict) or type(user.get("id")) is not int or user["id"] <= 0:
        raise ValueError
    return user["id"]


def preview_palette(palette):
    """Normalize the backdrop variants accepted by the Studio catalog and Bot API."""
    if "center" in palette:
        keys = ("center", "edge", "pattern")
    else:
        keys = (
            "center_color",
            "edge_color",
            "symbol_color" if "symbol_color" in palette else "pattern_color",
        )
    result = {}
    for key, name in zip(keys, ("center", "edge", "pattern"), strict=True):
        color = palette[key]
        if type(color) is not int or not 0 <= color <= 0xFFFFFF:
            raise ValueError
        result[name] = f"#{color:06x}"
    return result


def collectible_details(gift, manifest):
    gift["palette"] = preview_palette(manifest["backdrop"])
    link = manifest.get("source_evidence", {}).get("public_reference", "")
    match = NFT.fullmatch(link) if isinstance(link, str) else None
    if match and link.startswith("https://t.me/nft/"):
        gift["url"] = "https://t.me/nft/" + match[1]
        gift["edition"] = int(match[1].rsplit("-", 1)[1])


def imported_item(bundle):
    gift = gift_item(bundle)
    if gift["kind"] == "collectible":
        collectible_details(gift, bundle["manifest"])
    return gift


def public_origin(url):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or parts.username is not None
        or not parts.netloc.isascii()
        or not re.fullmatch(r"[a-zA-Z0-9.-]+(?::\d{1,5})?", parts.netloc)
    ):
        raise ValueError("MINIAPP_URL must be an HTTPS origin without a path")
    return "https://" + parts.netloc.lower()


def public_prefix(value):
    """External path stripped by the reverse proxy. Origin checks still use only scheme and host."""
    if value and not re.fullmatch(r"/[a-z][a-z0-9_-]{0,62}", value):
        raise ValueError("MINIAPP_PATH must be empty or a single path like /telegramchat")
    return value


@dataclass
class Download:
    deadline: float
    path: Path
    owner: str
    delivered: bool = False


class Downloads:
    """Short-lived capability URLs for Telegram's native download dialog."""

    def __init__(self, limit=None):
        self.limit = limit
        self.items = {}
        self.lock = threading.Lock()

    def reap(self):
        with self.lock:
            for key, item in list(self.items.items()):
                if item.deadline <= time.monotonic():
                    item.path.unlink(missing_ok=True)
                    del self.items[key]

    def publish(self, key, path, owner):
        size = path.stat().st_size
        limit = self.limit if self.limit is not None else MAX_SAVED
        if size > limit:
            raise OSError("File too large for this cache")
        with self.lock:
            while (
                len(self.items) >= 8
                or sum(item.path.stat().st_size for item in self.items.values()) + size > limit
            ):
                self.items.pop(next(iter(self.items))).path.unlink(missing_ok=True)
            self.items[key] = Download(time.monotonic() + LINK_TTL, path, owner)
            return self.items[key].deadline

    def open(self, key, owner=None):
        self.reap()
        with self.lock:
            item = self.items.get(key)
            if item and (owner is None or owner == item.owner):
                return item, item.path.open("rb")
        return None, None


class Gateway(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address,
        api,
        catalog,
        token="",
        url="",
        allowed=(),
        prefix="",
        index=None,
        imports=None,
        avatars=None,
    ):
        if bool(token) != bool(url) or (allowed and not token):
            raise ValueError("Set both MINIAPP_URL and MINIAPP_BOT_TOKEN for Telegram mode")
        self.origin = public_origin(url) if url else ""
        self.public_url = self.origin + public_prefix(prefix)
        self.index = None
        self.last_catalog = None
        if index:
            snapshot = json.loads(Path(index).read_bytes())
            if snapshot.get("purpose") != "private-demo" or not isinstance(snapshot.get("gifts"), list):
                raise ValueError("Invalid private catalog snapshot")
            self.index = snapshot["gifts"]
        self.token, self.allowed = token, set(allowed)
        self.imports = imports if token else None
        self.avatars = avatars if token else None
        self.catalog = Path(catalog)
        self.api = urlsplit(api)
        if self.api.scheme != "http" or not self.api.hostname or self.api.path not in ("", "/"):
            raise ValueError("STUDIO_API must point to the internal HTTP renderer")
        self.downloads = Downloads()
        # A series of JSON saves must never evict a ready video or occupy the renderer.
        self.scene_files = Downloads(limit=2 * MAX_SCENE)
        self.slot = threading.Lock()
        self.exports = Exports(self, MAX_VIDEO)
        self.delivery_slot = threading.Lock()
        super().__init__(address, Handler)

    def service_actions(self):
        self.downloads.reap()
        self.scene_files.reap()
        self.exports.reap()

    def upstream(self):
        return http.client.HTTPConnection(self.api.hostname, self.api.port or 80, timeout=300)

    def features(self):
        # The catalog and editing must remain available when the renderer is offline.
        conn = self.upstream()
        conn.timeout = 3
        try:
            conn.request("GET", "/readyz")
            with conn.getresponse() as response:
                status = json.loads(response.read(4096))
                if isinstance(status, dict):
                    if response.status == 503 and status.get("ready") is False:
                        return {"renderer": "warming", "liveKeyboard": False}
                    if response.status == 200 and status.get("ready") is True:
                        busy = status.get("busy") is True or self.slot.locked()
                        return {
                            "renderer": "busy" if busy else "ready",
                            "liveKeyboard": status.get("liveKeyboard") is True,
                        }
        except (OSError, ValueError, RecursionError, http.client.HTTPException):
            pass
        finally:
            conn.close()
        return {"renderer": "offline", "liveKeyboard": False}

    def manifest(self, ref):
        if not ASSET.fullmatch(ref):
            raise ValueError
        base = self.catalog / ref
        path = base / "manifest.json"
        if base.is_symlink() or path.is_symlink() or path.stat().st_size > 1024 * 1024:
            raise ValueError
        return json.loads(path.read_bytes())

    def gifts(self):
        # A separate renderer may be offline. Editing uses the same mounted catalog snapshot.
        if self.index is not None:
            return [dict(gift) for gift in self.index]
        # Reuse the base catalog for the concurrent tile requests on startup. A
        # renderer restart must not prevent reopening a draft or a finished video.
        # Imported gifts are per owner and must never enter this shared snapshot.
        cached = self.last_catalog
        if cached is None or cached[0] <= time.monotonic():
            conn = self.upstream()
            conn.timeout = 3
            try:
                conn.request("GET", "/v1/gifts")
                with conn.getresponse() as response:
                    if response.status != 200:
                        raise OSError
                    items = json.loads(response.read(2**20))["gifts"]
                    if not isinstance(items, list) or not all(
                        isinstance(g, dict) and "asset" in g and "kind" in g for g in items
                    ):
                        raise ValueError
                    cached = (time.monotonic() + 5, items)
                    self.last_catalog = cached
            except (OSError, ValueError, KeyError, TypeError, RecursionError, http.client.HTTPException):
                if cached is None:
                    raise OSError("Renderer catalog unavailable") from None
                cached = (time.monotonic() + 5, cached[1])
                self.last_catalog = cached
            finally:
                conn.close()
        return [dict(gift) for gift in cached[1]]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 20

    def handle(self):
        try:
            super().handle()
        except (ConnectionError, TimeoutError):
            # Telegram may dismiss a WebView while resources are still being loaded.
            self.close_connection = True

    def log_message(self, *args):
        pass  # Never log launch data, drafts, or bearer download links.

    def reply(self, status, data, mime="application/json; charset=utf-8", cache="no-store"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if mime.startswith("text/html"):
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; "
                "object-src 'none'; base-uri 'none'; form-action 'none'; "
                "frame-ancestors 'self' https://web.telegram.org https://*.telegram.org",
            )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def valid_host(self):
        host = self.headers.get("Host", "").lower()
        if self.server.origin:
            ok = "https://" + host == self.server.origin
        else:
            ok = re.fullmatch(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?", host) is not None
        origin = self.headers.get("Origin")
        if origin and self.command == "POST":
            ok = ok and origin == (self.server.origin or "http://" + host)
        if not ok:
            self.reply(403, {"code": "INVALID_ORIGIN"})
        return ok

    def user(self):
        if not self.server.token:
            return "local"
        try:
            auth = self.headers.get("Authorization", "")
            if not auth.startswith("tma "):
                raise ValueError
            uid = verify_init(auth[4:], self.server.token, int(time.time()))
        except (ValueError, RecursionError):
            self.reply(401, {"code": "OPEN_IN_TELEGRAM"})
            return None
        if self.server.allowed and uid not in self.server.allowed:
            self.reply(403, {"code": "ACCESS_DENIED"})
            return None
        return str(uid)

    def do_OPTIONS(self):
        if not self.valid_host():
            return
        if not DOWNLOAD.fullmatch(urlsplit(self.path).path):
            return self.reply(404, {"code": "NOT_FOUND"})
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", TELEGRAM_WEB)
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Range")
        self.end_headers()

    def files(self, kind):
        return self.server.scene_files if kind == "json" else self.server.downloads

    def download(self, key, kind):
        filename, mime = DOCUMENTS[kind]
        _, stream = self.files(kind).open(key)
        if not stream:
            return self.reply(404, {"code": "EXPIRED"})
        with stream:
            size = os.fstat(stream.fileno()).st_size
            try:
                part = byte_range(self.headers.get("Range", ""), size) if self.command == "GET" else None
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.send_header("Access-Control-Allow-Origin", TELEGRAM_WEB)
                self.end_headers()
                return
            start, end = part or (0, size - 1)
            remaining = end - start + 1
            self.send_response(206 if part else 200)
            if part:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(remaining))
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Access-Control-Allow-Origin", TELEGRAM_WEB)
            self.send_header(
                "Access-Control-Expose-Headers", "Content-Disposition, Content-Range, Accept-Ranges"
            )
            self.send_header("Cache-Control", "private, no-store")
            self.end_headers()
            if self.command == "GET":
                stream.seek(start)
                while remaining and (chunk := stream.read(min(remaining, 65536))):
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

    def save_scene(self, uid, body):
        # Keep the original UTF-8 bytes, including whitespace. A backup should
        # also work with missing assets and when the renderer is unavailable.
        try:
            scene = parse(body)
            if (
                scene.get("schema") != "scene.v1"
                or scene.get("purpose") != "private-demo"
                or not isinstance(scene.get("id"), str)
                or not isinstance(scene.get("selfId"), str)
                or not isinstance(scene.get("participants"), list)
                or len(scene["participants"]) != 2
                or not isinstance(scene.get("output"), dict)
                or not isinstance(scene.get("keyboard"), dict)
                or not isinstance(scene.get("events"), list)
                or not 1 <= len(scene["events"]) <= 200
                or not all(isinstance(e, dict) for e in scene["events"] + scene["participants"])
            ):
                raise ValueError
        except (Problem, ValueError):
            return self.reply(400, {"code": "BAD_INPUT"})
        key = secrets.token_hex(24)
        path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False) as file:
                path = Path(file.name)
                file.write(body)
            self.server.scene_files.publish(key, path, uid)
        except OSError:
            if path:
                path.unlink(missing_ok=True)
            return self.reply(503, {"code": "SCENE_UNAVAILABLE"})
        return self.reply(
            201,
            {
                "downloadUrl": f"{self.server.public_url}/downloads/{key}.json",
                "bytes": len(body),
                "expiresIn": LINK_TTL,
            },
        )

    def send_file(self, uid, body, kind):
        try:
            payload = json.loads(body)
            key = payload["key"]
            if set(payload) != {"key"} or not re.fullmatch("[a-f0-9]{48}", key):
                raise ValueError
        except (ValueError, KeyError, TypeError, RecursionError):
            return self.reply(400, {"code": "BAD_INPUT"})
        if not self.server.delivery_slot.acquire(blocking=False):
            return self.reply(429, {"code": "DELIVERY_BUSY"})
        try:
            result = self.deliver(uid, key, kind)
        finally:
            self.server.delivery_slot.release()
        self.reply(*result)

    def deliver(self, uid, key, kind):
        item, stream = self.files(kind).open(key, uid)
        if not stream:
            return 404, {"code": "EXPIRED"}
        with stream:
            size = os.fstat(stream.fileno()).st_size
            if size > MAX_DOCUMENT:
                return 413, {"code": "DOCUMENT_LIMIT"}
            if not item.delivered:
                result = send_to_chat(self.server.token, uid, stream, size, kind)
                if result != "SENT":
                    return 502, {"code": result}
                item.delivered = True
            return 200, {"ok": True}

    def do_GET(self):
        if not self.valid_host():
            return
        path = urlsplit(self.path).path
        if path in FILES:
            name, mime = FILES[path]
            data = (STATIC / name).read_bytes()
            if path == "/" and self.server.token:
                sdk = b'<script src="https://telegram.org/js/telegram-web-app.js?65"></script>'
                data = data.replace(b"<!-- telegram-sdk -->", sdk)
            return self.reply(
                200,
                data,
                mime,
                "no-cache"
                if path in {"/", "/emoji.json", "/gift-actions.json"}
                or path.endswith((".js", ".css"))
                and path != "/player.js"
                else "public, max-age=86400",
            )
        match = DOWNLOAD.fullmatch(path)
        if match:
            return self.download(match[1], match[2])
        uid = self.user()
        if not uid:
            return
        try:
            imports = self.server.imports
            if path == "/app/features":
                return self.reply(200, self.server.features())
            if path == "/app/exports":
                return self.reply(200, {"exports": self.server.exports.recent(uid)})
            if path == "/app/telegram-gifts" and imports:
                return self.reply(200, {"gifts": imports.query(uid)})
            if path == "/app/catalog":
                gifts = self.server.gifts()
                for item in gifts:
                    if item["kind"] == "collectible":
                        collectible_details(item, self.server.manifest(item["asset"]))
                if imports:
                    gifts.extend(imported_item(bundle) for bundle in imports.catalog(uid))
                return self.reply(
                    200,
                    {
                        "user": uid,
                        "gifts": gifts,
                        "telegramGifts": bool(imports),
                        "avatarCodes": self.server.avatars is not None,
                        "devices": [{"id": key, **device._asdict()} for key, device in DEVICES.items()],
                        "fps": FPS,
                    },
                )
            if path.startswith(("/app/gifts/", "/app/patterns/")):
                ref = path.split("/", 3)[-1]
                if imports and GIFT_REF.fullmatch(ref):
                    role = "pattern" if path.startswith("/app/patterns/") else "animation"
                    return self.reply(200, imports.preview(uid, ref, role))
                if ASSET.fullmatch(ref) and any(g["asset"] == ref for g in self.server.gifts()):
                    base = self.server.catalog / ref
                    manifest = self.server.manifest(ref)
                    part = manifest["pattern" if path.startswith("/app/patterns/") else "animation"]
                    asset = (base / part["path"]).resolve()
                    if not asset.is_relative_to(base.resolve()) or asset.stat().st_size > 4 * 1024 * 1024:
                        raise ValueError
                    data = asset.read_bytes()
                    if hashlib.sha256(data).hexdigest() != part["sha256"]:
                        raise ValueError
                    return self.reply(200, data, cache="no-store")
        except GiftError as exc:
            return self.reply(exc.status, {"code": exc.code})
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            return self.reply(502, {"code": "NOT_READY"})
        self.reply(404, {"code": "NOT_FOUND"})

    do_HEAD = do_GET

    def do_POST(self):
        self.close_connection = True
        if not self.valid_host():
            return
        uid = self.user()
        if not uid:
            return
        imports = self.server.imports
        importing = self.path == "/app/telegram-gifts" and imports is not None
        photos = self.path == "/app/avatars" and self.server.avatars is not None
        saving = self.path == "/app/scene-file" and self.server.token
        sending = (
            {"/app/send-video": "mp4", "/app/send-scene": "json"}.get(self.path)
            if self.server.token
            else None
        )
        exporting = self.path == "/app/exports"
        cancelling = CANCEL.fullmatch(self.path)
        if self.path != "/app/render" and not any(
            (exporting, cancelling, importing, photos, sending, saving)
        ):
            return self.reply(404, {"code": "NOT_FOUND"})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"code": "CONTENT_TYPE"})
        lengths = self.headers.get_all("Content-Length", [])
        if (
            "Transfer-Encoding" in self.headers
            or len(lengths) != 1
            or not re.fullmatch(r"[0-9]{1,7}", lengths[0])
            or not 0 < int(lengths[0]) <= MAX_SCENE
        ):
            return self.reply(413, {"code": "BODY_LIMIT"})
        body = self.rfile.read(int(lengths[0]))
        if len(body) != int(lengths[0]):
            return self.reply(400, {"code": "BAD_INPUT"})
        if cancelling:
            if body.strip() != b"{}":
                return self.reply(400, {"code": "BAD_INPUT"})
            status = self.server.exports.cancel(uid, cancelling[1])
            if not status:
                return self.reply(404, {"code": "NOT_FOUND"})
            return self.reply(200, status)
        if photos:
            try:
                return self.reply(200, self.server.avatars.exchange(uid, parse(body)))
            except Problem:
                return self.reply(400, {"code": "AVATAR_INVALID"})
            except AvatarError as exc:
                return self.reply(exc.status, {"code": exc.code})
        if saving:
            return self.save_scene(uid, body)
        if sending:
            return self.send_file(uid, body, sending)
        if importing:
            try:
                payload = json.loads(body)
                if (
                    len(body) > 1024
                    or not isinstance(payload, dict)
                    or set(payload) != {"reference"}
                    or not isinstance(payload["reference"], str)
                ):
                    raise GiftError("GIFT_REFERENCE")
                return self.reply(200, imported_item(imports.query(uid, payload["reference"])))
            except GiftError as exc:
                return self.reply(exc.status, {"code": exc.code})
            except (ValueError, RecursionError):
                return self.reply(400, {"code": "GIFT_REFERENCE"})
            except OSError:
                return self.reply(503, {"code": "NOT_READY"})
        if not self.server.slot.acquire(blocking=False):
            return self.reply(429, {"code": "WORKER_BUSY"})
        handed_off = False
        try:
            packet = imports.packet(uid, body) if imports else None
            if exporting:
                try:
                    job = self.server.exports.start(uid, body, packet)
                except (ValueError, KeyError, TypeError, RecursionError):
                    result = 400, {"code": "BAD_INPUT"}
                except RuntimeError:
                    result = 503, {"code": "NOT_READY"}
                else:
                    handed_off = True
                    result = 202, job
            else:
                result = self.render(uid, body, packet)
        except GiftError as exc:
            result = exc.status, {"code": exc.code}
        finally:
            if not handed_off:
                self.server.slot.release()
        # A client may retry as soon as it sees the final response. At that point
        # only an accepted background export may still hold the shared slot.
        if result is None:
            self.wfile.write(b"0\r\n\r\n")
        else:
            self.reply(*result)

    def render(self, uid, body, packet=None):
        conn = self.server.upstream()
        started = False
        saved = None
        try:
            request_render(conn, body, packet)
            with conn.getresponse() as response:
                if response.status != 200:
                    return response.status, response.read(65536)
                if not response.chunked or response.getheader("Content-Type") != "video/mp4":
                    raise ValueError
                key = secrets.token_hex(24)
                if self.server.token:
                    # The verified file outlives this request. The finally block removes partial data.
                    saved = tempfile.NamedTemporaryFile(delete=False)  # noqa: SIM115
                total = 0
                while data := response.read1(65536):
                    total += len(data)
                    if total > MAX_VIDEO:
                        raise ValueError
                    if saved:
                        saved.write(data)
                    if not started:
                        self.send_response(200)
                        self.send_header("Content-Type", "video/mp4")
                        self.send_header("Transfer-Encoding", "chunked")
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Accel-Buffering", "no")
                        self.send_header("Connection", "close")
                        if saved:
                            self.send_header(
                                "X-Download-URL", f"{self.server.public_url}/downloads/{key}.mp4"
                            )
                        self.end_headers()
                        started = True
                    self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
                if not started:
                    raise ValueError
                if saved:
                    saved.close()
                    self.server.downloads.publish(key, Path(saved.name), uid)
                    saved = None
                return None  # The caller sends the terminator after releasing the slot.
        except (OSError, ValueError, http.client.HTTPException):
            if started:
                # Close without a terminator. A partial response must not look complete.
                raise ConnectionAbortedError from None
            return 502, {"code": "NOT_READY"}
        finally:
            conn.close()
            if saved:
                saved.close()
                Path(saved.name).unlink(missing_ok=True)


def main():
    allowed = [int(x) for x in os.getenv("MINIAPP_USERS", "").split(",") if x.strip()]
    token = os.getenv("MINIAPP_BOT_TOKEN", "").strip()
    key = os.getenv("STUDIO_BRIDGE_KEY", "")
    directory = os.getenv("MINIAPP_IMPORTS", "/tmp/telegram-gifts")
    avatars = None
    if token:
        try:
            avatars = Avatars(os.getenv("MINIAPP_AVATARS") or Path(directory) / "avatars")
        except (OSError, sqlite3.Error):
            print("Avatar storage unavailable. Scene backups will embed photos.")
    with Gateway(
        (os.getenv("MINIAPP_BIND", "127.0.0.1"), 8081),
        os.getenv("STUDIO_API", "http://127.0.0.1:8080"),
        os.getenv("STUDIO_GIFTS", ".studio/gifts"),
        token,
        os.getenv("MINIAPP_URL", "").strip(),
        allowed,
        prefix=os.getenv("MINIAPP_PATH", ""),
        index=os.getenv("MINIAPP_GIFT_INDEX"),
        imports=TelegramGifts(token, key, directory) if token and key else None,
        avatars=avatars,
    ) as server:
        print("Mini App ready:", "Telegram" if server.token else "localhost only")
        server.serve_forever()


if __name__ == "__main__":
    main()
