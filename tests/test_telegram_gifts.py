"""Offline checks for authenticated imports, cache isolation and lifetime of the overlay."""

import base64
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gift_importer.bot_api import NativeAsset
from gift_importer.media import ImportFailure, decode_lottie

from miniapp.server import imported_item
from miniapp.telegram_gifts import GiftError, TelegramGifts, reference
from studio.adapters.catalog import LocalMedia
from studio.adapters.imported import ImportedMedia
from studio.errors import Problem
from studio.gift_transport import asset_ref, encode, signature
from studio.http import warmup
from studio.media.application import Catalog
from studio.staging.application import prepare

from .test_gifts import synthetic


class TelegramGiftTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.key = "ab" * 32
        self.gifts = TelegramGifts("123456:" + "fixture_" * 4, self.key, self.root / "imports")

    def test_references(self):
        for value in ("Ring-42", "t.me/nft/Ring-42/", "https://t.me/nft/Ring-42"):
            self.assertEqual(reference(value), "Ring-42")
        self.assertEqual(reference(" 123 "), "123")
        for value in (
            "https://example.org/nft/Ring-42",
            "https://t.me@other/nft/Ring-42",
            "t.me/nft/Ring-42?q=1",
            "t.me/nft/Ring-0",
            "../Ring-42",
            "file:///x",
            "",
            None,
        ):
            with self.subTest(value=value), self.assertRaises(GiftError):
                reference(value)

    def test_public_edition_is_preserved_without_account_data(self):
        data = synthetic()
        animation = NativeAsset(data, *decode_lottie(data))
        sticker = dict(
            file_id="fixture",
            file_unique_id="unique_fixture",
            width=512,
            height=512,
            is_animated=True,
            is_video=False,
            type="custom_emoji",
        )
        result = dict(
            name="LightSword-83744",
            base_name="Light Sword",
            number=83744,
            owner={"name": "private owner"},
            model=dict(name="Sensei", sticker=sticker),
            symbol=dict(name="Pineapple", sticker=sticker),
            backdrop=dict(
                name="Light Olive", colors=dict(center_color=1, edge_color=2, symbol_color=3, text_color=4)
            ),
        )
        with (
            patch.object(self.gifts.client, "_call", return_value=result),
            patch.object(self.gifts.client, "_download", return_value=animation),
        ):
            bundle = self.gifts.query("one", "https://t.me/nft/LightSword-83744")
        gift = imported_item(bundle)
        self.assertEqual(gift["edition"], 83744)
        self.assertEqual(gift["url"], "https://t.me/nft/LightSword-83744")
        self.assertEqual(gift["title"], "Light Sword")
        self.assertNotIn(b"private owner", encode(bundle))
        self.assertEqual(imported_item(self.gifts.get("one", gift["asset"])), gift)
        meta = bundle["manifest"]["source_evidence"]
        del meta["public_reference"]
        self.assertNotIn("edition", imported_item(bundle))
        self.assertNotIn("url", imported_item(bundle))
        self.assertNotEqual(imported_item(bundle)["asset"], gift["asset"])
        meta["public_reference"] = "https://example.org/nft/Other-10"
        self.assertNotIn("edition", imported_item(bundle))
        self.assertNotIn("url", imported_item(bundle))

    def regular(self):
        data = synthetic()
        lottie, timeline = decode_lottie(data)
        animation = NativeAsset(data, lottie, timeline)
        # Exercise the normal projection without any network transport or account data.
        with (
            patch.object(
                self.gifts.client,
                "_call",
                return_value={
                    "gifts": [
                        {
                            "id": "123",
                            "star_count": 15,
                            "sticker": {
                                "file_id": "fixture",
                                "file_unique_id": "unique_fixture",
                                "width": 512,
                                "height": 512,
                                "is_animated": True,
                                "is_video": False,
                                "type": "regular",
                            },
                        }
                    ]
                },
            ),
            patch.object(self.gifts.client, "_download", return_value=animation),
        ):
            return self.gifts.query("one", "123")

    def test_cache_scoping_and_only_selected_visuals_cross_the_bridge(self):
        bundle = self.regular()
        entry = imported_item(bundle)
        ref = entry["asset"]
        self.assertNotIn("manifest", entry)
        self.assertEqual(entry["stars"], 15)
        self.assertEqual(list(self.gifts.catalog("two")), [])
        self.assertEqual(self.gifts.preview("one", ref, "animation"), gzip.decompress(synthetic()))
        doc = warmup()
        doc["events"][0].update(kind="gift", asset=ref)
        del doc["events"][0]["text"]
        with self.assertRaises(GiftError):
            self.gifts.packet("two", encode(doc))
        body, mac = self.gifts.packet("one", encode(doc))
        self.assertEqual(mac, signature(self.key, body))
        self.assertNotIn(b"file_id", body)
        self.assertNotIn(b"fixture_", body)
        files = json.loads(body)["gifts"]
        self.assertEqual(set(files), {ref})
        base = LocalMedia(self.root)
        media = ImportedMedia(base, doc, files)
        plan = prepare(doc, Catalog(media)).plan.read()
        media.stage(plan, self.root / "out")
        self.assertEqual((self.root / "out/0/animation.tgs").read_bytes(), synthetic())
        with self.assertRaises(Problem):
            base.get(ref)
        with self.assertRaises(Problem):
            ImportedMedia(base, dict(doc, purpose="public-demo"), files)
        files[ref]["animation"] = base64.b64encode(b"tampered").decode()
        with self.assertRaises(Problem):
            ImportedMedia(base, doc, files)

    def test_damaged_cache_and_missing_gifts_fail_closed(self):
        bundle = self.regular()
        ref = asset_ref(bundle["manifest"])
        path = next(self.gifts.root.glob("*.json"))
        record = json.loads(path.read_bytes())
        record["bundle"]["animation"] = "eA=="
        path.write_bytes(encode(record))
        with self.assertRaises(GiftError):
            self.gifts.get("one", ref)
        self.assertEqual(list(self.gifts.catalog("one")), [])
        self.assertIsNone(self.gifts.packet("one", encode(warmup())))

    def test_not_found_and_flood_control(self):
        with patch.object(self.gifts.client, "collectible", side_effect=ImportFailure("bot_api_http_400")):
            with self.assertRaises(GiftError) as failure:
                self.gifts.query("one", "Ring-42")
            self.assertEqual(failure.exception.code, "GIFT_NOT_FOUND")
            with self.assertRaises(GiftError) as busy:
                self.gifts.query("one", "Ring-42")
            self.assertEqual(busy.exception.status, 429)
        self.assertEqual(list(self.gifts.catalog("one")), [])
