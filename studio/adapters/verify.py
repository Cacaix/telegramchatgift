"""Independent, streaming checks over decoded output. No asserts in acceptance code."""

from __future__ import annotations

import base64
import json
import os
import selectors
import subprocess as sp
import time
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat

from studio.errors import Problem
from studio.wire import Snapshot, digest

from .native import environment, process

LABEL_BOX = (216, 108, 404, 140)
LABEL_SHA = "c70d9a9c00847d57b79f074b7332dc860b4d3af38913e80850a8ce224f9a6a4c"
LEGACY_BOX = (252, 108, 440, 140)
LEGACY_SHA = "6457da0ea79b1ac25f32c77bbea13573e659fe6080473bc2e688ce32eb41ad7c"


def fail(message, code="VIDEO_INVALID", *, event=None):
    raise Problem(code, message, event=event, stage="verify", exit_code=4)


def reference_label(*, legacy=False) -> Image.Image:
    name = "label.gray" if legacy else "chat-activity-label.gray"
    try:
        data = (Path(__file__).resolve().parents[1] / "resources" / name).read_bytes()
    except OSError:
        fail("Нет эталона пометки.", "CHECK_UNAVAILABLE")
    if digest(data) != (LEGACY_SHA if legacy else LABEL_SHA):
        fail("Эталон пометки изменён.", "CHECK_UNAVAILABLE")
    return Image.frombytes("L", (188, 32), data)


def label_error(frame: Image.Image, ref: Image.Image, *, legacy=False, presence=False) -> float:
    center = frame.width // 2
    box = (center - 94, 8, center + 94, 40) if presence else LABEL_BOX
    actual = frame.crop(LEGACY_BOX if legacy else box).convert("L")
    # Compare each letter band as well as the entire subtitle. A replacement
    # colored bar, blank frame or an erased part of the text must not pass.
    diff = ImageChops.difference(actual, ref)
    return max(ImageStat.Stat(diff.crop((x, 0, x + 16, 32))).mean[0] for x in range(0, 173, 12))


def check_label(frame, ref, index, *, visible, legacy, presence):
    error = label_error(frame, ref, legacy=legacy, presence=presence)
    if visible:
        if error > 14:
            fail(f"В кадре {index} не подтверждена пометка «ПОСТАНОВКА».", "LABEL_MISSING")
        return error
    # Hidden is an explicit choice. Detect a leaked stamp in either of its
    # locations, including a subtitle restored by the native view mid-animation.
    if error <= 14 or label_error(frame, ref, presence=not presence) <= 14:
        fail(f"В кадре {index} осталась скрытая пометка «ПОСТАНОВКА».", "LABEL_UNEXPECTED")
    return 0


def check_stream(probe, plan, *, indexed=False):
    try:
        tracks = probe["streams"]
        video = tracks[0]
        output = plan["output"]
        fps = output["fps"]
        duration = Fraction(probe["format"]["duration"])
        expected = Fraction(plan["frameCount"], fps)
        ok = (
            len(tracks) == 1
            and video["codec_name"] == "h264"
            and video["codec_type"] == "video"
            and (video["width"], video["height"]) == (output["width"], output["height"])
            and Fraction(video["avg_frame_rate"]) == fps
            and Fraction(video["r_frame_rate"]) == fps
            and "mp4" in probe["format"]["format_name"].split(",")
            and abs(duration - expected) <= Fraction(1, fps)
        )
        if indexed:
            # Fragmented MP4 can decode perfectly while its initial sample table
            # reports zero frames. Check metadata independently of the decode pass.
            ok = (
                ok
                and int(video["nb_frames"]) == plan["frameCount"]
                and Fraction(video["start_time"]) == 0
                and abs(Fraction(video["duration"]) - expected) <= Fraction(1, 1000)
                and video["codec_tag_string"] == "avc1"
                and video["pix_fmt"] == ("yuv444p" if output["width"] % 2 else "yuv420p")
            )
    except (KeyError, TypeError, IndexError, ValueError, ZeroDivisionError):
        ok = False
    if not ok:
        fail("Видеодорожки, частота, размер или длительность расходятся с планом.")
    return {
        "container": "mp4",
        "width": output["width"],
        "height": output["height"],
        "codec": "h264",
        "fps": fps,
        "durationMs": round(duration * 1000),
        "audioStreams": 0,
    }


