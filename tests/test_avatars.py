import base64
import io
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from miniapp.avatars import AvatarError, Avatars


def photo(fmt="JPEG", size=(10, 10), color="blue"):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, fmt)
    return f"data:image/{fmt.lower()};base64," + base64.b64encode(out.getvalue()).decode()


class AvatarTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "photos"
        self.store = Avatars(self.directory)

    def test_lossless_round_trip_deduplicates_and_survives_restart(self):
        photos = [photo(), photo("PNG")]
        codes = self.store.exchange("25", {"photos": photos})["codes"]
        self.assertNotEqual(*codes)
        for code in codes:
            self.assertRegex(code, r"^av_[a-zA-Z0-9_-]{16}$")
        store = Avatars(self.directory)
        self.assertEqual(store.exchange("25", {"codes": codes}), {"photos": photos})
        self.assertEqual(store.exchange("25", {"photos": photos[::-1]}), {"codes": codes[::-1]})
        self.assertEqual(store.exchange("25", {"photos": [photos[0]] * 2}), {"codes": codes[:1] * 2})

    def test_codes_are_private_and_different_accounts_cannot_see_each_others_photos(self):
        data = {"photos": [photo()]}
        first = self.store.exchange("25", data)
        second = self.store.exchange("26", data)
        self.assertNotEqual(first, second)
        with self.assertRaises(AvatarError) as err:
            self.store.exchange("26", first)
        self.assertEqual((err.exception.code, err.exception.status), ("AVATAR_MISSING", 404))
        mixed = {"codes": first["codes"] + second["codes"]}
        self.assertEqual(self.store.exchange("26", mixed), {"photos": [None, photo()]})

    def test_invalid_images_and_paths_are_rejected_before_writing(self):
        value = photo()
        for bad in [
            {},
            {"photos": []},
            {"photos": [value] * 3},
            {"codes": "av_" + "X" * 16},
            {"codes": ["../a/file"]},
            {"codes": [0]},
            {"photos": [value], "codes": []},
            {"photos": [value], "owner": "25"},
            *(
                {"photos": [value, bad_image]}
                for bad_image in (
                    None,
                    123,
                    "https://example.org/a.jpg",
                    "data:image/png;base64,xxxx",
                    value.replace("jpeg", "png"),
                    value[:-20],
                    photo("PNG", (10, 11)),
                    photo("PNG", (513, 513)),
                    "data:image/jpeg;base64," + "A" * 174764,
                )
            ),
        ]:
            with self.subTest(keys=list(bad)), self.assertRaises(AvatarError) as err:
                self.store.exchange("25", bad)
            self.assertEqual(err.exception.code, "AVATAR_INVALID")
        with sqlite3.connect(self.store.path) as db:
            self.addCleanup(db.close)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM photos").fetchone()[0], 0)

    def test_concurrent_saves_reuse_the_same_code(self):
        data = {"photos": [photo()]}
        with ThreadPoolExecutor(max_workers=6) as pool:
            codes = list(pool.map(lambda _: self.store.exchange("25", data)["codes"][0], range(12)))
        self.assertEqual(len(set(codes)), 1)

    def test_quota_keeps_old_photos_and_rolls_back_partial_saves(self):
        red, blue = photo(color="red"), photo()
        with patch("miniapp.avatars.MAX_PER_USER", 1):
            with self.assertRaises(AvatarError) as err:
                self.store.exchange("25", {"photos": [red, blue]})
            self.assertEqual(err.exception.code, "AVATAR_LIMIT")
            codes = self.store.exchange("25", {"photos": [blue]})
            with self.assertRaises(AvatarError):
                self.store.exchange("25", {"photos": [red]})
            self.assertEqual(self.store.exchange("25", {"photos": [blue]}), codes)
        for limit in ("MAX_BYTES", "MAX_PHOTOS"):
            with patch("miniapp.avatars." + limit, 1), self.assertRaises(AvatarError):
                self.store.exchange("26", {"photos": [red]})
        self.assertEqual(self.store.exchange("25", codes), {"photos": [blue]})

    def test_corrupt_storage_is_not_served(self):
        codes = self.store.exchange("25", {"photos": [photo()]})
        with sqlite3.connect(self.store.path) as db:
            self.addCleanup(db.close)
            db.execute("UPDATE photos SET photo=?", (b"bad data",))
        with self.assertRaises(AvatarError) as err:
            self.store.exchange("25", codes)
        self.assertEqual(err.exception.code, "AVATAR_UNAVAILABLE")
        with self.assertRaises(AvatarError):
            self.store.exchange("25", {"photos": [photo()]})
