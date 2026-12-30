"""Pure scene invariants and discrete media clock. No system time or I/O."""

from __future__ import annotations

from datetime import date

import regex

from studio.errors import Problem
from studio.video import DEVICES, viewport
from studio.wire import Snapshot

ENTER_MS = 250
MOTION_SAMPLES = 5
LABEL = "ПОСТАНОВКА"
DEFAULT_CHAT_DATE = "2025-12-25"  # The same fictional day as the original fixtures.
COMPILER = "studio-1.1"
TEXT_KEY = regex.compile(r"[а-яА-ЯёЁ\x20-\x7e₽€£¥¢№—–«»…•√π÷×¶∆°✓]")


def first_frame(ms: int, fps: int) -> int:
    return (ms * fps + 999) // 1000


def _unique(items: list[dict], section: str) -> set[str]:
    seen = set()
    for i, item in enumerate(items):
        if item["id"] in seen:
            raise Problem(
                "DUPLICATE_ID",
                "Идентификаторы должны быть уникальны.",
                field=f"/{section}/{i}/id",
                event=item["id"] if section == "events" else None,
            )
        seen.add(item["id"])
    return seen


def freeze_scenario(scene: dict) -> Snapshot:
    actors = _unique(scene["participants"], "participants")
    if scene["selfId"] not in actors:
        raise Problem("UNKNOWN_PARTICIPANT", "Неизвестный автор исходящих сообщений.", field="/selfId")
    events = scene["events"]
    _unique(events, "events")
    try:
        day = date.fromisoformat(scene.get("chatDate", DEFAULT_CHAT_DATE))
    except ValueError as exc:
        raise Problem("INVALID_TIMELINE", "Такой даты нет в календаре.", field="/chatDate") from exc
    midnight = (day - date(1970, 1, 1)).days * 86400
    output = scene["output"]
    duration, fps = output["durationMs"], output["fps"]
    count = first_frame(duration, fps)
    earliest, clock = 0, "00:00"
    for i, row in enumerate(events):
        path = f"/events/{i}/"
        if row["senderId"] not in actors:
            raise Problem(
                "UNKNOWN_PARTICIPANT", "Неизвестный отправитель.", field=path + "senderId", event=row["id"]
            )
        at = row["atMs"]
        if at < earliest or at + ENTER_MS > duration or first_frame(at, fps) >= count:
            raise Problem(
                "INVALID_TIMELINE",
                "Оставьте не менее 250 мс на вход каждой строки.",
                field=path + "atMs",
                event=row["id"],
            )
        if row["chatTime"] < clock:
            raise Problem(
                "INVALID_TIMELINE",
                "Время в чате не должно убывать.",
                field=path + "chatTime",
                event=row["id"],
            )
        hour, minute = map(int, row["chatTime"].split(":"))
        if not 0 < midnight + hour * 3600 + minute * 60 <= 2_147_483_647:
            raise Problem(
                "INVALID_TIMELINE",
                "Дата и время выходят за пределы времени сообщения Telegram.",
                field="/chatDate",
                event=row["id"],
            )
        earliest, clock = at + ENTER_MS, row["chatTime"]
        if row["kind"] == "gift" and first_frame(earliest, fps) + MOTION_SAMPLES > count:
            raise Problem(
                "MOTION_WINDOW_TOO_SHORT",
                "После входа подарка нужно минимум пять кадров.",
                field=path + "atMs",
                event=row["id"],
            )
    _bindings(scene)
    return Snapshot.freeze(scene)


def _bindings(scene: dict) -> list[tuple[int, dict]]:
    index = {e["id"]: (i, e) for i, e in enumerate(scene["events"])}
    result = []
    for pos, ref in enumerate(scene["keyboard"].get("replyIds", [])):
        item = index.get(ref)
        if (
            not item
            or item[1]["kind"] != "message"
            or item[1]["senderId"] != scene["selfId"]
            or (result and item[0] <= result[-1][0])
        ):
            raise Problem(
                "DRAFT_MISMATCH",
                "Выберите исходящие текстовые сообщения в порядке показа.",
                field=f"/keyboard/replyIds/{pos}",
                event=ref,
            )
        result.append(item)
    return result