def _viewport(output):
    return output.get("layoutWidth", 720), output.get("layoutHeight", 1600)


def check_observations(stats: dict, snapshot: Snapshot):
    plan = snapshot.read()
    rows = plan["events"]
    width, height = _viewport(plan["output"])
    expected = [
        (
            e["id"],
            e["localRowId"],
            e["firstFrame"],
            e["senderId"] == plan["selfId"],
            "ChatMessageCell" if e["kind"] == "message" else "ChatActionCell",
        )
        for e in rows
    ]
    actual = [
        (e["id"], e["localRowId"], e["firstFrame"], e["outgoing"], e["component"]) for e in stats["events"]
    ]
    drafts = [{"atMs": d["atMs"], "cursorUtf16": d["cursorUtf16"]} for d in plan["draftChanges"]]
    if plan["keyboard"]["mode"] == "live":
        track = plan.get("keyboardInsets", [])
        observed = stats.get("keyboardInsets", [])
        if len(observed) != len(track):
            fail("Не все движения клавиатуры попали в видео.")
        for step, actual_inset in zip(track, observed, strict=True):
            top = height - 48 - step["height"]
            if (
                actual_inset.get("frame") != step["frame"]
                or actual_inset.get("height") != step["height"]
                or not top - 48 <= actual_inset.get("composerBottom", 0) <= top
            ):
                fail("Поле ввода не совпало с положением клавиатуры.")
        final_height = track[-1]["height"] if track else (width * 505 + 360) // 720
        if (
            stats.get("imeCommits") != sum("pressFrame" in d for d in plan["draftChanges"])
            or stats.get("keyboardTop") != height - final_height - 48
        ):
            fail("FlorisBoard не подтвердила нажатия и ввод в поле Telegram.")
    media = [{k: a[k] for k in ("ref", "kind", "files")} for a in plan["assets"]]
    if (
        expected != actual
        or stats["planDigest"] != snapshot.sha
        or stats["frames"] != plan["frameCount"]
        or stats["missed"] != 0
        or stats["drafts"] != drafts
        or stats["assets"] != media
        or stats["animatorMs"] != plan["enterMs"]
        or stats["pixelFormat"] != "bgra"
        or stats["animator"] != "ChatListItemAnimator"
        or stats["composer"] != "ChatActivityEnterView"
    ):
        fail("Наблюдения нативного хоста не совпали с планом.")
    if plan["compiler"] == "studio-1.1":
        samples = stats["animationSamples"]
        if (
            stats["schema"] != "native-observations.v2"
            or stats["screen"] != "org.telegram.ui.ChatActivity"
            or stats["rootView"] != "org.telegram.ui.ChatActivity$ChatActivityFragmentView"
            or stats["adapter"] != "org.telegram.ui.ChatActivity$ChatActivityAdapter"
            or stats["chatDate"] != plan["chatDate"]
            or not 0 < stats["composerBottom"] <= stats["keyboardTop"] <= height
            or len(samples) != len(rows)
            or any(type(n) is not int or n < 1 for n in samples)
        ):
            fail("Не подтверждены штатный экран чата, его геометрия или анимации.")
    elif plan["compiler"] != "studio-1.0":
        fail("Неизвестная версия плана.")
    if {r["id"] for r in rows if r["kind"] == "gift"} != set(stats["gifts"]):
        fail("Неполный список областей подарков.")


def _thumbnail(value):
    pixels = base64.b64decode(value, validate=True)
    if len(pixels) != 24 * 24:
        fail("Некорректная миниатюра модели подарка.")
    return Image.frombytes("L", (24, 24), pixels)


def _distinct(previous, current):
    # Stationary cards use the original full-image thresholds. During a short
    # scroll a glint or an edge may be the only moving part. Require a change
    # in the SAME area of the model, the Android screen and the decoded MP4.
    tracked = current[2] is not None
    limits = (2.0, 1.3, 2.0) if tracked else (2.0, 1.3)
    diffs = [ImageChops.difference(previous[i], current[i]) for i in range(len(limits))]
    if all(ImageStat.Stat(d).rms[0] > t for d, t in zip(diffs, limits, strict=True)):
        return True
    if tracked:
        for x in range(0, 24, 8):
            for y in range(0, 24, 8):
                box = (x, y, x + 8, y + 8)
                if all(ImageStat.Stat(d.crop(box)).rms[0] > t for d, t in zip(diffs, limits, strict=True)):
                    return True
    return False


