from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from studio.adapters.catalog import LocalMedia
from studio.adapters.materials import collectible_catalog, read_material, regular_catalog
from studio.adapters.scene import decode_scene
from studio.errors import Problem
from studio.gifts import collectible, publish, regular
from studio.http import load_gifts
from studio.media.application import Catalog
from studio.staging.application import prepare
from studio.wire import canonical

from .test_staging import ROOT, MemoryLibrary, example

# No Telegram requests in unit tests. Only fictional local data and original test drawings.
PAGE = b"""
<meta property="og:title" content="Test Ring #12">
<meta property="og:description" content="Model: Snow
Backdrop: Blue
Symbol: Half Moon
Gifted by PRIVATE_OWNER">
<radialGradient id="giftGradient"><stop stop-color="#122334" offset="0%"/>
<stop stop-color="#445566" offset="100%"/></radialGradient>
<feFlood id="giftGradienPatternColor" flood-color="#778899"/>
<div class="tgme_gift_number_label" style="color: #abcdef; background: #aaaaaa00"></div>
<source type="application/x-tgsticker" srcset="https://cdn4.telesco.pe/file/sticker.tgs?token=SECRET_DEMO_VALUE">
"""


def synthetic():
    return gzip.compress((ROOT / "studio/resources/05-star.json").read_bytes(), mtime=0)


class GiftTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.gifts = self.root / "gifts"
        self.media = LocalMedia(self.root)

    def test_pins_match_previous_independent_bot_api_heart(self):
        report = json.loads((ROOT / "telegram-gift-importer/LIVE-VERIFICATION.json").read_bytes())
        heart = next(item for item in report["live_results"] if item["title"] == "Love Heart")
        pin = regular_catalog()["5170145012310081615"]
        self.assertEqual(pin["sha256"], heart["assets"]["animation"]["sha256"])
        self.assertEqual(pin["stars"], heart["stars"])
        self.assertEqual(len(regular_catalog()), 10)
        self.assertEqual(len(collectible_catalog()), 3)

    def test_never_follows_user_urls_or_an_unrelated_sticker(self):
        for link in (
            "https://example.org/nft/TestRing-12",
            "https://t.me/nft/TestRing-12?q=1",
            "../TestRing-12",
            "TestRing-0",
            "TestRing-12#123",
        ):
            fetch = Mock()
            with self.subTest(link=link), self.assertRaises(Problem):
                collectible(link, "ring@1", fetch)
            fetch.assert_not_called()
        for bad in (b"example.net", b"cdn4.telesco.pe.example.net", b"cdn4.telesco.pe@localhost"):
            fetch = Mock(return_value=PAGE.replace(b"cdn4.telesco.pe", bad))
            with self.assertRaises(Problem):
                collectible("TestRing-12", "ring@1", fetch)
            self.assertEqual(fetch.call_count, 1)
        with self.assertRaises(Problem):
            collectible("TestRing-15", "ring@1", Mock(return_value=PAGE))
        with self.assertRaises(Problem):
            regular("0000", "heart@1", Mock())

    def test_public_page_exports_visual_fields_only(self):
        fetch = Mock(side_effect=[PAGE, synthetic(), synthetic()])
        material = collectible("https://t.me/nft/TestRing-12", "ring@1", fetch)
        self.assertEqual(
            fetch.call_args_list[2].args[0], "https://api.changes.tg/symbol/test-ring/Half%20Moon.tgs"
        )
        publish(self.gifts, material)
        publish(self.gifts, material)
        recorded = (self.gifts / "ring@1/manifest.json").read_bytes()
        for word in (b"PRIVATE_OWNER", b"SECRET_DEMO", b"telesco.pe", b"?token"):
            self.assertNotIn(word, recorded)
        self.assertEqual(json.loads(recorded)["backdrop"]["text_color"], 0xABCDEF)
        entries = load_gifts(self.media, self.gifts)
        self.assertEqual(entries[0]["pattern"], "Half Moon")
        self.assertEqual(entries[0]["model"], "Snow")
        self.assertNotIn("files", entries[0])
        doc = example("static")
        doc.update(purpose="public-demo", keyboard={"mode": "off"})
        doc["events"][2]["asset"] = "ring@1"
        with self.assertRaises(Problem) as denied:
            prepare(doc, Catalog(self.media))
        self.assertEqual(denied.exception.code, "USAGE_DENIED")

    def test_no_substitution_or_modified_bundle(self):
        with self.assertRaises(Problem) as rejected:
            regular("5170145012310081615", "love-heart@1", Mock(return_value=synthetic()))
        self.assertEqual(rejected.exception.code, "ASSET_CORRUPT")
        for model in (b"not gzip", gzip.compress(b'{"w":0}')):
            with self.assertRaises(Problem):
                collectible("TestRing-12", "ring@1", Mock(side_effect=[PAGE, model]))
        material = collectible("TestRing-12", "ring@1", Mock(side_effect=[PAGE, synthetic(), synthetic()]))
        publish(self.gifts, material)
        with self.assertRaises(Problem):
            read_material(self.gifts / "ring@1/manifest.json", "ring@1", public=True)
        (self.gifts / "ring@1/pattern.tgs").write_bytes(b"tampered")
        with self.assertRaises(Problem) as corrupt:
            load_gifts(self.media, self.gifts)
        self.assertEqual(corrupt.exception.code, "ASSET_CORRUPT")

    def test_mismatched_metadata_is_rejected(self):
        with (
            patch(
                "studio.adapters.materials.collectible_catalog",
                return_value={"https://t.me/nft/TestRing-12": {"animation": "wrong"}},
            ),
            self.assertRaises(Problem) as invalid,
        ):
            collectible("TestRing-12", "ring@1", Mock(side_effect=[PAGE, synthetic(), synthetic()]))
        self.assertEqual(invalid.exception.code, "ASSET_CORRUPT")

    def test_native_caption_is_only_valid_on_gifts(self):
        doc = example("static")
        doc["events"][2]["caption"] = "Для тебя!"
        plan = prepare(decode_scene(canonical(doc)), Catalog(MemoryLibrary())).plan.read()
        self.assertEqual(plan["events"][2]["caption"], "Для тебя!")
        for value in ("   ", "a" * 129, None):
            doc["events"][2]["caption"] = value
            with self.assertRaises(Problem):
                decode_scene(canonical(doc))
        doc = example()
        doc["events"][0]["caption"] = "Не подарок"
        with self.assertRaises(Problem) as error:
            decode_scene(canonical(doc))
        self.assertEqual(error.exception.field, "/events/0/caption")