# Frame ranges are [start of opening, fully open, start of closing). The editor
# uses the same discrete clock, including the first fully visible key press.
def _manual_windows(scene: dict) -> list[tuple[int, int, int]]:
    fps = scene["output"]["fps"]
    duration = scene["output"]["durationMs"]
    transition = first_frame(200, fps)
    windows = []
    for i, interval in enumerate(scene["keyboard"].get("intervals", [])):
        opening = first_frame(interval["openMs"], fps)
        full = opening + transition if opening else 0
        closing = first_frame(interval["closeMs"], fps)
        if (windows and opening <= windows[-1][2]) or closing <= full or interval["closeMs"] > duration:
            raise Problem(
                "INVALID_TIMELINE",
                "Проверьте границы показа клавиатуры и оставьте время на её открытие.",
                field=f"/keyboard/intervals/{i}",
            )
        windows.append((opening, full, closing))
    return windows


def _keyboard_motion(scene: dict, drafts: list[dict], windows: list, width: int) -> list[dict]:
    """Sparse native IME heights. Only changes during the 200 ms slides need storage."""
    mode = scene["keyboard"].get("visibility", "always")
    if mode == "always":
        return []
    fps = scene["output"]["fps"]
    count = first_frame(scene["output"]["durationMs"], fps)
    slide = first_frame(200, fps)
    height = (width * 505 + 360) // 720
    if mode == "typing":
        windows = []
        first = None
        for change in drafts:
            if change["text"]:
                if first is None:
                    first = change["pressFrame"]
                continue
            close = first_frame(change["atMs"], fps)
            if windows and first - windows[-1][2] <= 2 * slide:
                # A quick follow-up should not trigger a hide/show flicker.
                windows[-1] = (*windows[-1][:2], close)
            else:
                windows.append((max(0, first - slide), first if first >= slide else 0, close))
            first = None

    def ease(n: int, total: int) -> int:
        # Smoothstep with integer rounding, including both endpoints.
        return (2 * height * n**2 * (3 * total - 2 * n) + total**3) // (2 * total**3)

    levels = {0: 0}
    for i, (opening, full, closing) in enumerate(windows):
        for frame in range(opening, full):
            levels[frame] = ease(frame - opening, full - opening)
        levels[full] = height
        if closing >= count:
            continue
        next_open = windows[i + 1][0] if i + 1 < len(windows) else count - 1
        end = min(closing + slide, next_open)
        for frame in range(closing, end):
            levels[frame] = ease(end - frame, end - closing)
        levels[end] = 0
    track = []
    for frame, value in levels.items():
        if not track or track[-1]["height"] != value:
            track.append({"frame": frame, "height": value})
    return track


def _live_keyboard(scene: dict, emoji: frozenset[str], windows: list) -> list[dict]:
    """Keep the original send frame, even when the keyboard closes before sending."""
    fps = scene["output"]["fps"]
    keyboard = scene["keyboard"]
    overrides = keyboard.get("replySpeeds", {})
    for ref in overrides:
        if ref not in keyboard["replyIds"]:
            raise Problem(
                "DRAFT_MISMATCH",
                "Можно задать скорость только для выбранных исходящих сообщений.",
                field=f"/keyboard/replySpeeds/{ref}",
                event=ref,
            )
    changes = []
    for idx, row in _bindings(scene):
        text = row["text"]
        keys = regex.findall(r"\X", text)
        if not keys or any(key not in emoji and not TEXT_KEY.fullmatch(key) for key in keys):
            raise Problem(
                "KEY_UNAVAILABLE",
                "В сообщении есть символы, для которых нет клавиш FlorisBoard.",
                field=f"/events/{idx}/text",
                event=row["id"],
            )
        send = first_frame(row["atMs"], fps)
        previous = first_frame(scene["events"][idx - 1]["atMs"], fps) if idx else 0
        rate = overrides.get(row["id"], keyboard.get("keysPerSecond"))
        # A fixed speed reserves the entire interval, rounded up once per message.
        # Auto keeps the original adaptive timing of scenes without a speed.
        if rate:
            target = minimum = (fps * len(keys) + rate - 1) // rate
        else:
            target = first_frame(180 * len(keys) + 160, fps)
            minimum = 2 * len(keys)
        available_from, until = previous + 1, send
        if windows:
            # Use the last open interval between the previous event and this reply.
            # When closed early, the completed text waits in the composer until send.
            for _, full, closing in reversed(windows):
                if max(available_from, full) < min(send, closing):
                    available_from, until = max(available_from, full), min(send, closing)
                    break
            else:
                raise Problem(
                    "DRAFT_UNDERSAMPLED",
                    "Откройте клавиатуру между предыдущим событием и отправкой сообщения.",
                    field="/keyboard/intervals",
                    event=row["id"],
                )
        start = max(available_from, until - target)
        span = until - start
        if span < minimum:
            raise Problem(
                "DRAFT_UNDERSAMPLED",
                "Увеличьте паузу перед отправкой или выберите более быстрый набор."
                if rate
                else "Оставьте до отправки по два кадра на каждый символ.",
                field=f"/events/{idx}/atMs",
                event=row["id"],
            )
        # Timing counts whole keys. Both Android editors report UTF-16 offsets.
        end_index = cursor = 0
        for i, key in enumerate(keys):
            end_index += len(key)
            cursor += len(key.encode("utf-16-le")) // 2
            down = start + i * span // len(keys)
            end = start + (i + 1) * span // len(keys)
            hold = (end - down + 1) // 2
            # At slow speeds leave time between taps instead of simulating a long press.
            release = down + (min(hold, first_frame(100, fps)) if rate else hold)
            changes.append(
                {
                    "pressFrame": down,
                    "atMs": release * 1000 // fps,
                    "text": text[:end_index],
                    "cursorUtf16": cursor,
                }
            )
        changes.append({"atMs": row["atMs"], "text": "", "cursorUtf16": 0})
    return changes


