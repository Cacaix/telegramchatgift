from __future__ import annotations

import ast
import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from studio.adapters.catalog import LocalMedia
from studio.adapters.demo import demo_materials
from studio.adapters.scene import decode_scene, read_scene, scene_schema
from studio.adapters.verify import check_label, check_stream, reference_label
from studio.cli import main
from studio.errors import Problem
from studio.media.application import Catalog
from studio.staging.application import emoji_keys, gift_actions, prepare
from studio.staging.domain import first_frame, freeze_scenario
from studio.video import DEVICES, FPS, viewport
from studio.wire import Snapshot, canonical

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "docs/examples"


def example(name="minimal"):
    return read_scene(EXAMPLES / (name + ".scene.json"))


class MemoryLibrary:
    def __init__(self):
        self.items = {
            x.revision["ref"]: x.revision for x in demo_materials(ROOT / "telegram-native-renderer-hd")
        }

    def get(self, ref):
        return self.items[ref], self.items[ref]["purposes"]


class StageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog(MemoryLibrary())

    def plan(self, doc):
        return prepare(decode_scene(canonical(doc)), self.catalog).plan.read()

    def problem(self, doc, code, field=None):
        with self.assertRaises(Problem) as e:
            self.plan(doc)
        self.assertEqual(e.exception.code, code)
        if field:
            self.assertEqual(e.exception.field, field)

    def test_live_keyboard_keeps_send_frames_and_presses_every_character(self):
        for fps in FPS:
            doc = example("live")
            doc["output"]["fps"] = fps
            plan = self.plan(doc)
            self.assertEqual(plan["keyboardFrames"], [])
            self.assertEqual(plan["assets"], [])
            changes = iter(plan["draftChanges"])
            previous = 0
            for row in plan["events"]:
                send = first_frame(row["atMs"], fps)
                self.assertEqual(row["firstFrame"], send)
                if row["id"] in doc["keyboard"]["replyIds"]:
                    for i in range(1, len(row["text"]) + 1):
                        step = next(changes)
                        release = first_frame(step["atMs"], fps)
                        self.assertLess(previous, step["pressFrame"])
                        self.assertLess(step["pressFrame"], release)
                        self.assertLess(release, send)
                        self.assertEqual(step["text"], row["text"][:i])
                        self.assertEqual(step["cursorUtf16"], i)
                        previous = release
                    self.assertEqual(next(changes), {"atMs": row["atMs"], "text": "", "cursorUtf16": 0})
                previous = send
            self.assertIsNone(next(changes, None))

    def test_fixed_speed_and_override_share_the_preview_clock(self):
        doc = example("typing-speed")
        plan = self.plan(doc)
        self.assertEqual(plan["keyboard"], doc["keyboard"])
        changes = plan["draftChanges"]
        self.assertEqual(
            [x.get("pressFrame") for x in changes],
            [*range(15, 90, 15), None, *range(129, 165, 3), None],
        )
        self.assertEqual(
            [x["atMs"] for x in changes],
            [600, 1100, 1600, 2100, 2600, 3000, *range(4366, 5500, 100), 5500],
        )
        self.assertEqual(changes[4]["text"], "Иду 👋")
        self.assertEqual(changes[4]["cursorUtf16"], 6)
        self.assertEqual(changes[-2]["text"], "Уже у двери!")

    def test_fixed_speed_requires_the_full_interval_at_each_export_fps(self):
        doc = example("live")
        doc["events"] = doc["events"][:2]
        doc["events"][0]["atMs"] = 57
        row = doc["events"][1]
        row["text"] = "👩🏿‍💻 👍🏽🇷🇺1️⃣"
        for fps in FPS:
            doc["output"]["fps"] = fps
            start = first_frame(57, fps) + 1
            for rate in range(1, 13):
                doc["keyboard"] = {"mode": "live", "replyIds": ["hello"], "keysPerSecond": rate}
                span = (5 * fps + rate - 1) // rate
                row["atMs"] = (start + span - 1) * 1000 // fps + 1
                steps = self.plan(doc)["draftChanges"]
                self.assertEqual(len(steps), 6)
                self.assertEqual(steps[-2]["text"], row["text"])
                self.assertEqual(steps[-1]["atMs"], row["atMs"])
                for i, step in enumerate(steps[:-1]):
                    down = start + i * span // 5
                    self.assertEqual(step["pressFrame"], down)
                    released = first_frame(step["atMs"], fps)
                    self.assertLess(down, released)
                    self.assertLessEqual(released, down + first_frame(100, fps))
                    self.assertLess(released, start + (i + 1) * span // 5)
                row["atMs"] -= 1
                self.problem(doc, "DRAFT_UNDERSAMPLED", "/events/1/atMs")

    def test_keyboard_intervals_move_the_native_composer_and_keep_the_original_send_frames(self):
        for fps in FPS:
            doc = example("keyboard-timeline")
            doc["output"]["fps"] = fps
            plan = self.plan(doc)
            track = [(item["frame"], item["height"]) for item in plan["keyboardInsets"]]
            self.assertEqual(track, sorted(set(track)))
            self.assertEqual(track[0], (0, 0))
            slide = first_frame(200, fps)
            for interval in doc["keyboard"]["intervals"]:
                opening = first_frame(interval["openMs"], fps)
                closing = first_frame(interval["closeMs"], fps)
                self.assertIn((opening + slide, 505), track)
                self.assertIn((closing + slide, 0), track)
                self.assertTrue(any(0 < h < 505 for f, h in track if opening < f < opening + slide))
                self.assertTrue(any(0 < h < 505 for f, h in track if closing < f < closing + slide))
            steps = plan["draftChanges"]
            self.assertEqual(len(steps), 19)
            self.assertGreaterEqual(steps[0]["pressFrame"], first_frame(600, fps) + slide)
            self.assertEqual(steps[4]["text"], "Иду 👋")
            self.assertLess(steps[4]["atMs"], 2700)
            self.assertEqual(steps[5], {"text": "", "atMs": 3200, "cursorUtf16": 0})
            self.assertGreaterEqual(steps[6]["pressFrame"], first_frame(4500, fps) + slide)
            self.assertEqual(steps[-1]["atMs"], 6400)
            kb = doc["keyboard"]
            kb["replySpeeds"]["on-my-way"] = 2
            self.problem(doc, "DRAFT_UNDERSAMPLED", "/events/1/atMs")
            kb["replySpeeds"]["on-my-way"] = 3
            kb["keysPerSecond"] = 7
            self.problem(doc, "DRAFT_UNDERSAMPLED", "/events/3/atMs")
            kb["keysPerSecond"] = 8
            self.assertEqual(self.plan(doc)["frameCount"], first_frame(7400, fps))
            kb["intervals"].pop()
            self.problem(doc, "DRAFT_UNDERSAMPLED", "/keyboard/intervals")

    def test_visibility_can_be_automated_hidden_or_independent_of_typing(self):
        doc = example("keyboard-timeline")
        kb = doc["keyboard"]
        del kb["intervals"]
        kb["visibility"] = "typing"
        track = self.plan(doc)["keyboardInsets"]
        self.assertEqual(sum(r["height"] == 505 for r in track), 2)
        doc["events"].pop(2)
        doc["events"][2]["atMs"] = 4500
        auto = self.plan(doc)
        self.assertEqual(sum(r["height"] == 505 for r in auto["keyboardInsets"]), 1)
        kb["visibility"] = "hidden"
        hidden = self.plan(doc)
        self.assertEqual(hidden["keyboardInsets"], [{"frame": 0, "height": 0}])
        self.assertEqual(auto["draftChanges"], hidden["draftChanges"])
        del kb["visibility"]
        self.assertNotIn("keyboardInsets", self.plan(doc))
        doc["keyboard"] = {
            "mode": "live",
            "replyIds": [],
            "visibility": "manual",
            "intervals": [{"openMs": 0, "closeMs": 7400}],
        }
        idle = self.plan(doc)
        self.assertEqual(idle["draftChanges"], [])
        self.assertEqual(idle["keyboardInsets"], [{"frame": 0, "height": 505}])
        doc["keyboard"] = {"mode": "live", "replyIds": []}
        self.problem(doc, "BAD_INPUT")

    def test_unplayable_keyboard_visibility_is_rejected_before_render(self):
        doc = example("keyboard-timeline")
        kb = doc["keyboard"]
        for intervals in (
            [],
            [{"openMs": -1, "closeMs": 1500}],
            [{"openMs": 0}],
            [{"openMs": 0, "closeMs": 500}] * 201,
        ):
            kb["intervals"] = intervals
            self.problem(doc, "BAD_INPUT")
        for intervals in (
            [{"openMs": 400, "closeMs": 600}],
            [{"openMs": 900, "closeMs": 800}],
            [{"openMs": 0, "closeMs": 7401}],
            [{"openMs": 0, "closeMs": 1700}, {"openMs": 1690, "closeMs": 4300}],
            [{"openMs": 0, "closeMs": 1700}, {"openMs": 1700, "closeMs": 4300}],
        ):
            kb["intervals"] = intervals
            self.problem(doc, "INVALID_TIMELINE")
        kb["visibility"] = "hidden"
        self.problem(doc, "BAD_INPUT")
        del kb["intervals"]
        kb["visibility"] = "manual"
        self.problem(doc, "BAD_INPUT")

    def test_invalid_or_unbound_keyboard_speeds(self):
        doc = example("live")
        keyboard = doc["keyboard"]
        for rate in (True, None, 0, -1, 13, 1.5, "6"):
            keyboard["keysPerSecond"] = rate
            self.problem(doc, "BAD_INPUT", "/keyboard/keysPerSecond")
            del keyboard["keysPerSecond"]
            keyboard["replySpeeds"] = {"hello": rate}
            self.problem(doc, "BAD_INPUT", "/keyboard/replySpeeds/hello")
            del keyboard["replySpeeds"]
        for speeds in ([], 2, None, "6"):
            keyboard["replySpeeds"] = speeds
            self.problem(doc, "BAD_INPUT", "/keyboard/replySpeeds")
        for ref in ("intro", "unknown"):
            keyboard["replySpeeds"] = {ref: 5}
            self.problem(doc, "DRAFT_MISMATCH", f"/keyboard/replySpeeds/{ref}")
        doc["keyboard"] = {"mode": "off", "keysPerSecond": 5}
        self.problem(doc, "BAD_INPUT")

    def test_live_emoji_keys_are_atomic_and_advance_android_cursor(self):
        for fps in FPS:
            doc = example("live")
            doc["output"]["fps"] = fps
            keys = ["Я", " ", "👌", "👍🏽", "🇷🇺", "❤️", "👩‍💻", "1️⃣", "👨‍👩‍👧‍👦", "A", "❤", "🥹", "!"]
            doc["events"][1]["text"] = "".join(keys)
            doc["keyboard"]["replyIds"] = ["hello"]
            changes = self.plan(doc)["draftChanges"]
            self.assertEqual(len(changes), len(keys) + 1)
            prefix = ""
            previous = 0
            for key, step in zip(keys, changes[:-1], strict=True):
                prefix += key
                self.assertEqual(step["text"], prefix)
                self.assertEqual(step["cursorUtf16"], len(prefix.encode("utf-16-le")) // 2)
                self.assertGreater(step["pressFrame"], previous)
                previous = first_frame(step["atMs"], fps)
                self.assertGreater(previous, step["pressFrame"])
            self.assertEqual(changes[-1], {"atMs": 3500, "text": "", "cursorUtf16": 0})
            self.assertLess(previous, first_frame(3500, fps))

    def test_live_complex_emoji_use_two_frames_each_at_the_limit(self):
        for fps in FPS:
            doc = example("live")
            doc["output"]["fps"] = fps
            doc["keyboard"]["replyIds"] = ["hello"]
            row = doc["events"][1]
            row.update(text="👩🏾‍💻🏳️‍🌈👨‍👩‍👧‍👦1️⃣" * 2, atMs=16000 // fps + 1)
            changes = self.plan(doc)["draftChanges"]
            self.assertEqual([step.get("pressFrame") for step in changes], [*range(1, 16, 2), None])
            row["atMs"] -= 1
            self.problem(doc, "DRAFT_UNDERSAMPLED", "/events/1/atMs")

    def test_live_keyboard_covers_catalog_and_preserves_punctuation_and_spaces(self):
        examples = ["Ок  50% @user_1 +7 (999) #1/2*3=6", "«Да» — №2… 45 ₽ € £ ¥ ¢"]
        keys = sorted(emoji_keys())
        self.assertGreaterEqual(len(keys), 3773)
        examples.extend(" ".join(keys[i : i + 20]) for i in range(0, len(keys), 20))
        doc = example("live")
        doc["keyboard"]["replyIds"] = ["hello"]
        for text in examples:
            doc["events"][1]["text"] = text
            changes = self.plan(doc)["draftChanges"]
            self.assertEqual(changes[-2]["text"], text)
            self.assertEqual(changes[-2]["cursorUtf16"], len(text.encode("utf-16-le")) // 2)

    def test_live_keyboard_rejects_unplayable_replies(self):
        doc = example("live")
        for text in ("нет\nпереноса", "中", "🙂‍🙂", "🇷", "🏽", "A\ufe0f", "🔥\u200d"):
            doc["events"][1]["text"] = text
            self.problem(doc, "KEY_UNAVAILABLE", "/events/1/text")
        doc["events"][1].update(text="Слишком быстро", atMs=350)
        self.problem(doc, "DRAFT_UNDERSAMPLED", "/events/1/atMs")
        doc["keyboard"]["replyIds"] = ["intro"]
        self.problem(doc, "DRAFT_MISMATCH", "/keyboard/replyIds/0")
        doc["keyboard"]["replyIds"] = ["time", "hello"]
        self.problem(doc, "DRAFT_MISMATCH", "/keyboard/replyIds/1")

    def test_bad_json(self):
        for raw in [
            b"\xff",
            b'{"id":1,"id":2}',
            b'{"a":[{"b":2,"b":3}]}',
            b"[]",
            b'{"a":NaN}',
            b'{"schema":"\\ud800"}',
            b'{"a":Infinity}',
            b"null",
        ]:
            with self.subTest(raw=raw), self.assertRaises(Problem) as error:
                decode_scene(raw)
            self.assertEqual(error.exception.code, "BAD_INPUT")

    def test_schema_refuses_extra_or_untyped_fields(self):
        for k, v in [
            ("schema", "scene.v2"),
            ("selfId", None),
            ("path", "outside"),
            ("keyboard", {"mode": "bad"}),
        ]:
            self.problem({**example(), k: v}, "UNSUPPORTED_VERSION" if k == "schema" else "BAD_INPUT")
        for field, value in [
            ("atMs", True),
            ("atMs", 250.0),
            ("chatTime", "24:00"),
            ("text", "   "),
            ("id", "bad path"),
            ("asset", "gift@1"),
        ]:
            scene = example()
            scene["events"][0][field] = value
            self.problem(scene, "BAD_INPUT")
        scene = example()
        del scene["events"][0]["text"]
        self.problem(scene, "BAD_INPUT", "/events/0/text")

    def test_snapshot_and_content_hash(self):
        scene = example()
        frozen = freeze_scenario(scene)
        first = prepare(scene, self.catalog).plan
        self.assertEqual(first.read()["frameCount"], 90)
        self.assertEqual([e["firstFrame"] for e in first.read()["events"]], [8, 45])
        self.assertEqual(first, prepare(dict(reversed(list(scene.items()))), self.catalog).plan)
        scene["events"][0]["text"] = "Новая реплика"
        self.assertNotEqual(first.sha, prepare(scene, self.catalog).plan.sha)
        self.assertNotEqual(frozen.read(), scene)

    def test_semantics(self):
        for key, value, code in [
            ("id", "m1", "DUPLICATE_ID"),
            ("senderId", "nobody", "UNKNOWN_PARTICIPANT"),
            ("atMs", 3000, "INVALID_TIMELINE"),
            ("atMs", 499, "INVALID_TIMELINE"),
            ("chatTime", "18:59", "INVALID_TIMELINE"),
        ]:
            scene = example()
            scene["events"][1][key] = value
            self.problem(scene, code, f"/events/1/{key}")
        scene = example()
        scene["participants"][1]["id"] = scene["participants"][0]["id"]
        self.problem(scene, "DUPLICATE_ID")
        self.problem({**example(), "selfId": "missing"}, "UNKNOWN_PARTICIPANT")
        scene = example()
        scene["events"][1]["atMs"] = 500
        self.plan(scene)

    def test_identifiers_are_single_line(self):
        self.problem({**example(), "id": "evening\n"}, "BAD_INPUT", "/id")
        for ref in ("moon@1\n", "a@" + "1" * 65):
            scene = example("floris")
            scene["events"][6]["asset"] = ref
            self.problem(scene, "BAD_INPUT", "/events/6/asset")

    def test_portable_commands_do_not_initialize_a_renderer(self):
        with tempfile.TemporaryDirectory() as root, patch("studio.cli.NativeHost") as host:
            for cmd in (
                [
                    "import",
                    "--source",
                    "demo",
                    "--renderer-root",
                    str(ROOT / "telegram-native-renderer-hd"),
                ],
                ["validate", str(EXAMPLES / "floris.scene.json")],
                ["plan", str(EXAMPLES / "floris.scene.json")],
            ):
                stream = io.StringIO()
                with redirect_stdout(stream):
                    self.assertEqual(main(["--json", "--workspace", root, *cmd]), 0)
                data = json.loads(stream.getvalue())
                self.assertIn(data["type"], ("imported", "valid", "plan"))
            self.assertEqual(data["plan"]["frameCount"], 315)
            host.assert_not_called()
            self.assertFalse((Path(root) / "production").exists())

    def test_calendar_dates_and_telegram_timestamp_boundaries(self):
        scene = example()
        self.assertEqual(self.plan(scene)["chatDate"], "2025-12-25")
        revised = self.plan({**scene, "chatDate": "2024-02-29"})
        self.assertEqual(revised["chatDate"], "2024-02-29")
        self.assertNotEqual(self.plan(scene)["sceneDigest"], revised["sceneDigest"])
        for day in ("2025-02-29", "2025-11-31", "1969-12-31", "2038-01-19"):
            self.problem({**scene, "chatDate": day}, "INVALID_TIMELINE", "/chatDate")
        self.problem({**scene, "chatDate": "01/02/2025"}, "BAD_INPUT", "/chatDate")
        self.plan({**scene, "chatDate": "2038-01-18"})

    def test_portrait_profiles_and_legacy_defaults(self):
        properties = scene_schema()["properties"]["output"]["properties"]
        self.assertEqual(properties["device"]["enum"], list(DEVICES))
        self.assertEqual(properties["fps"]["enum"], list(FPS))
        self.assertEqual(len(DEVICES), 25)
        self.assertEqual(len({d.name for d in DEVICES.values()}), len(DEVICES))
        self.assertEqual(
            {(d.width, d.height) for d in DEVICES.values()},
            {
                (720, 1600),
                (1080, 1920),
                (1320, 2868),
                (1206, 2622),
                (1290, 2796),
                (1179, 2556),
                (1170, 2532),
                (828, 1792),
                (750, 1334),
            },
        )
        scene = example()
        legacy = self.plan(scene)
        self.assertEqual(legacy["label"], "ПОСТАНОВКА")
        self.assertTrue(legacy["checks"]["labelEveryFrame"])
        self.assertEqual(viewport(DEVICES["original"], "off"), (720, 1600))
        self.assertFalse(any("typingFromMs" in e for e in legacy["events"]))
        for key, device in DEVICES.items():
            scene["output"].update(device=key, fps=60, showLabel=False)
            plan = self.plan(scene)
            out = plan["output"]
            self.assertEqual((out["width"], out["height"]), (device.width, device.height))
            self.assertLessEqual(
                abs(out.get("layoutHeight", 1600) - 720 * device.height / device.width), 0.5
            )
            self.assertEqual(plan["frameCount"], 180)
            self.assertEqual(plan["label"], "")
            self.assertFalse(plan["checks"]["labelEveryFrame"])

    def test_short_screen_with_keyboard_leaves_room_for_gifts(self):
        for name in ("live", "static", "floris"):
            doc = example(name)
            doc["output"].update(device="iphone-se-2", fps=60)
            out = self.plan(doc)["output"]
            self.assertEqual((out["layoutWidth"], out["layoutHeight"]), (1024, 1821))
            self.assertEqual((out["width"], out["height"]), (750, 1334))

    def test_peer_typing_leaves_insertions_and_outgoing_messages_alone(self):
        doc = example("iphone")
        self.assertEqual([e.get("typingFromMs") for e in self.plan(doc)["events"]], [None, 900, None])
        doc["output"]["typingMs"] = 10000
        self.assertEqual([e.get("typingFromMs") for e in self.plan(doc)["events"]], [None, 250, None])
        doc["selfId"] = "mira"
        self.assertEqual([e.get("typingFromMs") for e in self.plan(doc)["events"]], [None, None, 2950])
        doc["events"][0]["atMs"] = 75
        self.assertEqual(self.plan(doc)["events"][0]["typingFromMs"], 0)
        doc["events"][2]["atMs"] = 2950
        self.assertNotIn("typingFromMs", self.plan(doc)["events"][2])
        doc = example("floris")
        doc["output"]["typingMs"] = 10000
        for e in self.plan(doc)["events"]:
            if e["kind"] == "gift":
                self.assertNotIn("typingFromMs", e)
        doc = example()
        doc["participants"][1]["status"] = "typing"
        self.assertEqual(self.plan(doc)["participants"][1]["status"], "typing")

    def test_invalid_export_settings_are_rejected_before_capture(self):
        for name, value in [
            ("device", "phone"),
            ("device", 1),
            ("width", 99999),
            ("fps", 120),
            ("showLabel", 1),
            ("evenWidth", "yes"),
            ("typingMs", -1),
            ("typingMs", True),
            ("typingMs", 10001),
        ]:
            doc = example()
            doc["output"][name] = value
            self.problem(doc, "BAD_INPUT")

    def test_hidden_label_is_checked_at_both_native_locations(self):
        ref = reference_label()
        for width in (720, 1024):
            for point in [(216, 108), (width // 2 - 94, 8)]:
                frame = Image.new("RGB", (width, 1600), "#192632")
                check_label(frame, ref, 0, visible=False, legacy=False, presence=False)
                frame.paste(ref, point)
                for presence in (False, True):
                    with self.assertRaises(Problem) as e:
                        check_label(frame, ref, 0, visible=False, legacy=False, presence=presence)
                    self.assertEqual(e.exception.code, "LABEL_UNEXPECTED")

    def test_video_dimensions_and_fps_must_match_the_selected_model(self):
        plan = self.plan(example("iphone"))
        stream = {
            "codec_name": "h264",
            "codec_type": "video",
            "width": 1320,
            "height": 2868,
            "avg_frame_rate": "60/1",
            "r_frame_rate": "60/1",
        }
        probe = {"streams": [stream], "format": {"duration": "5.5", "format_name": "mp4"}}
        self.assertEqual(check_stream(probe, plan)["fps"], 60)
        with self.assertRaises(Problem):
            check_stream(probe, plan, indexed=True)
        stream.update(
            nb_frames="330",
            start_time="0.000",
            duration="5.500",
            codec_tag_string="avc1",
            pix_fmt="yuv420p",
        )
        self.assertEqual(check_stream(probe, plan, indexed=True)["fps"], 60)
        for key, invalid in (
            ("nb_frames", "N/A"),
            ("nb_frames", "0"),
            ("nb_frames", "329"),
            ("duration", "0"),
            ("duration", "5.45"),
            ("start_time", "0.100"),
            ("codec_tag_string", "mp4v"),
            ("pix_fmt", "yuv444p"),
        ):
            with self.assertRaises(Problem):
                check_stream({**probe, "streams": [{**stream, key: invalid}]}, plan, indexed=True)
        for changes in (
            {"width": 720, "height": 1600},
            {"avg_frame_rate": "30/1"},
            {"height": 1320, "width": 2868},
        ):
            with self.assertRaises(Problem):
                check_stream({**probe, "streams": [{**stream, **changes}]}, plan)

    def test_exact_grid(self):
        for fps in FPS:
            for ms in (*range(1100), 65_535, 2_147_483_647):
                k = first_frame(ms, fps)
                self.assertLessEqual(ms, k * 1000 // fps)
                self.assertGreater(ms, (k - 1) * 1000 // fps)

    def test_control_vectors(self):
        ref = json.loads((EXAMPLES / "floris.expected.json").read_bytes())
        scene = example("floris")
        for variant in ref["variants"]:
            scene["output"]["fps"] = variant["fps"]
            plan = self.plan(scene)
            self.assertEqual(plan["frameCount"], variant["frameCount"])
            self.assertEqual([r["id"] for r in plan["events"]], ref["eventIds"])
            self.assertEqual([r["localRowId"] for r in plan["events"]], ref["localRowIds"])
            self.assertEqual([r["atMs"] for r in plan["events"]], ref["showAtMs"])
            self.assertEqual([r["firstFrame"] for r in plan["events"]], variant["firstFrames"])
            self.assertEqual(plan["draftChanges"], ref["keyboard"]["draftChanges"])
            self.assertEqual(len(plan["keyboardFrames"]), 31)
            self.assertEqual(len({f["sha256"] for f in plan["keyboardFrames"]}), 6)
            self.assertEqual(plan["events"][6]["chatTime"], "19:07")

    def test_keyboard_rejects_bad_bindings_and_wrong_text(self):
        for refs in [["m1"], ["m2", "g1"], ["m2", "m6", "m4"], ["missing"], ["m2"]]:
            scene = example("floris")
            scene["keyboard"]["replyIds"] = refs
            self.problem(scene, "DRAFT_MISMATCH")
        scene = example("floris")
        scene["events"][3]["text"] = "спасибо"
        self.problem(scene, "DRAFT_MISMATCH", "/events/3/text")
        scene = example("floris")
        scene["keyboard"]["offsetMs"] = 401
        self.problem(scene, "DRAFT_MISMATCH", "/events/1/atMs")

    def test_static_graphemes_and_short_intervals(self):
        scene = example("static")
        scene["events"][1]["text"] = "е\u0301👩‍🚀"
        changes = self.plan(scene)["draftChanges"]
        self.assertEqual([c["text"] for c in changes], ["", "е\u0301", "е\u0301👩‍🚀", ""])
        self.assertEqual([c["cursorUtf16"] for c in changes], [0, 2, 7, 0])
        scene["keyboard"]["leadMs"] = 1
        self.problem(scene, "DRAFT_UNDERSAMPLED")
        scene["keyboard"]["leadMs"] = 3000
        self.problem(scene, "INVALID_TIMELINE")

    def test_single_legacy_capture(self):
        scene = example()
        scene["keyboard"] = {
            "mode": "replay",
            "asset": "floris-ru-single@1",
            "offsetMs": 300,
            "replyIds": ["m2"],
        }
        scene["events"][1]["text"] = "м"
        self.assertEqual([d["atMs"] for d in self.plan(scene)["draftChanges"]], [0, 800, 1500])

    @staticmethod
    def gift_scene(**fields):
        scene = example()
        event = {
            "id": "gift",
            "kind": "gift",
            "senderId": "mira",
            "atMs": 100,
            "chatTime": "19:00",
            "asset": "moon-demo@1",
        }
        scene["events"] = [{**event, **fields}]
        return scene

    def test_default_notice_depends_on_actual_asset_and_perspective(self):
        for asset, incoming, outgoing in (
            ("star-demo@1", "{sender} отправил(а) Вам подарок", "Вы отправили подарок"),
            (
                "moon-demo@1",
                "{sender} передал(а) Вам уникальный коллекционный подарок",
                "Вы передали уникальный коллекционный подарок",
            ),
        ):
            doc = self.gift_scene(asset=asset, caption="Привет!")
            for who, notice in (("sasha", incoming), ("mira", outgoing)):
                doc["selfId"] = who
                (event,) = self.plan(doc)["events"]
                self.assertNotIn("giftAction", event)
                self.assertEqual(
                    event["giftDisplay"],
                    {
                        "notice": notice,
                        "price": "",
                        "title": "",
                        "ribbon": "подарок",
                        "celebrate": True,
                    },
                )
                self.assertEqual(event["caption"], "Привет!")
                doc["events"][0]["giftAction"] = "auto"
                self.assertEqual(self.plan(doc)["events"][0]["giftDisplay"], event["giftDisplay"])
                del doc["events"][0]["giftAction"]

    def test_gift_actions_match_schema_and_validate_each_available_direction(self):
        actions = gift_actions()
        fields = scene_schema()["properties"]["events"]["items"]["properties"]
        self.assertEqual(fields["giftAction"]["enum"], ["auto", *actions])
        for key, rule in actions.items():
            for kind, asset in (("regular", "star-demo@1"), ("collectible", "moon-demo@1")):
                with self.subTest(key=key, kind=kind):
                    doc = self.gift_scene(asset=asset, giftAction=key)
                    event = doc["events"][0]
                    if rule.get("price"):
                        self.problem(doc, "BAD_INPUT", "/events/0/priceStars")
                        event["priceStars"] = 5021
                    if rule.get("channel"):
                        self.problem(doc, "BAD_INPUT", "/events/0/channel")
                        event["channel"] = "@news"
                    if rule.get("kind", kind) != kind:
                        self.problem(doc, "ASSET_INCOMPATIBLE", "/events/0/giftAction")
                        continue
                    for who, side in (("sasha", "in"), ("mira", "out")):
                        doc["selfId"] = who
                        display = self.plan(doc)["events"][0]["giftDisplay"]
                        template = display["notice"]
                        self.assertEqual(template, rule[side])
                        self.assertNotRegex(
                            re.sub(r"\{(sender|peer|gift|price|channel)\}", "", template), r"[{}]"
                        )
                        self.assertEqual("{price}" in template, bool(rule.get("price")))
                        self.assertEqual("{channel}" in template, bool(rule.get("channel")))
                        self.assertEqual(display["price"], "5 021 звезду" if rule.get("price") else "")
                        self.assertEqual(
                            display["celebrate"], key not in {"offer", "declined", "expired", "burned"}
                        )
                        expected = "продан" if (side == "out" and key == "sale") else "подарок"
                        self.assertEqual(display["ribbon"], "сожжён" if key == "burned" else expected)
                    if not rule.get("price"):
                        self.problem(
                            self.gift_scene(**{**event, "priceStars": 1}),
                            "BAD_INPUT",
                            "/events/0/priceStars",
                        )
                    event.pop("priceStars", None)
                    event["priceTon"] = "999999999.999999999"
                    if rule.get("price") == "either":
                        self.assertEqual(
                            self.plan(doc)["events"][0]["giftDisplay"]["price"], "999 999 999,999999999 TON"
                        )
                    else:
                        self.problem(doc, "BAD_INPUT", "/events/0/priceTon")

    def test_gift_amounts_are_formatted_without_floating_point_rounding(self):
        for value, expected in (
            ({"priceStars": 1}, "1 звезду"),
            ({"priceStars": 112}, "112 звёзд"),
            ({"priceStars": 1024}, "1 024 звезды"),
            ({"priceTon": "0.000000001"}, "0,000000001 TON"),
            ({"priceTon": "1000.010000000"}, "1 000,01 TON"),
        ):
            doc = self.gift_scene(giftAction="purchase", **value)
            self.assertEqual(self.plan(doc)["events"][0]["giftDisplay"]["price"], expected)

    def test_bad_gift_fields_identify_the_offending_property(self):
        for name, value in (
            ("giftAction", "sale"),
            ("channel", "@news"),
            ("priceStars", 1),
            ("priceTon", "1"),
        ):
            doc = example()
            doc["events"][0][name] = value
            self.problem(doc, "BAD_INPUT", f"/events/0/{name}")
        for value in (0, -1, "1", 1_000_000_000):
            self.problem(
                self.gift_scene(giftAction="sale", priceStars=value), "BAD_INPUT", "/events/0/priceStars"
            )
        for value in ("0", "0.00", "1.1\n", 1, "1,23", "1e2", "0.0000000001", "01", "1000000000"):
            self.problem(
                self.gift_scene(giftAction="sale", priceTon=value), "BAD_INPUT", "/events/0/priceTon"
            )
        for channel in ("", "  ", "x\n", "я" * 65):
            self.problem(
                self.gift_scene(giftAction="channel", channel=channel), "BAD_INPUT", "/events/0/channel"
            )
        self.problem(self.gift_scene(channel="@news"), "BAD_INPUT", "/events/0/channel")
        self.problem(
            self.gift_scene(giftAction="sale", priceStars=4, priceTon="1"),
            "BAD_INPUT",
            "/events/0/priceTon",
        )
        self.problem(self.gift_scene(giftAction="unknown"), "BAD_INPUT", "/events/0/giftAction")
        self.problem(self.gift_scene(giftDisplay={"notice": "Не из каталога"}), "BAD_INPUT")

    def test_control_gift_window_and_assets(self):
        scene = example("static")
        scene["events"].pop()
        scene["output"]["durationMs"] = 2800
        self.problem(scene, "MOTION_WINDOW_TOO_SHORT")
        scene = example("static")
        scene["events"][2]["asset"] = "generic-ru@1"
        self.problem(scene, "ASSET_INCOMPATIBLE")
        self.problem({**example("floris"), "purpose": "public-demo"}, "USAGE_DENIED")

    def test_cli_no_registry_or_jvm_for_read_operations(self):
        with tempfile.TemporaryDirectory() as folder:
            for cmd in ("validate", "plan"):
                target = io.StringIO()
                with redirect_stdout(target):
                    rc = main([cmd, str(EXAMPLES / "minimal.scene.json"), "--workspace", folder, "--json"])
                self.assertEqual(rc, 0)
                data = json.loads(target.getvalue())
                self.assertEqual(data["type"], "plan" if cmd == "plan" else "valid")
                if cmd == "plan":
                    self.assertEqual(Snapshot.freeze(data["plan"]).sha, data["planDigest"])
            self.assertFalse(any(Path(folder).iterdir()))
            invalid = Path(folder) / "bad.json"
            invalid.write_bytes(b'{"schema":"scene.v2"}')
            target = io.StringIO()
            with redirect_stdout(target):
                rc = main(["--workspace", folder, "render", str(invalid), "--key", "key", "--json"])
            self.assertEqual(rc, 2)
            self.assertIsNone(json.loads(target.getvalue())["jobId"])
            self.assertFalse((Path(folder) / "production").exists())

    def test_independent_libraries_produce_same_hash(self):
        with tempfile.TemporaryDirectory() as d:
            plans = []
            for path in (Path(d) / "one", Path(d) / "два"):
                repo = LocalMedia(path)
                for item in demo_materials(ROOT / "telegram-native-renderer-hd"):
                    repo.publish(item)
                plans.append(prepare(example("floris"), Catalog(repo)).plan)
            self.assertEqual(*plans)
            self.assertNotIn(str(d).encode(), plans[0].data)

    def test_no_infrastructure_imports_in_domain(self):
        # Video presets are also consumed by the Mini App. Apply the same purity
        # checks to this shared value module as to the domain that imports it.
        for file in [*(ROOT / "studio").glob("*/domain.py"), ROOT / "studio/video.py"]:
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Attribute):
                    self.assertNotIn(node.attr, {"now", "today", "utcnow"})
                if isinstance(node, ast.ImportFrom) and node.module == "datetime":
                    # Pure Gregorian calendar arithmetic is allowed. Wall clocks are not.
                    self.assertEqual([n.name for n in node.names], ["date"])
                    continue
                if isinstance(node, ast.Import):
                    names = [n.name for n in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                else:
                    continue
                for name in names:
                    self.assertNotIn(
                        name.split(".")[0],
                        {
                            "os",
                            "socket",
                            "sqlite3",
                            "pathlib",
                            "subprocess",
                            "datetime",
                            "time",
                            "urllib",
                            "PIL",
                        },
                    )
                    self.assertFalse(name.startswith("studio.adapters"))
                    if name.startswith("studio."):
                        shared = {"studio.errors", "studio.wire"}
                        if file.parent.name == "staging":
                            shared.add("studio.video")
                        self.assertIn(name, shared)
