"""Read-only, user-scoped Telegram imports. The browser never supplies files to the renderer."""

import base64
import gzip
import hmac
import io
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

from studio.gift_transport import GIFT_REF, MAX_IMPORTS, asset_ref, encode, selected, signature

NFT = re.compile(r"(?:(?:https://)?t\.me/nft/)?([a-z][a-z0-9_-]{0,95}-[1-9][0-9]{0,12})/?", re.I | re.ASCII)
REGULAR = re.compile(r"[0-9]{1,32}")
NAMES = Path(__file__).resolve().parents[1] / "studio/resources/regular-gifts.json"
MAX_CACHE = 32 * 1024 * 1024


class GiftError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status


def _unique_keys(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError
    return values


def reference(value):
    if isinstance(value, str) and len(value) <= 160:
        value = value.strip()
        if REGULAR.fullmatch(value):
            return value
        match = NFT.fullmatch(value)
        if match:
            return match[1]
    raise GiftError("GIFT_REFERENCE")


def item(bundle):
    m = bundle["manifest"]
    entry = dict(asset=asset_ref(m), title=m["title"], kind=m["type"], source=m["provenance"])
    if m["type"] == "regular":
        entry["stars"] = m["stars"]
    else:
        entry.update(model=m["model_name"], pattern=m["pattern_name"], backdrop=m["backdrop"]["name"])
    return entry


class TelegramGifts:
    def __init__(self, token, key, directory):
        from gift_importer.bot_api import BotGiftClient

        signature(key, b"")
        self.key = key
        self.client = BotGiftClient(token, private_demo_only=True)
        self.names = {g["id"]: g["name"] for g in json.loads(NAMES.read_bytes())}
        # Additional regular gifts seen in the live catalog, outside the installed starter pack.
        self.names.update({"5868290979907241513": "Мишка", "5170564780938756245": "Ракета"})
        self.root = Path(directory)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.busy = threading.Lock()
        self.snapshot = None
        self.next_request = 0

    def _prefix(self, uid):
        return hmac.digest(bytes.fromhex(self.key), ("cache/" + uid).encode(), "sha256").hex()[:32] + "-"

    def _path(self, uid, ref):
        if not GIFT_REF.fullmatch(ref):
            raise GiftError("GIFT_REFERENCE")
        return self.root / (self._prefix(uid) + ref + ".json")

    def get(self, uid, ref):
        try:
            path = self._path(uid, ref)
            if path.is_symlink() or path.stat().st_size > 800000:
                raise ValueError
            record = json.loads(path.read_bytes())
            bundle = record["bundle"]
            if asset_ref(bundle["manifest"]) != ref or not hmac.compare_digest(
                record["signature"], signature(self.key, encode([uid, bundle]))
            ):
                raise ValueError
            return bundle
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise GiftError("ASSET_MISSING", 404) from exc

    def catalog(self, uid):
        prefix = self._prefix(uid)
        for path in self.root.glob(prefix + "tg-*@1.json"):
            try:
                yield self.get(uid, path.stem[len(prefix) :])
            except GiftError:
                continue

    def _save(self, uid, bundle):
        target = self._path(uid, asset_ref(bundle["manifest"]))
        record = encode(dict(bundle=bundle, signature=signature(self.key, encode([uid, bundle]))))
        if len(record) > 800000:
            raise GiftError("GIFT_UNSUPPORTED")
        with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as out:
            temp = Path(out.name)
            out.write(record)
        try:
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
        # One writer, bounded disk use. The opaque prefix isolates users of this bot.
        total = count = owned = 0
        prefix = self._prefix(uid)
        for path in sorted(
            self.root.glob("????????????????????????????????-tg-*@1.json"),
            key=lambda p: p.stat().st_mtime_ns,
            reverse=True,
        ):
            mine = path.name.startswith(prefix)
            size = path.stat().st_size
            if count >= 256 or total + size > MAX_CACHE or (mine and owned >= 48):
                path.unlink(missing_ok=True)
                continue
            total += size
            count += 1
            owned += int(mine)

    def query(self, uid, value=None):
        from gift_importer.media import ImportFailure

        ref = reference(value) if value is not None else None
        if ref is None and self.snapshot and self.snapshot[0] > time.monotonic():
            return self.snapshot[1]
        if not self.busy.acquire(blocking=False):
            raise GiftError("GIFT_BUSY", 429)
        try:
            if time.monotonic() < self.next_request:
                raise GiftError("GIFT_BUSY", 429)
            self.next_request = time.monotonic() + 0.5
            if ref is None:
                rows = self.client.available()
                for row in rows:
                    row["title"] = self.names.get(row["id"], "Подарок " + row["id"][-6:])
                self.snapshot = (time.monotonic() + 90, rows)
                self.next_request = 0  # Allow immediate selection from the newly loaded list.
                return rows
            if REGULAR.fullmatch(ref):
                m, assets = self.client.regular(ref, self.names.get(ref, "Подарок"), static_fallback=True)
            else:
                m, assets = self.client.collectible(ref)
                # getUniqueGift has matched the returned name to this slug. Include the
                # public listing in the signed revision, never an owner or a transfer ID.
                m["source_evidence"]["public_reference"] = "https://t.me/nft/" + ref
            bundle = {"manifest": m}
            for role, asset in assets.items():
                if len(asset.tgs) > 262144 or len(asset.lottie) > 4194304:
                    raise GiftError("GIFT_UNSUPPORTED")
                bundle[role] = base64.b64encode(asset.tgs).decode("ascii")
            self._save(uid, bundle)
            return bundle
        except ImportFailure as exc:
            if exc.code in (
                "bot_regular_gift_missing_or_ambiguous",
                "bot_unique_gift_name_mismatch",
                "bot_api_http_400",
                "bot_api_error_400",
                "bot_api_http_404",
                "bot_api_error_404",
            ):
                raise GiftError("GIFT_NOT_FOUND", 404) from exc
            if exc.code.endswith("_429"):
                raise GiftError("GIFT_BUSY", 429) from exc
            if exc.code.startswith("bot_api_"):
                raise GiftError("TELEGRAM_UNAVAILABLE", 502) from exc
            raise GiftError("GIFT_UNSUPPORTED") from exc
        finally:
            self.busy.release()

    def preview(self, uid, ref, role):
        bundle = self.get(uid, ref)
        if role not in bundle:
            raise GiftError("ASSET_MISSING", 404)
        # The compressed data was already validated during import and authenticated by get().
        raw = base64.b64decode(bundle[role], validate=True)
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            data = stream.read(4194305)
        if len(data) != bundle["manifest"][role]["size"]:
            raise GiftError("ASSET_MISSING", 404)
        return data

    def packet(self, uid, raw):
        if b"tg-" not in raw and b"\\u" not in raw:
            return None
        try:
            scene = json.loads(raw, object_pairs_hook=_unique_keys)
            refs = selected(scene)
        except (TypeError, KeyError, ValueError, RecursionError):
            return None
        if not refs:
            return None
        if len(refs) > MAX_IMPORTS:
            raise GiftError("GIFT_LIMIT")
        try:
            body = encode({"scene": scene, "gifts": {ref: self.get(uid, ref) for ref in refs}})
        except (ValueError, RecursionError) as exc:
            raise GiftError("BAD_INPUT") from exc
        return body, signature(self.key, body)