def _keyboard(
    scene: dict, asset: dict | None, emoji: frozenset[str], windows: list
) -> tuple[list[dict], list[dict]]:
    kb = scene["keyboard"]
    if kb["mode"] == "off":
        return [], []
    if kb["mode"] == "live":
        return _live_keyboard(scene, emoji, windows), []
    fps = scene["output"]["fps"]
    metadata = asset["metadata"]
    bindings = _bindings(scene)
    replay = kb["mode"] == "replay"
    offset = kb.get("offsetMs", 0)
    if replay and len(metadata["bursts"]) != len(bindings):
        raise Problem("DRAFT_MISMATCH", "Число ответов не совпадает с записью.", field="/keyboard/replyIds")
    samples = [{"atMs": f["t_ms"] + offset, "sha256": f["sha256"]} for f in metadata["frames"]]
    if first_frame(samples[-1]["atMs"], fps) >= first_frame(scene["output"]["durationMs"], fps):
        raise Problem("INVALID_TIMELINE", "Кадры клавиатуры выходят за пределы сцены.", field="/keyboard")
    changes = [{"atMs": 0, "text": "", "cursorUtf16": 0}]

    def change(ms, text, event):
        prev = changes[-1]
        if text == prev["text"]:
            return
        if ms < prev["atMs"] or (
            len(changes) > 1 and first_frame(ms, fps) <= first_frame(prev["atMs"], fps)
        ):
            raise Problem(
                "DRAFT_UNDERSAMPLED",
                "Два изменения ввода попадают в один кадр.",
                field="/keyboard",
                event=event,
            )
        changes.append({"atMs": ms, "text": text, "cursorUtf16": len(text.encode("utf-16-le")) // 2})

    last_end = 0
    for pos, (idx, row) in enumerate(bindings):
        send, text, event = row["atMs"], row["text"], row["id"]
        if replay:
            burst = metadata["bursts"][pos]
            start = offset + burst["start_ms"]
            if text != burst["text"] or offset + burst["send_ms"] != send:
                field = "text" if text != burst["text"] else "atMs"
                raise Problem(
                    "DRAFT_MISMATCH",
                    "Текст или время реплики не совпадает с записью клавиатуры.",
                    field=f"/events/{idx}/{field}",
                    event=event,
                )
            values = [(offset + d["t_ms"], d["text"]) for d in burst["draft_events"]]
        else:
            lead = kb["leadMs"]
            start = send - lead
            clusters = regex.findall(r"\X", text)
            values = (
                (start + i * lead // len(clusters), text[: m.end()])
                for i, m in enumerate(regex.finditer(r"\X", text))
            )
        if start < last_end:
            raise Problem(
                "INVALID_TIMELINE",
                "Набор вышел за пределы сцены или перекрыл другой набор.",
                field="/keyboard",
                event=event,
            )
        for ms, value in values:
            change(ms, value, event)
        change(send, "", event)
        last_end = send
    return changes, samples


def references(scene: dict) -> dict[str, str]:
    refs = {e["asset"]: "gift" for e in scene["events"] if e["kind"] == "gift"}
    kb = scene["keyboard"]
    if kb["mode"] in ("static", "replay"):
        if kb["asset"] in refs:
            raise Problem(
                "ASSET_INCOMPATIBLE",
                "Подарок не может быть клавиатурой.",
                stage="assets",
                field="/keyboard/asset",
            )
        refs[kb["asset"]] = kb["mode"]
    return refs


def _gift_price(event: dict) -> str:
    # Preserve the fractional part of a TON amount without a floating-point conversion.
    if "priceTon" in event:
        whole, _, fraction = event["priceTon"].partition(".")
        decimal = fraction.rstrip("0")
        amount = f"{int(whole):,}".replace(",", " ") + ("," + decimal if decimal else "")
        return amount + " TON"
    if "priceStars" not in event:
        return ""
    n = event["priceStars"]
    word = "звёзд"
    if n % 100 not in range(11, 15):
        if n % 10 == 1:
            word = "звезду"
        elif n % 10 in (2, 3, 4):
            word = "звезды"
    return f"{n:,} {word}".replace(",", " ")


def _gift_display(event: dict, kind: str, outgoing: bool, actions: dict) -> dict:
    action = event.get("giftAction", "auto")
    if action == "auto":
        action = "transfer" if kind == "collectible" else "send"
    rule = actions[action]
    if rule.get("kind", kind) != kind:
        raise Problem(
            "ASSET_INCOMPATIBLE",
            "Выберите событие, доступное для этого типа подарка.",
            field=f"/events/{event['localRowId'] - 1}/giftAction",
            event=event["id"],
        )
    # The adapter resolves {gift} from the verified public listing, even for
    # older sealed asset revisions that did not store an edition in metadata.
    return {
        "notice": rule["out" if outgoing else "in"],
        "price": _gift_price(event),
        "title": rule.get("outTitle" if outgoing else "inTitle", rule.get("title", "")),
        "ribbon": rule.get("outRibbon" if outgoing else "inRibbon", rule.get("ribbon", "подарок")),
        "celebrate": rule.get("celebrate", True),
    }


def compile_plan(
    revision: Snapshot, bundle: Snapshot, emoji: frozenset[str], gift_actions: dict
) -> Snapshot:
    scene = revision.read()
    assets = bundle.read()["assets"]
    by_ref = {a["ref"]: a for a in assets}
    keyboard = scene["keyboard"]
    windows = _manual_windows(scene)
    drafts, samples = _keyboard(scene, by_ref.get(keyboard.get("asset")), emoji, windows)
    output = scene["output"]
    fps = output["fps"]
    device = DEVICES[output.get("device", "original")].for_export(output.get("evenWidth", False))
    show_label = output.get("showLabel", True)
    width, height = viewport(device, "off" if keyboard.get("visibility") == "hidden" else keyboard["mode"])
    keyboard_motion = _keyboard_motion(scene, drafts, windows, width)
    events = [
        {**e, "localRowId": i + 1, "firstFrame": first_frame(e["atMs"], fps)}
        for i, e in enumerate(scene["events"])
    ]
    for row in events:
        if row["kind"] == "gift":
            row["giftDisplay"] = _gift_display(
                row, by_ref[row["asset"]]["kind"], row["senderId"] == scene["selfId"], gift_actions
            )
    # A typing interval cannot cover an earlier insertion or a gift. Only the
    # participant on the other side of the current perspective can be typing.
    lead = output.get("typingMs", 0)
    if lead:
        earliest = 0
        for row in events:
            if row["kind"] == "message" and row["senderId"] != scene["selfId"] and row["atMs"] > earliest:
                row["typingFromMs"] = max(earliest, row["atMs"] - lead)
            earliest = row["atMs"] + ENTER_MS
    return Snapshot.freeze(
        {
            "schema": "render-plan.v1",
            "compiler": COMPILER,
            "chatDate": scene.get("chatDate", DEFAULT_CHAT_DATE),
            "sceneId": scene["id"],
            "sceneDigest": revision.sha,
            "bundleDigest": bundle.sha,
            "purpose": scene["purpose"],
            "participants": scene["participants"],
            "selfId": scene["selfId"],
            "label": LABEL if show_label else "",
            "output": {
                **output,
                "width": device.width,
                "height": device.height,
                **(
                    {"layoutWidth": width, "layoutHeight": height} if (width, height) != (720, 1600) else {}
                ),
                "codec": "h264",
                "audioStreams": 0,
            },
            "frameCount": first_frame(output["durationMs"], fps),
            "enterMs": ENTER_MS,
            "events": events,
            "keyboard": keyboard,
            **({"keyboardInsets": keyboard_motion} if keyboard_motion else {}),
            "draftChanges": drafts,
            "keyboardFrames": samples,
            "assets": assets,
            "checks": {"labelEveryFrame": show_label, "minMotionSamples": MOTION_SAMPLES},
        }
    )