class Motion:
    """Track only the artwork rectangle, in local card coordinates."""

    def __init__(self, stats, plan):
        self.by_frame = defaultdict(list)
        self.samples = {name: [] for name in stats["gifts"]}
        self.minimum = plan["checks"]["minMotionSamples"]
        for name, entries in stats["gifts"].items():
            e = next(row for row in plan["events"] if row["id"] == name)
            last = -1
            # A rapidly scrolled gift may never settle on screen. Only allow
            # earlier crops with evidence from the original Lottie bitmap.
            tracking = bool(entries and "modelLuma" in entries[0])
            earliest = e["atMs"] + (0 if tracking else plan["enterMs"])
            for sample in entries:
                k = sample["frame"]
                if (
                    k <= last
                    or k >= plan["frameCount"]
                    or k * 1000 // plan["output"]["fps"] < earliest
                    or ("modelLuma" in sample) != tracking
                ):
                    fail("Некорректный момент проверки подарка.")
                last = k
                self.by_frame[k].append((name, sample))

    def observe(self, frame, image):
        for name, sample in self.by_frame.get(frame, ()):
            x, y, w, h = (sample[k] for k in ("x", "y", "w", "h"))
            if x < 0 or y < 0 or min(w, h) < 24 or x + w > image.width or y + h > image.height:
                fail("Область модели вне кадра.")
            actual = (
                image.crop((x, y, x + w, y + h)).resize((24, 24), Image.Resampling.BILINEAR).convert("L")
            )
            native = _thumbnail(sample["luma"])
            model = _thumbnail(sample["modelLuma"]) if "modelLuma" in sample else None
            self.samples[name].append((native, actual, model))

    def finish(self):
        results = {}
        for name, samples in self.samples.items():
            selected = []
            for sample in samples:
                if all(_distinct(prior, sample) for prior in selected):
                    selected.append(sample)
            if len(selected) < self.minimum:
                fail("Не подтверждено движение модели подарка.", "MOTION_MISSING", event=name)
            # Compression changes colors. Compare signed changes relative to the
            # same card's first sample to reject unrelated or frozen motion.
            origin, decoded, _ = selected[0]
            alignments = []
            for ref, actual, _ in selected[1:]:
                a = [a - b for a, b in zip(ref.tobytes(), origin.tobytes(), strict=True)]
                b = [a - b for a, b in zip(actual.tobytes(), decoded.tobytes(), strict=True)]
                norm = (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5
                alignments.append(sum(x * y for x, y in zip(a, b, strict=True)) / norm if norm else 0)
            aligned = sum(c > 0.42 for c in alignments)
            if aligned < self.minimum - 1:
                fail("Движение модели не совпадает с нативной отрисовкой.", "MOTION_MISSING", event=name)
            results[name] = {"distinct": len(selected), "aligned": aligned + 1}
        return results or "not_applicable"


def _contact_indices(plan):
    fps, count = plan["output"]["fps"], plan["frameCount"]
    goals = {0, count - 1}
    for e in plan["events"]:
        goals.add(min(count - 1, e["firstFrame"] + (fps * 3 + 9) // 10))
        if "typingFromMs" in e:
            start = (e["typingFromMs"] * fps + 999) // 1000
            goals.add((start + e["firstFrame"]) // 2)
        if e["kind"] == "gift":
            goals.add(min(count - 1, e["firstFrame"] + fps // 8))
    for d in plan["draftChanges"]:
        if d["text"]:
            goals.add((d["atMs"] * fps + 999) // 1000)
    ordered = sorted(goals)
    if len(ordered) > 16:
        ordered = [ordered[round(i * (len(ordered) - 1) / 15)] for i in range(16)]
    return ordered


def _frames(stream, timeout, width, height):
    size = width * height * 3
    deadline = time.monotonic() + timeout
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        while True:
            data = bytearray()
            while len(data) < size:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    fail("Истекло время декодирования.", "STAGE_TIMEOUT")
                chunk = os.read(stream.fileno(), min(262144, size - len(data)))
                if not chunk:
                    if data:
                        fail("Декодирован неполный кадр.")
                    return
                data.extend(chunk)
            yield Image.frombytes("RGB", (width, height), bytes(data))


class OutputVerifier:
    def __init__(self, host):
        self.host = host

    def verify(
        self,
        folder: Path,
        snapshot: Snapshot,
        observations: dict,
        lease: int,
        *,
        contact=True,
        indexed=False,
    ):
        folder = folder.resolve()
        plan = snapshot.read()
        file = folder / "video.mp4"
        tmp = folder.parent
        legacy = plan["compiler"] == "studio-1.0"
        output = plan["output"]
        width, height = _viewport(output)
        label = reference_label(legacy=legacy)
        visible = output.get("showLabel", True)
        presence = bool(output.get("typingMs")) or any(
            p.get("status") and p["id"] != plan["selfId"] for p in plan.get("participants", [])
        )
        try:
            check_observations(observations, snapshot)
            motion = Motion(observations, plan)
            probe = sp.run(
                [
                    self.host.guard,
                    self.host.ffprobe,
                    "-v",
                    "error",
                    "-show_streams",
                    "-show_format",
                    "-of",
                    "json",
                    file,
                ],
                stdout=sp.PIPE,
                stderr=sp.DEVNULL,
                timeout=30,
                env=environment(tmp),
                check=True,
                pass_fds=(lease,),
            )
            video = check_stream(json.loads(probe.stdout), plan, indexed=indexed)
            goals = _contact_indices(plan)
            columns = min(len(goals), 4)
            thumb = round(216 * height / width)
            row_height = thumb + 26
            sheet = Image.new(
                "RGB", (columns * 216, ((len(goals) + columns - 1) // columns) * row_height), "#101722"
            )
            draw = ImageDraw.Draw(sheet)
            # Compare labels and artwork in Telegram's logical coordinates, after
            # checking that the actual encoded track has the exact selected size.
            scale = ["-vf", f"scale={width}:{height}:flags=area"] if video["width"] != width else []
            command = [
                self.host.guard,
                self.host.ffmpeg,
                "-loglevel",
                "error",
                "-xerror",
                "-nostdin",
                "-threads",
                "2",
                "-i",
                file,
                "-map",
                "0:v:0",
                *scale,
                "-vsync",
                "0",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "pipe:1",
            ]
            peak = 0
            count = 0
            with process(
                command, stage="verify", cwd=folder, tmp=tmp, stdout=sp.PIPE, inherited=(lease,)
            ) as decoder:
                for i, frame in enumerate(
                    _frames(decoder.stdout, self.host.render_timeout(output), width, height)
                ):
                    value = check_label(frame, label, i, visible=visible, legacy=legacy, presence=presence)
                    peak = max(value, peak)
                    motion.observe(i, frame)
                    if contact and i in goals:
                        k = goals.index(i)
                        x, y = k % columns * 216, k // columns * row_height
                        sheet.paste(
                            frame.resize((216, thumb), Image.Resampling.LANCZOS),
                            (x, y),
                        )
                        draw.text(
                            (x + 8, y + thumb + 5), f"#{i}   {i * 1000 // video['fps']} ms", fill="white"
                        )
                    count += 1
                if decoder.wait(timeout=10) or count != plan["frameCount"]:
                    fail("Число декодированных кадров не соответствует плану.")
            result = {
                "video": {**video, "frames": count},
                "labelFrames": count if visible else 0,
                "labelPeakMilli": round(peak * 1000),
                "giftMotion": motion.finish(),
                "contactFrames": goals,
                "manualReview": "pending",
                "automatic": "passed",
            }
            if contact:
                sheet.save(folder / "contact.png")
            return result
        except sp.TimeoutExpired:
            fail("Истекло время проверки файла.", "STAGE_TIMEOUT")
        except (ValueError, KeyError, TypeError, sp.CalledProcessError, StopIteration, IndexError):
            fail("Ошибка декодирования или неполный протокол проверки.")
