"""Mini App backend. Only this service is intended to sit behind HTTPS."""

import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from miniapp.telegram_gifts import GiftError, TelegramGifts
from miniapp.telegram_gifts import item as gift_item
from studio.gift_transport import GIFT_REF, INTERNAL_PATH, SIGNATURE

STATIC = Path(__file__).parent / "static"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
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
DOWNLOAD = re.compile(r"/downloads/([a-f0-9]{48})\.mp4")
MAX_VIDEO = int(os.getenv("MINIAPP_VIDEO_MIB", "96")) * 1024 * 1024
MAX_SAVED = int(os.getenv("MINIAPP_CACHE_MIB", "240")) * 1024 * 1024
if not 0 < MAX_VIDEO <= MAX_SAVED:
    raise ValueError("Invalid video and download cache limits")
MAX_AGE = 3600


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
    match = re.fullmatch(r"https://t\.me/nft/[a-zA-Z0-9_-]{1,96}-([1-9][0-9]{0,12})", link)
    if match:
        gift["edition"] = int(match[1])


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


class Downloads:
    """Short-lived capability URLs for Telegram's native download dialog."""

    def __init__(self):
        self.items = {}
        self.lock = threading.Lock()

    def reap(self):
        with self.lock:
            for key, (deadline, path) in list(self.items.items()):
                if deadline < time.monotonic():
                    path.unlink(missing_ok=True)
                    del self.items[key]

    def publish(self, key, path):
        with self.lock:
            while (
                len(self.items) >= 8
                or sum(p.stat().st_size for _, p in self.items.values()) + path.stat().st_size > MAX_SAVED
            ):
                _, old = self.items.pop(next(iter(self.items)))
                old.unlink(missing_ok=True)
            self.items[key] = (time.monotonic() + 600, path)

    def open(self, key):
        self.reap()
        with self.lock:
            if key in self.items:
                return self.items[key][1].open("rb")
        return None


class Gateway(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self, address, api, catalog, token="", url="", allowed=(), prefix="", index=None, imports=None
    ):
        if bool(token) != bool(url) or (allowed and not token):
            raise ValueError("Set both MINIAPP_URL and MINIAPP_BOT_TOKEN for Telegram mode")
        self.origin = public_origin(url) if url else ""
        self.public_url = self.origin + public_prefix(prefix)
        self.index = None
        if index:
            snapshot = json.loads(Path(index).read_bytes())
            if snapshot.get("purpose") != "private-demo" or not isinstance(snapshot.get("gifts"), list):
                raise ValueError("Invalid private catalog snapshot")
            self.index = snapshot["gifts"]
        self.token, self.allowed = token, set(allowed)
        self.imports = imports if token else None
        self.catalog = Path(catalog)
        self.api = urlsplit(api)
        if self.api.scheme != "http" or not self.api.hostname or self.api.path not in ("", "/"):
            raise ValueError("STUDIO_API must point to the internal HTTP renderer")
        self.downloads = Downloads()
        self.slot = threading.Lock()
        super().__init__(address, Handler)

    def service_actions(self):
        self.downloads.reap()

    def upstream(self):
        return http.client.HTTPConnection(self.api.hostname, self.api.port or 80, timeout=300)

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
        conn = self.upstream()
        try:
            conn.request("GET", "/v1/gifts")
            with conn.getresponse() as response:
                if response.status != 200:
                    raise OSError
                return json.loads(response.read(2**20))["gifts"]
        finally:
            conn.close()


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

    def download(self, key):
        stream = self.server.downloads.open(key)
        if not stream:
            return self.reply(404, {"code": "EXPIRED"})
        with stream:
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(os.fstat(stream.fileno()).st_size))
            self.send_header("Content-Disposition", 'attachment; filename="chat.mp4"')
            self.send_header("Access-Control-Allow-Origin", "https://web.telegram.org")
            self.send_header("Cache-Control", "private, no-store")
            self.end_headers()
            if self.command == "GET":
                while chunk := stream.read(65536):
                    self.wfile.write(chunk)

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
                "no-cache" if path in ("/", "/app.js", "/style.css") else "public, max-age=86400",
            )
        match = DOWNLOAD.fullmatch(path)
        if match:
            return self.download(match[1])
        uid = self.user()
        if not uid:
            return
        try:
            imports = self.server.imports
            if path == "/app/telegram-gifts" and imports:
                return self.reply(200, {"gifts": imports.query(uid)})
            if path == "/app/catalog":
                gifts = self.server.gifts()
                for item in gifts:
                    if item["kind"] == "collectible":
                        collectible_details(item, self.server.manifest(item["asset"]))
                if imports:
                    gifts.extend(imported_item(bundle) for bundle in imports.catalog(uid))
                return self.reply(200, {"user": uid, "gifts": gifts, "telegramGifts": bool(imports)})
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
        if self.path != "/app/render" and not importing:
            return self.reply(404, {"code": "NOT_FOUND"})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"code": "CONTENT_TYPE"})
        lengths = self.headers.get_all("Content-Length", [])
        if (
            "Transfer-Encoding" in self.headers
            or len(lengths) != 1
            or not re.fullmatch(r"[0-9]{1,7}", lengths[0])
            or not 0 < int(lengths[0]) <= 1048576
        ):
            return self.reply(413, {"code": "BODY_LIMIT"})
        body = self.rfile.read(int(lengths[0]))
        if len(body) != int(lengths[0]):
            return self.reply(400, {"code": "BAD_INPUT"})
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
        try:
            self.render(body, imports.packet(uid, body) if imports else None)
        except GiftError as exc:
            self.reply(exc.status, {"code": exc.code})
        finally:
            self.server.slot.release()

    def render(self, body, packet=None):
        conn = self.server.upstream()
        started = False
        saved = None
        try:
            headers = {"Content-Type": "application/json"}
            if packet:
                body, headers[SIGNATURE] = packet
            conn.request("POST", INTERNAL_PATH if packet else "/v1/render", body, headers)
            with conn.getresponse() as response:
                if response.status != 200:
                    return self.reply(response.status, response.read(65536))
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
                    self.server.downloads.publish(key, Path(saved.name))
                    saved = None
                # A truncated upstream response must never appear to be a complete video.
                self.wfile.write(b"0\r\n\r\n")
        except (OSError, ValueError, http.client.HTTPException):
            if not started:
                self.reply(502, {"code": "NOT_READY"})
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
    ) as server:
        print("Mini App ready:", "Telegram" if server.token else "localhost only")
        server.serve_forever()


if __name__ == "__main__":
    main()
