"""Mini App integration tests use a fake local renderer and synthetic Telegram launches."""

import hashlib
import hmac
import http.client
import json
import re
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit

from miniapp.avatars import Avatars
from miniapp.bot import launch, main
from miniapp.server import Gateway, Handler, preview_palette, public_origin, verify_init
from tests.test_avatars import photo

TOKEN = "fixture-only"
SITE = "https://studio.example.org"
SCENE = (Path(__file__).resolve().parents[1] / "docs/examples/gift-actions.scene.json").read_bytes()


def signed(uid=25, age=0, token=TOKEN):
    values = {
        "query_id": "test+launch",
        "user": json.dumps({"id": uid, "first_name": "Аня"}, ensure_ascii=False),
        "auth_date": str(int(time.time()) - age),
        "signature": "fixture",
    }
    check = "\n".join(sorted(f"{key}={value}" for key, value in values.items()))
    key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


@contextmanager
def serve(server):
    with server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(2)


class Renderer(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/readyz":
            self.send_response(getattr(self.server, "status", 200))
            self.end_headers()
            self.wfile.write(getattr(self.server, "features", b'{"ready":true}'))
            return
        self.send_response(getattr(self.server, "catalog_status", 200))
        self.end_headers()
        self.wfile.write(
            getattr(self.server, "catalog", b'{"gifts":[{"asset":"star@1","kind":"regular"}]}')
        )

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.authorization = self.headers.get("Authorization")
        if body == b"invalid":
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"code":"BAD_INPUT"}')
            return
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        self.wfile.write(b"4\r\nftyp\r\n")
        if body == b"pause":
            self.server.proceed.wait(3)
        if body != b"broken":
            self.wfile.write(b"4\r\nmdat\r\n0\r\n\r\n")


class MiniAppTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.api = self.enterContext(serve(ThreadingHTTPServer(("127.0.0.1", 0), Renderer)))
        self.api.proceed = threading.Event()
        self.gateway = self.enterContext(
            serve(
                Gateway(
                    ("127.0.0.1", 0),
                    f"http://127.0.0.1:{self.api.server_port}",
                    self.root,
                    TOKEN,
                    SITE,
                    [25],
                )
            )
        )
        self.addCleanup(self.cleanup_files)

    def cleanup_files(self):
        for cache in (self.gateway.downloads, self.gateway.scene_files):
            for item in cache.items.values():
                item.path.unlink(missing_ok=True)

    def request(self, path, body=None, auth=True, method=None, **headers):
        link = http.client.HTTPConnection("127.0.0.1", self.gateway.server_port, timeout=4)
        self.addCleanup(link.close)
        headers.setdefault("Host", "studio.example.org")
        if auth:
            headers.setdefault("Authorization", "tma " + signed())
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
        link.request(method or ("GET" if body is None else "POST"), path, body, headers)
        response = link.getresponse()
        self.addCleanup(response.close)
        return response

    def test_editor_module_graph_is_public_and_revalidated_on_deploy(self):
        html = self.request("/", auth=False).read()
        self.assertIn(b'<script type="module" src="./app.js">', html)
        pending = {"/app.js"}
        visited = set()
        while pending:
            path = pending.pop()
            visited.add(path)
            response = self.request(path, auth=False)
            self.assertEqual(response.status, 200, path)
            self.assertEqual(response.headers.get_content_type(), "text/javascript", path)
            self.assertEqual(response.getheader("Cache-Control"), "no-cache", path)
            imports = re.findall(r'from\s+["\']\.(\/[\w-]+\.js)["\']', response.read().decode())
            pending.update(set(imports) - visited)
        self.assertTrue(
            {
                "/videos.js",
                "/files.js",
                "/scene-gifts.js",
                "/scene-avatars.js",
                "/timeline.js",
                "/keyboard-timeline.js",
                "/scene-tools.js",
                "/emoji-picker.js",
                "/gift-events.js",
            }
            <= visited
        )
        actions = self.request("/gift-actions.json", auth=False)
        self.assertEqual(actions.status, 200)
        self.assertEqual(actions.getheader("Cache-Control"), "no-cache")
        self.assertEqual(actions.headers.get_content_type(), "application/json")
        self.assertEqual(json.loads(actions.read())["transfer"]["kind"], "collectible")
        emoji = self.request("/emoji.json", auth=False)
        self.assertEqual(emoji.status, 200)
        self.assertEqual(emoji.getheader("Cache-Control"), "no-cache")
        self.assertEqual(emoji.headers.get_content_type(), "application/json")
        self.assertIn("👩‍💻", " ".join(json.loads(emoji.read())["people_body"]).split())
        self.assertEqual(self.request("/server.py", auth=False).status, 401)

    def test_live_keyboard_probe_needs_auth_and_an_available_renderer(self):
        path = "/app/features"
        self.assertEqual(self.request(path, auth=False).status, 401)
        self.assertEqual(
            json.loads(self.request(path).read()), {"liveKeyboard": False, "renderer": "ready"}
        )
        self.api.features = b'{"ready":true,"liveKeyboard":true,"busy":true}'
        self.assertEqual(json.loads(self.request(path).read()), {"liveKeyboard": True, "renderer": "busy"})
        self.api.status = 503
        self.api.features = b'{"ready":false}'
        self.assertEqual(
            json.loads(self.request(path).read()), {"liveKeyboard": False, "renderer": "warming"}
        )
        self.api.status = 200
        self.api.features = b"unavailable"
        self.assertEqual(
            json.loads(self.request(path).read()), {"liveKeyboard": False, "renderer": "offline"}
        )

    def test_live_import_requires_a_signed_launch_and_only_accepts_a_reference(self):
        from unittest.mock import Mock

        imports = self.gateway.imports = Mock()
        imports.query.return_value = [{"id": "123", "stars": 15, "title": "Test"}]
        path = "/app/telegram-gifts"
        self.assertEqual(self.request(path, auth=False).status, 401)
        self.assertEqual(self.request(path, b'{"reference":"123"}', auth=False).status, 401)
        self.assertEqual(self.request("/internal/render", b"{}").status, 404)
        for payload in (b'{"reference":123}', b'{"reference":"123","manifest":{}}', b"[]", b"null"):
            self.assertEqual(self.request(path, payload).status, 400)
        imports.query.assert_not_called()
        self.assertEqual(json.loads(self.request(path).read())["gifts"][0]["id"], "123")
        imports.query.assert_called_once_with("25")
        imports.query.return_value = {
            "manifest": {
                "type": "regular",
                "title": "Test",
                "stars": 15,
                "provenance": "telegram-bot-api-readonly",
            },
            "animation": "private",
        }
        response = self.request(path, b'{"reference":"123"}')
        self.assertEqual(response.status, 200)
        entry = json.loads(response.read())
        self.assertNotIn("animation", entry)
        self.assertTrue(entry["asset"].startswith("tg-"))
        imports.query.assert_called_with("25", "123")
        imports.preview.return_value = b'{"layers":[]}'
        self.assertEqual(self.request("/app/gifts/" + entry["asset"]).read(), imports.preview.return_value)
        imports.preview.assert_called_once_with("25", entry["asset"], "animation")

    def test_cached_base_catalog_survives_restart_without_caching_user_data(self):
        path = "/app/catalog"
        self.api.catalog_status = 503
        self.assertEqual(self.request(path).status, 502)
        self.api.catalog_status = 200
        gifts = self.gateway.gifts()
        gifts[0]["title"] = "private name"
        gifts.append({"asset": "private@1", "kind": "regular"})
        self.api.catalog_status = 503
        with patch("time.monotonic", return_value=time.monotonic() + 6):
            data = json.loads(self.request(path).read())
            self.assertEqual(data["gifts"], [{"asset": "star@1", "kind": "regular"}])
        self.api.catalog_status = 200
        self.api.catalog = b'{"gifts":[]}'
        with patch("time.monotonic", return_value=time.monotonic() + 12):
            self.assertEqual(json.loads(self.request(path).read())["gifts"], [])

    def test_server_prefix_and_catalog_work_without_a_renderer(self):
        index = self.root / "catalog.json"
        index.write_text(
            json.dumps({"purpose": "private-demo", "gifts": [{"asset": "star@1", "kind": "regular"}]})
        )
        self.gateway = self.enterContext(
            serve(
                Gateway(
                    ("127.0.0.1", 0),
                    f"http://127.0.0.1:{self.api.server_port}",
                    self.root,
                    TOKEN,
                    SITE,
                    [25],
                    prefix="/telegramchat",
                    index=index,
                )
            )
        )
        with patch.object(self.gateway, "upstream", side_effect=AssertionError("Renderer contacted")):
            doc = json.loads(self.request("/app/catalog").read())
            self.assertEqual(doc["gifts"][0]["asset"], "star@1")
            self.assertIn(b'src="./app.js"', self.request("/", auth=False).read())
            file = json.loads(self.request("/app/scene-file", SCENE).read())
            self.assertTrue(file["downloadUrl"].startswith(SITE + "/telegramchat/downloads/"))
        response = self.request("/app/render", b"ok", Origin=SITE)
        self.assertEqual(response.read(), b"ftypmdat")
        self.assertTrue(response.getheader("X-Download-URL").startswith(SITE + "/telegramchat/downloads/"))
        for bad in ("//other", "/..", "/a?b", "/a#b", "/a/b"):
            with self.assertRaises(ValueError):
                Gateway(("127.0.0.1", 0), "http://localhost", self.root, TOKEN, SITE, prefix=bad)

    def test_signed_launch_age_duplicate_and_wrong_bot(self):
        now = int(time.time())
        self.assertEqual(verify_init(signed(), TOKEN, now), 25)
        for data in (
            signed(token="other"),
            signed(age=3700),
            signed(age=-90),
            signed(uid=True),
            signed().replace("test", "tampered"),
            signed() + "&user=other",
            "x",
            "",
            "a" * 17000,
        ):
            with self.subTest(data=data[:30]), self.assertRaises(ValueError):
                verify_init(data, TOKEN, now)

    def test_config_cannot_silently_fall_back_to_local(self):
        for url in ("http://studio.example.org", SITE + "/anything", "https://a@b", SITE + "?token=1"):
            with self.assertRaises(ValueError):
                public_origin(url)
        for token, url in (("", SITE), (TOKEN, "")):
            with self.assertRaises(ValueError):
                Gateway(("127.0.0.1", 0), "http://localhost", self.root, token, url)

    def test_private_commands_only_and_no_polling_for_an_existing_bot(self):
        msg = {"chat": {"type": "private", "id": 25}, "text": "/start arg"}
        reply = launch(msg, SITE, {25})
        self.assertEqual(reply["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"], SITE)
        self.assertIsNone(launch(msg, SITE, {26}))
        self.assertIsNone(launch(dict(msg, text="anything"), SITE, set()))
        self.assertIsNone(launch(dict(msg, chat={"type": "group"}), SITE, set()))
        with patch.dict(
            "os.environ",
            {
                "MINIAPP_URL": SITE,
                "MINIAPP_PATH": "/telegramchat",
                "MINIAPP_BOT_TOKEN": TOKEN,
                "MINIAPP_USERS": "",
            },
        ):
            with patch("sys.argv", ["bot", "--menu-only"]), patch("miniapp.bot.call") as call:
                main()
                self.assertEqual(call.call_count, 1)
                self.assertEqual(call.call_args.args[1], "setChatMenuButton")
                self.assertEqual(
                    call.call_args.args[2]["menu_button"]["web_app"]["url"], SITE + "/telegramchat/"
                )
            with patch("sys.argv", ["bot"]), patch("miniapp.bot.call", return_value={"url": SITE}) as call:
                with self.assertRaises(SystemExit):
                    main()
                self.assertEqual(call.call_count, 1)

    def test_access_control_and_public_shell(self):
        html = self.request("/", auth=False).read()
        self.assertIn(b"telegram-web-app.js", html)
        self.assertNotIn(TOKEN.encode(), html)
        self.assertEqual(self.request("/app/catalog", auth=False).status, 401)
        self.assertEqual(self.request("/app/render", b"{}", auth=False).status, 401)
        self.assertEqual(self.request("/app/gifts/star@1", auth=False).status, 401)
        self.assertEqual(self.request("/app/catalog", Authorization="tma " + signed(uid=33)).status, 403)
        self.assertEqual(self.request("/app/catalog", Host="localhost").status, 403)
        self.assertEqual(self.request("/app/render", b"{}", Origin="https://other.example").status, 403)
        self.assertEqual(json.loads(self.request("/app/catalog").read())["user"], "25")
        self.assertEqual(self.request("/v1/render", b"{}").status, 404)
        self.assertEqual(self.request("/app/render", b"{}", **{"Content-Type": "text/plain"}).status, 415)

    def test_imported_palette_formats_match_the_native_catalog(self):
        for palette in (
            {"center": 1, "edge": 255, "pattern": 0xABCD},
            {"center_color": 1, "edge_color": 255, "pattern_color": 0xABCD},
            {"center_color": 1, "edge_color": 255, "symbol_color": 0xABCD},
        ):
            self.assertEqual(
                preview_palette(palette),
                {
                    "center": "#000001",
                    "edge": "#0000ff",
                    "pattern": "#00abcd",
                },
            )
        with self.assertRaises(ValueError):
            preview_palette({"center": -1, "edge": 255, "pattern": 0xABCD})

    def test_thumbnails_are_scoped_and_checked(self):
        root = self.root / "star@1"
        root.mkdir()
        (root / "star.json").write_bytes(b"{}")
        (root / "manifest.json").write_text(
            json.dumps({"animation": {"path": "star.json", "sha256": hashlib.sha256(b"{}").hexdigest()}})
        )
        self.assertEqual(self.request("/app/gifts/star@1").read(), b"{}")
        self.assertEqual(self.request("/app/gifts/other@1").status, 404)
        self.assertEqual(self.request("/app/gifts/../manifest.json").status, 404)
        (root / "star.json").write_bytes(b"changed")
        self.assertEqual(self.request("/app/gifts/star@1").status, 502)

    def test_stream_before_completion_and_native_download(self):
        response = self.request("/app/render", b"pause")
        self.assertEqual(response.status, 200)
        self.assertIsNone(self.api.authorization)
        self.assertEqual(response.read(4), b"ftyp")
        path = urlsplit(response.getheader("X-Download-URL")).path
        self.assertEqual(self.request(path, auth=False).status, 404)
        self.assertEqual(self.request("/app/render", b"{}").status, 429)
        self.api.proceed.set()
        self.assertEqual(response.read(), b"mdat")
        video = self.request(path, auth=False)
        self.assertEqual(video.read(), b"ftypmdat")
        self.assertIn("attachment", video.getheader("Content-Disposition"))
        with patch("miniapp.server.time.monotonic", return_value=time.monotonic() + 700):
            self.assertEqual(self.request(path, auth=False).status, 404)

    def test_retries_do_not_race_the_previous_response(self):
        locks_at_reply = []
        reply = Handler.reply

        def observe(handler, *args, **kwargs):
            locks_at_reply.append((handler.server.slot.locked(), handler.server.delivery_slot.locked()))
            return reply(handler, *args, **kwargs)

        with patch.object(Handler, "reply", observe):
            self.assertEqual(self.request("/app/exports", b"{}").status, 400)
            self.assertEqual(self.request("/app/render", b"invalid").status, 400)
            key = Path(self.ready_video()).stem
            with patch("miniapp.server.send_to_chat", return_value="SENT") as send:
                for _ in range(2):
                    body = json.dumps({"key": key}).encode()
                    self.assertEqual(self.request("/app/send-video", body).status, 200)
                send.assert_called_once()
        self.assertEqual(locks_at_reply, [(False, False)] * 4)

    def test_no_download_after_truncated_stream_or_api_error(self):
        invalid = self.request("/app/render", b"invalid")
        self.assertEqual(invalid.status, 400)
        self.assertEqual(json.loads(invalid.read())["code"], "BAD_INPUT")
        response = self.request("/app/render", b"broken")
        with self.assertRaises(http.client.IncompleteRead):
            response.read()
        self.assertFalse(self.gateway.downloads.items)

    def ready_video(self):
        response = self.request("/app/render", b"ok")
        self.assertEqual(response.read(), b"ftypmdat")
        return urlsplit(response.getheader("X-Download-URL")).path

    def test_external_download_head_ranges_and_web_preflight(self):
        path = self.ready_video()
        head = self.request(path, auth=False, method="HEAD")
        self.assertEqual(head.getheader("Content-Length"), "8")
        self.assertEqual(head.getheader("Accept-Ranges"), "bytes")
        self.assertFalse(head.read())
        web = self.request(path, auth=False, method="OPTIONS", Origin="https://web.telegram.org")
        self.assertEqual(web.status, 204)
        self.assertEqual(web.getheader("Access-Control-Allow-Origin"), "https://web.telegram.org")
        self.assertIn("Range", web.getheader("Access-Control-Allow-Headers"))
        for spec, span, expected in (
            ("0-1", "0-1", b"ft"),
            ("2-4", "2-4", b"ypm"),
            ("4-", "4-7", b"mdat"),
            ("-3", "5-7", b"dat"),
            ("6-100", "6-7", b"at"),
        ):
            response = self.request(path, auth=False, Range="bytes=" + spec)
            self.assertEqual(response.status, 206)
            self.assertEqual(response.getheader("Content-Range"), f"bytes {span}/8")
            self.assertEqual(response.getheader("Content-Length"), str(len(expected)))
            self.assertIn("attachment", response.getheader("Content-Disposition"))
            self.assertEqual(response.read(), expected)
        for spec in ("8-", "4-2", "-0"):
            response = self.request(path, auth=False, Range="bytes=" + spec)
            self.assertEqual(response.status, 416)
            self.assertEqual(response.getheader("Content-Range"), "bytes */8")
            self.assertFalse(response.read())
        self.assertEqual(self.request(path, auth=False).read(), b"ftypmdat")

    @patch("miniapp.server.http.client.HTTPSConnection")
    def test_bot_delivery_streams_only_to_verified_owner_on_request(self, connection):
        path = self.ready_video()
        key = Path(path).stem
        route = "/app/send-video"
        body = json.dumps({"key": key}).encode()
        self.gateway.allowed.add(26)
        self.assertEqual(self.request(route, body, auth=False).status, 401)
        self.assertEqual(self.request(route, body, Authorization="tma " + signed(uid=26)).status, 404)
        self.assertEqual(self.request(route, json.dumps({"key": key, "chat_id": 26}).encode()).status, 400)
        with patch("miniapp.server.MAX_DOCUMENT", 7):
            self.assertEqual(self.request(route, body).status, 413)
        with self.gateway.delivery_slot:
            self.assertEqual(self.request(route, body).status, 429)
        connection.assert_not_called()
        bot = connection.return_value
        response = bot.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = b'{"ok":true}'
        self.assertEqual(self.request(route, body).status, 200)
        self.assertEqual(self.request(route, body).status, 200)
        connection.assert_called_once_with("api.telegram.org", timeout=90)
        bot.putrequest.assert_called_once_with("POST", f"/bot{TOKEN}/sendVideo")
        headers = dict(call.args for call in bot.putheader.call_args_list)
        data = bot.endheaders.call_args.args[0] + b"".join(call.args[0] for call in bot.send.call_args_list)
        self.assertEqual(int(headers["Content-Length"]), len(data))
        self.assertIn(b'name="chat_id"\r\n\r\n25\r\n', data)
        self.assertIn(b'name="supports_streaming"\r\n\r\ntrue\r\n', data)
        self.assertNotIn(b'name="document"', data)
        self.assertIn(
            b'name="video"; filename="chat.mp4"\r\nContent-Type: video/mp4\r\n\r\nftypmdat\r\n', data
        )
        self.assertEqual(self.request(path, auth=False).read(), b"ftypmdat")

    @patch("miniapp.server.send_to_chat", return_value="DELIVERY_FAILED")
    def test_delivery_retry_and_expiration(self, send):
        path = self.ready_video()
        body = json.dumps({"key": Path(path).stem}).encode()
        first = self.request("/app/send-video", body)
        self.assertEqual(first.status, 502)
        self.assertEqual(json.loads(first.read())["code"], "DELIVERY_FAILED")
        send.return_value = "SENT"
        self.assertEqual(self.request("/app/send-video", body).status, 200)
        with patch("miniapp.server.time.monotonic", return_value=time.monotonic() + 700):
            self.assertEqual(self.request("/app/send-video", body).status, 404)
        self.assertEqual(send.call_count, 2)

    def scene_path(self, data=SCENE):
        response = self.request("/app/scene-file", data, Origin=SITE)
        self.assertEqual(response.status, 201)
        file = json.loads(response.read())
        self.assertEqual(file["bytes"], len(data))
        self.assertEqual(file["expiresIn"], 600)
        self.assertRegex(file["downloadUrl"], re.escape(SITE) + r"/downloads/[a-f0-9]{48}\.json$")
        return urlsplit(file["downloadUrl"]).path

    def test_avatar_endpoint_requires_telegram_owner_and_never_uses_public_downloads(self):
        path = "/app/avatars"
        photos = {"photos": [photo()]}
        body = json.dumps(photos)
        self.assertEqual(self.request(path, body).status, 404)
        self.gateway.avatars = Avatars(self.root / "private")
        self.assertTrue(json.loads(self.request("/app/catalog").read())["avatarCodes"])
        self.assertEqual(self.request(path, body, auth=False).status, 401)
        self.assertEqual(self.request(path, body, Origin="https://else.invalid").status, 403)
        self.assertEqual(self.request(path, body, Authorization="tma " + signed(26)).status, 403)
        self.assertEqual(self.request(path, body, **{"Content-Type": "text/plain"}).status, 415)
        self.assertEqual(self.request(path, '{"photos":[],"photos":[]}').status, 400)
        self.assertEqual(self.request(path, '{"codes":["hello"]}').status, 400)
        created = self.request(path, body)
        self.assertEqual(created.status, 200)
        self.assertEqual(created.getheader("Cache-Control"), "no-store")
        codes = created.read()
        ref = json.loads(codes)["codes"][0]
        self.assertNotIn(b"base64", codes)
        self.gateway.allowed.add(26)
        other = self.request(path, codes, Authorization="tma " + signed(26))
        self.assertEqual(other.status, 404)
        self.assertEqual(json.loads(other.read()), {"code": "AVATAR_MISSING"})
        self.assertEqual(self.request(path + "/" + ref, auth=False).status, 401)
        self.assertEqual(self.request(path + "/" + ref).status, 404)
        self.assertEqual(self.request("/downloads/" + ref + ".jpg", auth=False).status, 401)
        restored = self.request(path, codes)
        self.assertEqual(restored.status, 200)
        self.assertEqual(restored.getheader("Cache-Control"), "no-store")
        self.assertEqual(json.loads(restored.read()), photos)
        self.assertFalse(self.gateway.downloads.items)
        self.assertFalse(self.gateway.scene_files.items)
        scene = json.loads(SCENE)
        scene["participants"][0]["avatar"] = ref
        scene["events"][1]["asset"] = "https://t.me/nft/DiamondRing-1"
        raw = json.dumps(scene).encode()
        receipt = self.request("/app/scene-file", raw)
        self.assertEqual(receipt.status, 201)
        route = urlsplit(json.loads(receipt.read())["downloadUrl"]).path
        self.assertEqual(self.request(route, auth=False).read(), raw)

    def test_signed_json_backup_retains_original_bytes_even_while_rendering(self):
        with (
            self.gateway.slot,
            patch.object(self.gateway, "upstream", side_effect=AssertionError("Renderer contacted")),
        ):
            path = self.scene_path()
        self.assertFalse(self.gateway.downloads.items)
        self.assertEqual(self.gateway.exports.recent("25"), [])
        self.assertEqual(self.request(path, auth=False, method="OPTIONS").status, 204)
        head = self.request(path, auth=False, method="HEAD")
        self.assertEqual(head.status, 200)
        self.assertEqual(head.read(), b"")
        self.assertEqual(int(head.getheader("Content-Length")), len(SCENE))
        self.assertEqual(head.getheader("Content-Type"), "application/json")
        self.assertEqual(head.getheader("Content-Disposition"), 'attachment; filename="chat.scene.json"')
        self.assertEqual(head.getheader("Cache-Control"), "private, no-store")
        self.assertEqual(head.getheader("Access-Control-Allow-Origin"), "https://web.telegram.org")
        self.assertEqual(head.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(self.request(path, auth=False).read(), SCENE)
        part = self.request(path, auth=False, Range="bytes=0-127")
        self.assertEqual(part.status, 206)
        self.assertEqual(part.read(), SCENE[:128])
        self.assertEqual(self.request(path.replace(".json", ".mp4"), auth=False).status, 404)

    @patch("miniapp.server.http.client.HTTPSConnection")
    def test_scene_sent_as_json_once_only_to_its_verified_owner(self, connection):
        path = self.scene_path()
        route = "/app/send-scene"
        key = Path(path).stem
        body = json.dumps({"key": key}).encode()
        self.gateway.allowed.add(26)
        self.assertEqual(self.request(route, body, auth=False).status, 401)
        self.assertEqual(self.request(route, body, Authorization="tma " + signed(uid=26)).status, 404)
        self.assertEqual(self.request(route, json.dumps({"key": key, "chat_id": 26}).encode()).status, 400)
        self.assertEqual(self.request("/app/send-video", body).status, 404)
        with self.gateway.delivery_slot:
            self.assertEqual(self.request(route, body).status, 429)
        connection.assert_not_called()
        bot = connection.return_value
        response = bot.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = b'{"ok":true}'
        for _ in range(2):
            self.assertEqual(json.loads(self.request(route, body).read()), {"ok": True})
        connection.assert_called_once_with("api.telegram.org", timeout=90)
        bot.putrequest.assert_called_once_with("POST", f"/bot{TOKEN}/sendDocument")
        headers = dict(call.args for call in bot.putheader.call_args_list)
        data = bot.endheaders.call_args.args[0] + b"".join(call.args[0] for call in bot.send.call_args_list)
        self.assertEqual(int(headers["Content-Length"]), len(data))
        self.assertIn(b'name="chat_id"\r\n\r\n25\r\n', data)
        self.assertNotIn(b'name="supports_streaming"', data)
        self.assertIn(
            b'name="document"; filename="chat.scene.json"\r\nContent-Type: application/json\r\n\r\n'
            + SCENE
            + b"\r\n",
            data,
        )
        self.assertEqual(self.request(path, auth=False).read(), SCENE)

    def test_scene_backup_rejects_bad_launch_bad_payload_and_disallowed_origin(self):
        route = "/app/scene-file"
        self.assertEqual(self.request(route, SCENE, auth=False).status, 401)
        self.assertEqual(self.request(route, SCENE, Origin="https://elsewhere.example").status, 403)
        self.assertEqual(self.request(route, SCENE, Authorization="tma " + signed(age=3700)).status, 401)
        self.assertEqual(self.request(route, SCENE, Authorization="tma " + signed(uid=27)).status, 403)
        self.assertEqual(self.request(route, SCENE, **{"Content-Type": "text/plain"}).status, 415)
        for data in (
            b"null",
            b"[]",
            b"not-json",
            b'{"schema":"scene.v1"}',
            SCENE.replace(b"private-demo", b"public-demo"),
            SCENE.replace(b"scene.v1", b"scene.v2"),
            b'{"id":"other",' + SCENE.lstrip()[1:],
            b"\xff" + SCENE,
        ):
            self.assertEqual(self.request(route, data).status, 400)
        self.assertFalse(self.gateway.scene_files.items)
        with patch("miniapp.server.MAX_SCENE", len(SCENE) - 1):
            self.assertEqual(self.request(route, SCENE).status, 413)
        with patch("miniapp.server.tempfile.NamedTemporaryFile", side_effect=OSError):
            self.assertEqual(self.request(route, SCENE).status, 503)

    @patch("miniapp.server.send_to_chat", return_value="BOT_CHAT_UNAVAILABLE")
    def test_json_delivery_retries_expiry_and_cache_are_independent_of_mp4(self, send):
        video = self.ready_video()
        with patch.object(self.gateway.scene_files, "limit", len(SCENE)):
            old = self.scene_path()
            path = self.scene_path()
        self.assertEqual(self.request(old, auth=False).status, 404)
        self.assertEqual(self.request(video, auth=False).read(), b"ftypmdat")
        route = "/app/send-scene"
        self.assertEqual(self.request(route, json.dumps({"key": Path(video).stem}).encode()).status, 404)
        body = json.dumps({"key": Path(path).stem}).encode()
        self.assertEqual(json.loads(self.request(route, body).read())["code"], "BOT_CHAT_UNAVAILABLE")
        send.return_value = "SENT"
        self.assertEqual(self.request(route, body).status, 200)
        disk = self.gateway.scene_files.items[Path(path).stem].path
        with patch("miniapp.server.time.monotonic", return_value=time.monotonic() + 601):
            self.assertEqual(self.request(path, auth=False).status, 404)
            self.assertEqual(self.request(route, body).status, 404)
        self.assertFalse(disk.exists())
        self.assertEqual(send.call_count, 2)

    def test_local_mode_needs_localhost_and_writes_no_video(self):
        self.gateway = self.enterContext(
            serve(
                Gateway(
                    ("127.0.0.1", 0),
                    f"http://127.0.0.1:{self.api.server_port}",
                    self.root,
                )
            )
        )
        self.assertEqual(self.request("/app/catalog", auth=False).status, 403)
        headers = {"Host": "127.0.0.1:8081", "auth": False}
        self.assertNotIn(b"telegram-web-app.js", self.request("/", **headers).read())
        self.assertEqual(self.request("/app/scene-file", SCENE, **headers).status, 404)
        self.assertEqual(self.request("/app/send-scene", b"{}", **headers).status, 404)
        self.assertFalse(self.gateway.scene_files.items)
        self.assertEqual(json.loads(self.request("/app/catalog", **headers).read())["user"], "local")
        response = self.request("/app/render", b"ok", **headers)
        self.assertEqual(response.read(), b"ftypmdat")
        self.assertIsNone(response.getheader("X-Download-URL"))
        self.assertFalse(self.gateway.downloads.items)
