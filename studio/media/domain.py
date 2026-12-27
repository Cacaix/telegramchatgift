"""Policy and compatibility invariants shared by import, planning and release."""

from __future__ import annotations

import re
from itertools import pairwise

from studio.errors import Problem

ASSET_REF = re.compile(r"[a-z][a-z0-9_-]{0,63}@[1-9][0-9]{0,63}")
BOT = "telegram-bot-api-readonly"
MIRROR = "public-third-party-mirror-private-demo"
DEMO = "synthetic-fixture"
MAX_TGS = 262_144
MAX_LOTTIE = 4_194_304
MAX_FILE = 8 * 1024 * 1024


def check(condition, message, code="ASSET_INCOMPATIBLE", field="/asset"):
    if not condition:
        raise Problem(code, message, stage="assets", field=field)


def validate_ref(ref: str):
    check(
        isinstance(ref, str) and ASSET_REF.fullmatch(ref),
        "Ожидается имя ресурса и версия, например moon@1.",
    )


def bot_limits(raw_size: int, decoded_size: int, stars: int | None):
    check(0 < raw_size <= MAX_TGS, "Размер TGS превышает 262 144 байта.")
    check(0 < decoded_size <= MAX_LOTTIE, "Размер JSON превышает 4 194 304 байта.")
    if stars is not None:
        check(type(stars) is int and 1 <= stars <= 100_000, "Ожидается цена от 1 до 100 000 Stars.")


def authorize(revision: dict, expected: str, purpose: str, permitted: list[str]):
    ref = revision["ref"]
    check(
        revision["kind"] in (("regular", "collectible") if expected == "gift" else (expected,)),
        "Вид материала не подходит для этой операции.",
        field=ref,
    )
    check(
        purpose in revision["purposes"] and purpose in permitted,
        "Использование этой версии для выбранной цели запрещено.",
        "USAGE_DENIED",
        ref,
    )


def check_bursts(manifest: dict) -> list:
    bursts = manifest["bursts"]
    trace = []
    end = -1
    phrases = set()
    check(1 <= len(bursts) <= 16, "Недопустимое число групп ввода.")
    for b in bursts:
        start, send, text = b["start_ms"], b["send_ms"], b["text"]
        seq = b["draft_events"]
        check(
            type(start) is int
            and type(send) is int
            and end < start < send <= manifest["duration_ms"]
            and 2 <= len(seq) <= 40
            and seq[0] == {"t_ms": start, "text": ""}
            and text not in phrases
            and bool(text),
            "Неверные границы группы ввода.",
        )
        for prev, cur in pairwise(seq):
            check(
                type(cur["t_ms"]) is int
                and prev["t_ms"] < cur["t_ms"] <= send - 250
                and isinstance(cur["text"], str)
                and cur["text"].startswith(prev["text"])
                and len(cur["text"]) > len(prev["text"]),
                "Нарушена последовательность черновиков.",
            )
        check(seq[-1]["text"] == text, "Черновик не совпадает с исходящей репликой.")
        trace.extend(seq)
        phrases.add(text)
        end = send
    check(2 <= len(trace) <= 60 and trace == manifest["draft_events"], "Группы расходятся с трассой ввода.")
    return bursts
