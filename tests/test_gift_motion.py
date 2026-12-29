"""Motion must belong to the artwork, even when the entire card is scrolling."""

import base64
import unittest

from PIL import Image, ImageDraw

from studio.adapters.verify import Motion
from studio.errors import Problem


def encode(image):
    return base64.b64encode(image.tobytes()).decode("ascii")


def model(i):
    image = Image.new("L", (24, 24), 40)
    ImageDraw.Draw(image).rectangle((4 + i, 5, 9 + i, 12), fill=210)
    return image


class GiftMotionTests(unittest.TestCase):
    def setUp(self):
        self.plan = {
            "checks": {"minMotionSamples": 5},
            "events": [{"id": "early", "atMs": 2501}],
            "output": {"fps": 24},
            "enterMs": 250,
            "frameCount": 100,
        }
        # The next card arrives on frame 67. The first is fully visible for
        # only a few frames, and never stationary after its entrance.
        self.entries = [
            dict(frame=64 + i, x=12, y=y, w=24, h=24, luma=encode(model(i)), modelLuma=encode(model(i)))
            for i, y in enumerate((90, 72, 53, 38, 38, 15))
        ]
        self.stats = {"gifts": {"early": self.entries}}

    def check(self, artwork=model):
        motion = Motion(self.stats, self.plan)
        for i, entry in enumerate(self.entries):
            frame = Image.new("L", (48, 120), 20 + i * 7)
            frame.paste(artwork(i), (entry["x"], entry["y"]))
            motion.observe(entry["frame"], frame)
        return motion.finish()["early"]

    def test_scrolling_frame_coordinates_follow_each_visible_sample(self):
        self.assertEqual(self.check(), {"distinct": 6, "aligned": 6})

    def test_local_highlight_matches_in_all_three_views(self):
        def glint(i):
            image = Image.new("L", (24, 24), 40)
            image.putpixel((i, 1), 64)
            return image

        for i, entry in enumerate(self.entries):
            entry.update(luma=encode(glint(i)), modelLuma=encode(glint(i)))
        self.assertEqual(self.check(glint)["aligned"], 6)

    def test_rejects_frozen_artwork_despite_scrolling_and_background_motion(self):
        with self.assertRaises(Problem) as failure:
            self.check(lambda i: model(0))
        self.assertEqual((failure.exception.code, failure.exception.event), ("MOTION_MISSING", "early"))
        for entry in self.entries:
            entry["modelLuma"] = encode(model(0))
        with self.assertRaises(Problem) as failure:
            self.check()
        self.assertEqual(failure.exception.code, "MOTION_MISSING")

    def test_screen_effects_cannot_supply_missing_model_motion(self):
        for i, entry in enumerate(self.entries):
            image = Image.new("L", (24, 24), 40)
            image.putpixel((i + 16, 20), 64)
            entry["modelLuma"] = encode(image)
        # One small highlight in a different region must not validate the card.
        with self.assertRaises(Problem):
            self.check()

    def test_requires_five_matching_frames_even_for_rapid_gifts(self):
        del self.entries[4:]
        with self.assertRaises(Problem) as failure:
            self.check()
        self.assertEqual(failure.exception.code, "MOTION_MISSING")

    def test_no_early_sampling_without_valid_model_evidence(self):
        for replacement in ({"frame": 60}, {"modelLuma": "YQ=="}, {"y": -1}, {"w": 10}):
            with self.subTest(replacement=replacement), self.assertRaises(Problem):
                self.entries[0], saved = self.entries[0] | replacement, self.entries[0]
                try:
                    self.check()
                finally:
                    self.entries[0] = saved
        del self.entries[0]["modelLuma"]
        with self.assertRaises(Problem):
            self.check()

    def test_legacy_observations_keep_the_stationary_rule(self):
        for entry in self.entries:
            del entry["modelLuma"]
        with self.assertRaises(Problem):
            self.check()
        for entry in self.entries:
            entry["frame"] += 4
        self.assertEqual(self.check()["aligned"], 6)
