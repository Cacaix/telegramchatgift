"""Read-only Telegram Bot API 10.4+ visual assets, native V8.1 recording output.

Never sends messages or gifts, reads updates, handles payments, or preserves raw
API results, file IDs, token-bearing URLs, ownership or publisher data.
The transport is injectable for offline tests; injected transports can only
produce explicitly synthetic test fixtures, not official provenance.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import shutil
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .media import MAX_BYTES, ImportFailure, decode_lottie, require
from .model import safe_text, rgb, SLUG

ROOT = "https://api.telegram.org"
TOKEN_ENV = "TELEGRAM_BOT_TOKEN"
TOKEN = re.compile(r"[0-9]{5,15}:[A-Za-z0-9_-]{20,128}", re.ASCII)
OPAQUE_ID = re.compile(r"[A-Za-z0-9_-]{1,2048}", re.ASCII)
GIFT_ID = re.compile(r"[A-Za-z0-9_-]{1,128}", re.ASCII)
PATH_COMPONENT = re.compile(r"[A-Za-z0-9_.-]{1,160}", re.ASCII)
API_METHODS = frozenset({"getAvailableGifts", "getUniqueGift", "getFile"})
MAX_API_JSON = 2 * 1024 * 1024
MAX_CATALOG = 2000
LABEL = "STAGED DEMO — NOT AN ACTUAL TRANSACTION"
PROVENANCE = "telegram-bot-api-readonly"
FIXTURE_PROVENANCE = "synthetic-fixture"
SAFE_HTTP_CODES = frozenset({400, 401, 403, 404, 408, 429, 500, 502, 503, 504})
RIGHTS_CAVEAT = "Private technical staging only. No commercial reuse rights claimed; no actual gift transfer, purchase, or ownership."

def _mapping(x: Any, code: str) -> dict[str, Any]:
    require(type(x) is dict, code)
    return x

def _identifier(x: Any, regex: re.Pattern[str], code: str) -> str:
    require(type(x) is str and bool(regex.fullmatch(x)), code)
    return x

def _size(x: Any) -> int | None:
    if x is None:
        return None
    require(type(x) is int and 0 < x <= MAX_BYTES, "asset_size_limit")
    return x

def _json(raw: bytes) -> dict[str, Any]:
    def pairs(xs):
        result = {}
        for k, v in xs:
            require(k not in result, "duplicate_api_json_key")
            result[k] = v
        return result
    def constant(_):
        raise ImportFailure("invalid_api_json")
    require(type(raw) is bytes and 0 < len(raw) <= MAX_API_JSON, "api_response_size_limit")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant)
    except ImportFailure:
        raise
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        raise ImportFailure("invalid_api_json") from None
    return _mapping(value, "invalid_api_envelope")

def file_path(value: Any) -> str:
    # Hosted Bot API returns relative paths; absolute local Bot API paths,
    # URL schemes, queries, percent encodings, backslashes and traversal are denied.
    require(type(value) is str and 0 < len(value) <= 512, "unsafe_bot_file_path")
    components = value.split("/")
    require(1 <= len(components) <= 8 and all(
        c not in (".", "..") and bool(PATH_COMPONENT.fullmatch(c)) for c in components
    ), "unsafe_bot_file_path")
    return "/".join(components)

def _url_ok(url: str, method: str) -> bool:
    try:
        parts = urllib.parse.urlsplit(url)
    except (ValueError,TypeError):
        return False
    if not (parts.scheme == "https" and parts.netloc == "api.telegram.org" and not parts.query and not parts.fragment):
        return False
    if method == "POST":
        m = re.fullmatch(r"/bot([^/]+)/([A-Za-z]+)", parts.path)
        return bool(m and TOKEN.fullmatch(m[1]) and m[2] in API_METHODS)
    if method == "GET":
        m = re.fullmatch(r"/file/bot([^/]+)/(.+)", parts.path)
        if not (m and TOKEN.fullmatch(m[1])):
            return False
        try:
            return file_path(m[2]) == m[2]
        except ImportFailure:
            return False
    return False

class Transport(Protocol):
    def request(self, method: str, url: str, body: bytes | None, limit: int) -> bytes: ...

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ImportFailure("bot_api_redirect_denied")

class HTTPSBotTransport:
    """Fixed HTTPS origin, verified TLS, bounded responses, no redirect or URL errors."""
    def __init__(self, timeout: float = 25.0):
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl.create_default_context()), _NoRedirect()
        )
        self.timeout = timeout
    def request(self, method: str, url: str, body: bytes | None, limit: int) -> bytes:
        require(_url_ok(url, method), "unsafe_bot_api_request")
        require(type(limit) is int and 0 < limit <= max(MAX_BYTES, MAX_API_JSON), "invalid_request_limit")
        headers = {"Accept-Encoding": "identity", "User-Agent": "staged-gift-visual-importer/0.2"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            request = urllib.request.Request(url, data=body, headers=headers, method=method)
            with self._opener.open(request, timeout=self.timeout) as response:
                require(response.geturl() == url and response.status == 200, "bot_api_unexpected_response")
                content_length = response.headers.get("Content-Length")
                if content_length is not None:
                    require(bool(re.fullmatch(r"[0-9]{1,10}", content_length)), "bot_api_invalid_content_length")
                    require(0 < int(content_length) <= limit, "bot_api_response_size_limit")
                raw = response.read(limit + 1)
                require(0 < len(raw) <= limit, "bot_api_response_size_limit")
                if content_length is not None:
                    require(len(raw) == int(content_length), "bot_api_response_size_mismatch")
                return raw
        except ImportFailure:
            raise
        except urllib.error.HTTPError as error:
            # HTTPError's URL, reason and body may expose the secret. Never show them.
            status = error.code
            try:
                error.close()
            except Exception:
                pass
            raise ImportFailure("bot_api_http_" + str(status) if status in SAFE_HTTP_CODES else "bot_api_http_error") from None
        except Exception:
            raise ImportFailure("bot_api_network_error") from None

@dataclass(frozen=True)
class StickerRef:
    file_id: str = field(repr=False)
    file_unique_id: str = field(repr=False)
    size: int | None
    width: int
    height: int

def sticker_ref(data: Any) -> StickerRef:
    val = _mapping(data, "invalid_bot_sticker")
    require(val.get("is_animated") is True and val.get("is_video") is False,
            "unsupported_bot_sticker_format_for_native_lottie")
    # Typed dimensions are cross-checked against decompressed Lottie.
    width, height = val.get("width"), val.get("height")
    require(type(width) is int and type(height) is int and 1 <= width <= 2048 and 1 <= height <= 2048,
            "invalid_bot_sticker_dimensions")
    return StickerRef(
        _identifier(val.get("file_id"), OPAQUE_ID, "invalid_bot_file_id"),
        _identifier(val.get("file_unique_id"), OPAQUE_ID, "invalid_bot_file_unique_id"),
        _size(val.get("file_size")), width, height
    )

# This Telegram Rocket revision has one After Effects expression on a static trim
# path. Android uses its exported static value. Never forward or run the expression.
ROCKET_TGS_SHA256 = "8e29fb5e76c1e4b5932697911bafa38984cba84ec82a97209b230e404f631353"

def _static_rocket(raw: bytes) -> bytes:
    require(hashlib.sha256(raw).hexdigest() == ROCKET_TGS_SHA256, "unsupported_rocket_revision")
    document = json.loads(gzip.decompress(raw))
    end = document["assets"][0]["layers"][11]["shapes"][0]["it"][1]["e"]
    require(end["a"] == 0 and end["k"] == 76 and isinstance(end["x"], str), "invalid_rocket_fallback")
    del end["x"]
    return gzip.compress(json.dumps(document, separators=(",", ":"), ensure_ascii=False).encode(), mtime=0)


@dataclass(frozen=True)
class NativeAsset:
    tgs: bytes = field(repr=False)
    lottie: bytes = field(repr=False)
    info: dict[str, Any]
    original_tgs_sha256: str | None = None
    def manifest(self, role: str) -> dict[str, Any]:
        stem = "animation" if role == "animation" else "pattern"
        raw_hash = hashlib.sha256(self.tgs).hexdigest()
        return {
            "path": stem + ".json", "format": "lottie",
            "sha256": hashlib.sha256(self.lottie).hexdigest(), "size": len(self.lottie),
            "catalog_asset_sha256": raw_hash, "catalog_asset_size": len(self.tgs),
            "catalog_asset_url": "https://core.telegram.org/bots/api#getfile",
            "source_tgs": {"path": stem + ".tgs", "sha256": raw_hash, "size": len(self.tgs)},
            "timeline": self.info,
            **({"original_tgs_sha256": self.original_tgs_sha256, "transform": "static-trim-end"}
               if self.original_tgs_sha256 else {}),
        }

class BotGiftClient:
    """Visual-only API facade. No generic public API request method."""
    def __init__(self, token: str, *, private_demo_only: bool, transport: Transport | None = None):
        require(private_demo_only is True, "private_demo_attestation_required")
        require(type(token) is str and bool(TOKEN.fullmatch(token)), "missing_or_invalid_bot_token")
        self.__token = token
        self._transport = HTTPSBotTransport() if transport is None else transport
        self.test_only = transport is not None
        self._provenance = FIXTURE_PROVENANCE if self.test_only else PROVENANCE
    def __repr__(self):
        return "BotGiftClient(<redacted>, private_demo_only=True)"
    def _request(self, method: str, url: str, body: bytes | None, limit: int) -> bytes:
        require(_url_ok(url, method), "unsafe_bot_api_request")
        try:
            raw = self._transport.request(method, url, body, limit)
        except ImportFailure as exc:
            # Even a custom test transport must not forward exception text.
            code = exc.code
            allowed = {"bot_api_redirect_denied", "bot_api_unexpected_response", "bot_api_invalid_content_length",
                       "bot_api_response_size_limit", "bot_api_response_size_mismatch", "bot_api_network_error",
                       "bot_api_http_error", "unsafe_bot_api_request", "invalid_request_limit"}
            if not isinstance(code,str) or (code not in allowed and code not in {"bot_api_http_" + str(x) for x in SAFE_HTTP_CODES}):
                code = "bot_api_transport_error"
            raise ImportFailure(code) from None
        except Exception:
            raise ImportFailure("bot_api_transport_error") from None
        require(type(raw) is bytes and 0 < len(raw) <= limit, "bot_api_response_size_limit")
        # No serialized token should ever pass into persistent visual content.
        require(self.__token.encode() not in raw, "bot_api_secret_in_response")
        return raw
    def _call(self, name: str, params: dict[str, str]) -> Any:
        require(name in API_METHODS, "bot_api_method_denied")
        expected = {"getAvailableGifts": set(), "getUniqueGift": {"name"}, "getFile": {"file_id"}}
        require(type(params) is dict and set(params) == expected[name], "bot_api_params_denied")
        body = json.dumps(params, separators=(",", ":"), ensure_ascii=True).encode()
        raw = self._request("POST", ROOT + "/bot" + self.__token + "/" + name, body, MAX_API_JSON)
        envelope = _json(raw)
        if envelope.get("ok") is not True:
            status = envelope.get("error_code")
            raise ImportFailure("bot_api_error_" + str(status) if type(status) is int and status in SAFE_HTTP_CODES else "bot_api_error")
        require("result" in envelope, "invalid_api_envelope")
        return envelope["result"]
    def _safe_name(self, value: Any) -> str:
        value = safe_text(value)
        require(not TOKEN.search(value) and self.__token not in value, "secret_in_visual_metadata")
        return value
    def _download(self, ref: StickerRef, *, static_fallback: bool = False) -> NativeAsset:
        info = _mapping(self._call("getFile", {"file_id": ref.file_id}), "invalid_bot_file")
        # file_unique_id is stable across bot sessions, while file_id can be refreshed.
        require(info.get("file_unique_id") == ref.file_unique_id, "bot_file_identity_mismatch")
        _identifier(info.get("file_id"), OPAQUE_ID, "invalid_bot_file_id")
        declared = _size(info.get("file_size"))
        if ref.size is not None and declared is not None:
            require(ref.size == declared, "bot_file_size_mismatch")
        size = declared if declared is not None else ref.size
        path = file_path(info.get("file_path"))
        raw = self._request("GET", ROOT + "/file/bot" + self.__token + "/" + path, None, MAX_BYTES)
        if size is not None:
            require(len(raw) == size, "bot_file_size_mismatch")
        original = None
        if static_fallback and hashlib.sha256(raw).hexdigest() == ROCKET_TGS_SHA256:
            original = ROCKET_TGS_SHA256
            raw = _static_rocket(raw)
        lottie, timeline = decode_lottie(raw)
        require(self.__token.encode() not in lottie and not TOKEN.search(lottie.decode("utf-8")), "secret_in_visual_asset")
        require((timeline["width"], timeline["height"]) == (ref.width, ref.height), "bot_sticker_dimension_mismatch")
        return NativeAsset(raw, lottie, timeline, original)
    def _common(self, kind: str, title: str, methods: list[str]) -> dict[str, Any]:
        evidence = {
            "source": "official Telegram Bot API read-only" if not self.test_only else "synthetic offline Bot API response fixture",
            "methods": methods, "official_docs": "https://core.telegram.org/bots/api",
            "live_api": not self.test_only, "live_authenticated_api_used": not self.test_only, "asset_hashes_verified": True,
            "rights_caveat": RIGHTS_CAVEAT
        }
        m = {"schema": 1, "type": kind, "title": title, "provenance": self._provenance,
             "demo_only": True, "display_label": LABEL, "private_demo_only": True,
             "commercial_rights_claimed": False, "source_evidence": evidence}
        if self.test_only:
            m["test_only"] = True
        return m
    def available(self) -> list[dict[str, Any]]:
        """Return selection fields only. Telegram file identifiers stay in the importer."""
        result = _mapping(self._call("getAvailableGifts", {}), "invalid_bot_catalog")
        rows = result.get("gifts")
        require(type(rows) is list and len(rows) <= MAX_CATALOG, "bot_catalog_size_limit")
        catalog = []
        for row in rows:
            if (type(row) is not dict or type(row.get("id")) is not str
                    or not re.fullmatch(r"[0-9]{1,32}", row["id"])
                    or type(row.get("star_count")) is not int or not 0 < row["star_count"] <= 100000):
                continue
            entry = {"id": row["id"], "stars": row["star_count"]}
            sticker = row.get("sticker")
            emoji = sticker.get("emoji") if type(sticker) is dict else None
            if type(emoji) is str and 0 < len(emoji) <= 12 and not emoji.isascii():
                entry["emoji"] = emoji
            catalog.append(entry)
        return catalog
    def regular(self, gift_id: str, title: str, *, static_fallback: bool = False) -> tuple[dict[str, Any], dict[str, NativeAsset]]:
        gift_id = _identifier(gift_id, GIFT_ID, "invalid_bot_gift_id")
        title = self._safe_name(title)  # Bot API Gift has no title. Display label is supplied locally.
        result = _mapping(self._call("getAvailableGifts", {}), "invalid_bot_catalog")
        rows = result.get("gifts")
        require(type(rows) is list and len(rows) <= MAX_CATALOG, "bot_catalog_size_limit")
        matches = [r for r in rows if type(r) is dict and r.get("id") == gift_id]
        require(len(matches) == 1, "bot_regular_gift_missing_or_ambiguous")
        g = matches[0]
        stars = g.get("star_count")
        require(type(stars) is int and 0 <= stars <= 10**12, "invalid_bot_gift_stars")
        asset = self._download(sticker_ref(g.get("sticker")), static_fallback=static_fallback)
        m = self._common("regular", title, ["getAvailableGifts", "getFile"])
        m.update(stars=stars, backdrop=None, model_name=None, pattern_name=None, animation=asset.manifest("animation"))
        m["source_evidence"]["title_source"] = "caller-supplied display label; Gift API has no name field"
        m["source_evidence"]["catalog_stars"] = stars
        return m, {"animation":asset}
    def collectible(self, name: str) -> tuple[dict[str, Any], dict[str, NativeAsset]]:
        name = _identifier(name, SLUG, "invalid_bot_unique_gift_name")
        g = _mapping(self._call("getUniqueGift", {"name": name}), "invalid_bot_unique_gift")
        returned = _identifier(g.get("name"), SLUG, "invalid_bot_unique_gift_name")
        require(returned.casefold() == name.casefold(), "bot_unique_gift_name_mismatch")
        # Strictly whitelist visual fields. Never retain unique number, name, gift_id,
        # publisher_chat, account information or raw API responses.
        title = self._safe_name(g.get("base_name"))
        model = _mapping(g.get("model"), "invalid_bot_gift_model")
        symbol = _mapping(g.get("symbol"), "invalid_bot_gift_symbol")
        backdrop = _mapping(g.get("backdrop"), "invalid_bot_gift_backdrop")
        colors = _mapping(backdrop.get("colors"), "invalid_bot_gift_colors")
        model_name, pattern_name = self._safe_name(model.get("name")), self._safe_name(symbol.get("name"))
        palette = {
            "name": self._safe_name(backdrop.get("name")),
            "center_color": rgb(colors.get("center_color")), "edge_color": rgb(colors.get("edge_color")),
            "pattern_color": rgb(colors.get("symbol_color")), "text_color": rgb(colors.get("text_color"))
        }
        model_ref, pattern_ref = sticker_ref(model.get("sticker")), sticker_ref(symbol.get("sticker"))
        animation, pattern = self._download(model_ref), self._download(pattern_ref)
        m = self._common("collectible", title, ["getUniqueGift", "getFile"])
        m.update(backdrop=palette, model_name=model_name, pattern_name=pattern_name,
                 animation=animation.manifest("animation"), pattern=pattern.manifest("pattern"))
        m["source_evidence"]["selection_verified"] = True
        attrs_key = "verified_fixture_visual_attributes" if self.test_only else "verified_public_visual_attributes"
        m["source_evidence"][attrs_key] = {"title":title,"model":model_name,"pattern":pattern_name,"backdrop":palette["name"]}
        return m, {"animation":animation, "pattern":pattern}

def save_recording(output: Path | str, manifest: dict[str, Any], assets: dict[str, NativeAsset]) -> Path:
    """Publish to a new directory only. Manifest written last; no raw API data."""
    output = Path(output)
    require(type(manifest) is dict and manifest.get("provenance") in (PROVENANCE, FIXTURE_PROVENANCE) and
            manifest.get("demo_only") is True and manifest.get("private_demo_only") is True and
            manifest.get("commercial_rights_claimed") is False and manifest.get("display_label") == LABEL and
            type(manifest.get("schema")) is int and manifest["schema"] == 1,
            "invalid_bot_recording_manifest")
    test_only = manifest["provenance"] == FIXTURE_PROVENANCE
    require((manifest.get("test_only") is True) == test_only, "invalid_bot_recording_provenance")
    kind = manifest.get("type")
    require(kind in ("regular", "collectible") and set(assets) == ({"animation"} if kind == "regular" else {"animation","pattern"}),
            "invalid_bot_recording_assets")
    common = {"schema","type","title","provenance","demo_only","display_label","private_demo_only",
              "commercial_rights_claimed","source_evidence","backdrop","model_name","pattern_name","animation"}
    expected = common | ({"stars"} if kind=="regular" else {"pattern"}) | ({"test_only"} if test_only else set())
    require(set(manifest)==expected,"invalid_bot_recording_schema")
    safe_text(manifest["title"])
    evidence = _mapping(manifest["source_evidence"], "invalid_bot_recording_evidence")
    evidence_common = {"source","methods","official_docs","live_api","live_authenticated_api_used","asset_hashes_verified","rights_caveat"}
    attrs_key = "verified_fixture_visual_attributes" if test_only else "verified_public_visual_attributes"
    expected_evidence = evidence_common | ({"title_source","catalog_stars"} if kind=="regular" else {"selection_verified",attrs_key})
    require(set(evidence)==expected_evidence and evidence["asset_hashes_verified"] is True and
            evidence["live_api"] is (not test_only) and evidence["live_authenticated_api_used"] is (not test_only) and
            evidence["source"] == ("synthetic offline Bot API response fixture" if test_only else "official Telegram Bot API read-only") and
            evidence["official_docs"] == "https://core.telegram.org/bots/api" and evidence["rights_caveat"] == RIGHTS_CAVEAT and
            evidence["methods"] == (["getAvailableGifts","getFile"] if kind=="regular" else ["getUniqueGift","getFile"]),
            "invalid_bot_recording_evidence")
    if kind=="regular":
        require(manifest["backdrop"] is None and manifest["model_name"] is None and manifest["pattern_name"] is None and
                type(manifest["stars"]) is int and 0<=manifest["stars"]<=10**12 and
                evidence["catalog_stars"]==manifest["stars"] and
                evidence["title_source"]=="caller-supplied display label; Gift API has no name field",
                "invalid_bot_recording_metadata")
    else:
        palette = _mapping(manifest["backdrop"], "invalid_bot_recording_palette")
        require(set(palette)=={"name","center_color","edge_color","pattern_color","text_color"},"invalid_bot_recording_palette")
        safe_text(palette["name"]); safe_text(manifest["model_name"]); safe_text(manifest["pattern_name"])
        for c in ("center_color","edge_color","pattern_color","text_color"): rgb(palette[c])
        require(evidence["selection_verified"] is True and evidence[attrs_key] == {
            "title":manifest["title"],"model":manifest["model_name"],"pattern":manifest["pattern_name"],"backdrop":palette["name"]
        }, "invalid_bot_recording_evidence")
    serial = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode("utf-8") + b"\n"
    require(not TOKEN.search(serial.decode("utf-8")), "secret_in_visual_manifest")
    for role, asset in assets.items():
        require(isinstance(asset,NativeAsset) and manifest.get(role) == asset.manifest(role), "bot_recording_asset_mismatch")
        raw, timeline = decode_lottie(asset.tgs)
        require(raw == asset.lottie and timeline == asset.info and not TOKEN.search(raw.decode("utf-8")), "bot_recording_asset_mismatch")
    # Caller-chosen parent must exist, not be a symlink. Outputs are role-fixed,
    # never derived from any API-provided filename or file_id.
    parent = output.parent
    require(parent.is_dir() and not parent.is_symlink() and output.name not in ("", ".", ".."),
            "invalid_recording_destination")
    created = False
    try:
        output.mkdir(mode=0o700, exist_ok=False)
        created = True
        for role, asset in assets.items():
            entry = manifest[role]
            for filename, data in ((entry["path"],asset.lottie),(entry["source_tgs"]["path"],asset.tgs)):
                fd = os.open(output/filename, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600)
                with os.fdopen(fd,"wb") as stream:
                    stream.write(data); stream.flush(); os.fsync(stream.fileno())
        path = output/(kind+".json")
        fd = os.open(path, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600)
        with os.fdopen(fd,"wb") as stream:
            stream.write(serial); stream.flush(); os.fsync(stream.fileno())
        return path
    except Exception:
        if created:
            shutil.rmtree(output, ignore_errors=True)
        raise ImportFailure("recording_output_failed") from None
