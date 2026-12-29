"""Opt-in checks against a Docker instance with the local starter catalog installed."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import subprocess as sp
import unittest
from contextlib import closing
from pathlib import Path

from studio.adapters.materials import collectible_catalog, regular_catalog
from studio.wire import canonical

from .test_staging import example


class GiftAcceptance(unittest.TestCase):
    def call(self, scene=None, status=200):
        link = http.client.HTTPConnection(
            "127.0.0.1", int(os.getenv("STUDIO_TEST_PORT", "8080")), timeout=300
        )
        self.addCleanup(link.close)
        if scene is None:
            link.request("GET", "/v1/gifts")
        else:
            link.request("POST", "/v1/render", canonical(scene), {"Content-Type": "application/json"})
        with link.getresponse() as response:
            self.assertEqual(response.status, status)
            if status == 200 and scene is not None:
                self.assertEqual(response.getheader("Content-Type"), "video/mp4")
                self.assertTrue(response.chunked)
            return response.read()

    def test_catalog_lists_only_available_visuals(self):
        index = json.loads(self.call())
        self.assertEqual(index["purpose"], "private-demo")
        gifts = {item["asset"]: item for item in index["gifts"]}
        for row in regular_catalog().values():
            item = gifts[row["name"].lower().replace(" ", "-") + "@1"]
            self.assertEqual((item["kind"], item["stars"]), ("regular", row["stars"]))
        for row in collectible_catalog().values():
            item = gifts[row["ref"]]
            self.assertEqual(item["kind"], "collectible")
            for key, value in row["attributes"].items():
                self.assertEqual(item[key], value)
        for item in gifts.values():
            self.assertLessEqual(
                set(item), {"kind", "asset", "title", "source", "model", "backdrop", "pattern", "stars"}
            )

    def test_missing_and_public_use_have_no_fallback(self):
        doc = example("gifts")
        doc["purpose"] = "public-demo"
        self.assertEqual(json.loads(self.call(doc, 400))["code"], "USAGE_DENIED")
        doc["purpose"] = "private-demo"
        doc["events"][1]["asset"] = "not-in-the-catalog@99"
        self.assertEqual(json.loads(self.call(doc, 400))["code"], "ASSET_MISSING")

    def color_counts(self, doc, x, y, matches):
        # The three 1.3-second events are sampled after the insertion animation.
        video = self.call(doc)
        result = sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                "pipe:0",
                "-vf",
                rf"select=eq(n\,27)+eq(n\,58)+eq(n\,89),crop=104:104:{x}:{y}",
                "-vsync",
                "0",
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            input=video,
            stdout=sp.PIPE,
            check=True,
            timeout=30,
        ).stdout
        stride = 104 * 104 * 3
        self.assertEqual(len(result), 3 * stride)
        totals = []
        for i in range(3):
            frame = result[i * stride : (i + 1) * stride]
            totals.append(
                sum(matches(r, g, b) for r, g, b in zip(frame[::3], frame[1::3], frame[2::3], strict=True))
            )
        return totals

    def test_anonymous_collectible_hides_the_caption_avatar(self):
        doc = example("gift-actions")
        doc["output"].update(device="original", fps=24, durationMs=3900)
        doc["events"] = [
            dict(
                id=f"card{i}",
                kind="gift",
                senderId="mira",
                atMs=100 + 1300 * i,
                chatTime="19:00",
                asset="precious-peach-bumblebee@1",
                caption="Сюрприз!",
                giftAction=action,
            )
            for i, action in enumerate(("auto", "anonymous", "auto"))
        ]
        # Mira's pink initial appears beside a caption on the blue card only when named.
        pink = self.color_counts(doc, 224, 1232, lambda r, g, b: r > 165 and r - g > 58 and b > 90)
        self.assertGreater(pink[0], 780, pink)
        self.assertLess(pink[1], 380, pink)
        self.assertGreater(pink[2], 780, pink)

    def test_status_ribbon_is_per_event_even_when_the_gift_is_reused(self):
        doc = example("gift-actions")
        doc["output"].update(device="original", fps=24, durationMs=3900)
        sale = next(e for e in doc["events"] if e.get("giftAction") == "sale")
        # Identical artwork on a blue backdrop. The middle gift has no action or price.
        neutral = {k: v for k, v in sale.items() if k not in ("giftAction", "priceStars")}
        doc["events"] = [
            dict(sale, atMs=100),
            dict(neutral, id="ordinary", senderId="mira", atMs=1400),
            dict(neutral, id="burned", atMs=2700, giftAction="burned"),
        ]
        red = self.color_counts(doc, 482, 844, lambda r, g, b: r > 160 and r - g > 90 and r - b > 70)
        # A few red confetti particles can cross the ribbon in an ordinary scene.
        self.assertGreater(red[0], 1500, red)
        self.assertLess(red[1], 700, red)
        self.assertGreater(red[2], 1500, red)

    def test_rapid_gifts_with_keyboard_at_24_fps(self):
        with closing(
            http.client.HTTPConnection("127.0.0.1", int(os.getenv("STUDIO_TEST_PORT", "8080")), timeout=10)
        ) as probe:
            probe.request("GET", "/readyz")
            if not json.loads(probe.getresponse().read()).get("liveKeyboard"):
                self.skipTest("Requires the optional live keyboard")
        # The next gift can start on the very frame when the preceding gift
        # would have settled. Preserve the authored timestamps, including 250 ms gaps.
        doc = example("gifts")
        doc["keyboard"] = {"mode": "live", "replyIds": ["hello"]}
        doc["output"].update(fps=24, durationMs=4300, device="iphone-17-pro-max", showLabel=False)
        for assets, times in (
            (
                ("diamond-ring-silver@1", "heart-locket-valentine@1", "precious-peach-bumblebee@1"),
                (2501, 2760, 3030),
            ),
            (("love-heart@1", "diamond-ring@1", "red-rose@1"), (1301, 1551, 1801)),
        ):
            doc["events"] = [
                dict(
                    id="hello",
                    kind="message",
                    senderId=doc["selfId"],
                    atMs=1001,
                    chatTime="19:00",
                    text="Привет!",
                ),
                *[
                    dict(
                        id=f"card{i}",
                        kind="gift",
                        senderId="mira",
                        atMs=ms,
                        chatTime="19:00",
                        asset=assets[i],
                    )
                    for i, ms in enumerate(times)
                ],
            ]
            video = self.call(doc)
            info = sp.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-count_frames",
                    "-select_streams",
                    "v",
                    "-show_entries",
                    "stream=width,height,avg_frame_rate,nb_read_frames",
                    "-of",
                    "json",
                    "pipe:0",
                ],
                input=video,
                timeout=60,
            )
            self.assertEqual(
                json.loads(info)["streams"],
                [{"width": 1320, "height": 2868, "avg_frame_rate": "24/1", "nb_read_frames": "104"}],
            )

    def test_all_starter_gifts_in_one_chat(self):
        refs = {item["ref"] for item in collectible_catalog().values()}
        refs.update(item["name"].lower().replace(" ", "-") + "@1" for item in regular_catalog().values())
        doc = example("gifts")
        doc["output"].update(fps=24, durationMs=len(refs) * 2500)
        doc["events"] = []
        captions = {
            "birthday-cake@1": "С днём рождения!",
            "bouquet-of-flowers@1": "Твои любимые цветы",
            "champagne-bottle@1": "За встречу!",
            "diamond-ring@1": "Для тебя",
            "gem@1": "Пусть всё получится!",
            "gift-box@1": "Угадай, что внутри?",
            "love-heart@1": "С любовью!",
            "red-rose@1": "С добрым утром!",
            "teddy-bear@1": "Обнимаю!",
            "trophy@1": "С победой!",
            "heart-locket-valentine@1": "На память",
        }
        for i, ref in enumerate(sorted(refs)):
            event = dict(
                id=f"gift{i}",
                kind="gift",
                asset=ref,
                atMs=i * 2500,
                senderId="sasha" if i % 2 else "mira",
                chatTime=f"17:{i:02}",
            )
            if ref in captions:
                event["caption"] = captions[ref]
            doc["events"].append(event)
        video = self.call(doc)
        result = sp.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-count_frames",
                "-select_streams",
                "v",
                "-show_entries",
                "stream=nb_read_frames,width,height,codec_name",
                "-of",
                "json",
                "pipe:0",
            ],
            input=video,
            stdout=sp.PIPE,
            check=True,
            timeout=90,
        )
        (stream,) = json.loads(result.stdout)["streams"]
        self.assertEqual(
            stream,
            {"nb_read_frames": str(len(refs) * 60), "width": 720, "height": 1600, "codec_name": "h264"},
        )
        if os.getenv("STUDIO_GIFT_OUTPUT"):
            folder = Path(os.environ["STUDIO_GIFT_OUTPUT"])
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / "gifts.mp4").open("xb") as target:
                target.write(video)
            with (folder / "gifts.scene.json").open("xb") as target:
                target.write(json.dumps(doc, ensure_ascii=False, indent=2).encode())
            print("MP4 SHA-256", hashlib.sha256(video).hexdigest())


if __name__ == "__main__":
    unittest.main(verbosity=2)
