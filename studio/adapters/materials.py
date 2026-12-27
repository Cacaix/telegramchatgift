"""Convert reviewed, local Telegram and IME manifests into a sealed revision."""

from __future__ import annotations

import gzip
import json
import re
import zlib
from dataclasses import dataclass
from io import BytesIO
from itertools import pairwise
from pathlib import Path

from PIL import Image

from studio.errors import Problem
from studio.media.domain import (
    BOT,
    DEMO,
    MAX_FILE,
    MAX_LOTTIE,
    MAX_TGS,
    MIRROR,
    bot_limits,
    check,
    check_bursts,
    validate_ref,
)
from studio.wire import canonical, digest, parse

PIN = "2e82060251897226c0739b9f52d1d051b02305fb"
SAFE_FILE = re.compile(r"(?:frames/)?[a-zA-Z0-9][a-zA-Z0-9_.-]{1,140}")
STAGED = "STAGED DEMO — NOT AN ACTUAL TRANSACTION"


def local_file(root: Path, name: str, limit: int) -> bytes:
    check(
        isinstance(name, str) and (SAFE_FILE.fullmatch(name) or name == "original-evidence/trace.json"),
        "Недопустимый путь к материалу.",
    )
    candidate = root / name
    check(
        not candidate.is_symlink()
        and not candidate.parent.is_symlink()
        and candidate.resolve().is_relative_to(root.resolve()),
        "Файл вне каталога материала.",
        "ASSET_CORRUPT",
    )
    check(candidate.is_file(), "Файл материала отсутствует.", "ASSET_MISSING")
    with candidate.open("rb") as f:
        data = f.read(limit + 1)
    check(0 < len(data) <= limit, "Размер материала вне ограничений профиля.")
    return data


@dataclass(frozen=True)
class Material:
    revision: dict
    blobs: dict[str, bytes]


def _image(data: bytes, geometry=None):
    with Image.open(BytesIO(data)) as im:
        if geometry:
            check(
                im.format == "PNG" and im.size == geometry and im.n_frames == 1,
                "Неверная геометрия PNG клавиатуры.",
            )
            check(
                im.convert("RGBA").getchannel("A").getextrema() == (255, 255),
                "Клавиатура содержит прозрачные пиксели.",
            )
        else:
            check(im.format in ("PNG", "WEBP") and max(im.size) <= 1024, "Неверный формат узора.")
            im.load()


def regular_catalog():
    path = Path(__file__).resolve().parents[1] / "resources/regular-gifts.json"
    return {entry["id"]: entry for entry in json.loads(path.read_bytes())}


def collectible_catalog():
    path = Path(__file__).resolve().parents[1] / "resources/collectible-gifts.json"
    return {entry["link"]: entry for entry in json.loads(path.read_bytes())}


def _public_gift(m, evidence, kind):
    check(
        m.get("private_demo_only") is True
        and m.get("commercial_rights_claimed") is False
        and not m.get("test_only")
        and evidence.get("live_authenticated_api_used") is False
        and "No rights claimed" in evidence.get("rights_caveat", ""),
        "Материалы открытого каталога доступны только в частных сценах.",
        "USAGE_DENIED",
    )
    if kind == "regular":
        gift_id = evidence.get("catalog_gift_id")
        item = regular_catalog().get(gift_id)
        check(
            item
            and item["name"] == m["title"]
            and item["stars"] == m["stars"]
            and item["sha256"] == m["animation"]["sha256"]
            and m["animation"]["catalog_asset_url"] == f"https://api.changes.tg/original/{gift_id}.tgs",
            "Анимация, название или цена отличаются от проверенного каталога.",
            "ASSET_CORRUPT",
        )
    else:
        reference = evidence["public_reference"]
        pinned = collectible_catalog().get(reference)
        if pinned:
            check(
                m["animation"]["sha256"] == pinned["animation"]
                and m["pattern"]["sha256"] == pinned["pattern"]
                and m["backdrop"] == pinned["colors"]
                and evidence["verified_public_visual_attributes"] == pinned["attributes"],
                "Модель, узор или палитра не совпадают с проверенной карточкой.",
                "ASSET_CORRUPT",
            )
        check(
            re.fullmatch(r"https://t\.me/nft/[A-Za-z0-9]{1,64}-[1-9][0-9]{0,9}", reference)
            and m["animation"]["catalog_asset_url"] == reference
            and re.fullmatch(
                r"https://api\.changes\.tg/symbol/[a-z0-9-]+/[A-Za-z0-9_%'.()-]+\.tgs",
                m["pattern"]["catalog_asset_url"],
            )
            and all(
                isinstance(value, str) and 0 < len(value) <= 128
                for value in (m["model_name"], m["pattern_name"], m["backdrop"]["name"])
            )
            and "center_color" in m["backdrop"],
            "Неполные данные коллекционного подарка.",
        )


def _strict_tgs(raw):
    try:
        from gift_importer.media import ImportFailure, decode_lottie
    except ImportError as exc:
        raise Problem("IMPORTER_UNAVAILABLE", "Установите telegram-gift-importer.", stage="assets") from exc
    try:
        return decode_lottie(raw)[0]
    except (ImportFailure, zlib.error, RecursionError) as exc:
        raise Problem("ASSET_CORRUPT", "Неподдерживаемая структура TGS.", stage="assets") from exc


class _Reader:
    def __init__(self, source):
        self.source = source
        self.files = {}
        self.blobs = {}

    def add(self, name, role, data):
        sha = digest(data)
        description = {"path": name, "role": role, "sha256": sha, "size": len(data)}
        check(name not in self.files or self.files[name] == description, "Две роли используют один путь.")
        self.files[name] = description
        self.blobs[sha] = data
        return sha

    def read(self, record, role, limit=MAX_FILE):
        path = record["path"]
        check(isinstance(path, str) and SAFE_FILE.fullmatch(path), "Недопустимый путь к материалу.")
        check(
            type(record["size"]) is int and 0 < record["size"] <= limit, "Размер вне ограничений профиля."
        )
        data = self.blobs[self.files[path]["sha256"]] if path in self.files else self.source(path, limit)
        check(
            len(data) == record["size"] and digest(data) == record["sha256"],
            "Размер или хеш материала не совпадает.",
            "ASSET_CORRUPT",
        )
        self.add(path, role, data)
        return data

    def keyboard(self, m):
        motion = m["schema"] == "telegram-demo-ime-motion/v1"
        check(m["demo_only"] is True and m["static_layer"] is (not motion), "Неверный режим клавиатуры.")
        if motion:
            source = m["source"]
            check(
                m["kind"] == "florisboard-original-ui"
                and m["provenance"] == "florisboard-original-compose"
                and m["label"] == "STAGED DEMO — ORIGINAL FLORISBOARD CAPTURE"
                and m["actual_dispatcher_event_trace"] is True
                and source["commit"] == PIN
                and source["release"] == "v0.5.2"
                and source["license"] == "Apache-2.0"
                and 200 <= m["duration_ms"] <= 10000
                and 2 <= len(m["frames"]) <= 600,
                "Неподдерживаемая версия записи FlorisBoard.",
            )
            evidence = self.source("original-evidence/trace.json", 1024 * 1024)
            check(digest(evidence) == m["capture_evidence_sha256"], "Неверный хеш трассы.", "ASSET_CORRUPT")
            trace = parse(evidence)
            check(
                trace["source_commit"] == PIN
                and trace["event_trace_verified"] is True
                and all(trace[k] == m[k] for k in ("draft_events", "width_px", "height_px", "duration_ms"))
                and [(f["t_ms"]) for f in trace["frames"]] == [f["t_ms"] for f in m["frames"]]
                and trace.get("bursts") == m.get("bursts"),
                "Запись не соответствует трассе.",
            )
            frames, size = m["frames"], m
        else:
            check(
                m["schema"] == "telegram-demo-ime/v1"
                and m["static_layer"] is True
                and m["label"] == "STAGED DEMO — STATIC KEYBOARD LAYER"
                and (m["kind"], m["provenance"])
                in (
                    ("generic-static", "synthetic-demo"),
                    ("gboard-static-crop", "user-authorized-keyboard-crop"),
                )
                and m["asset"]["mime"] == "image/png",
                "Нужна проверенная статическая клавиатура.",
            )
            size = m["asset"]
            frames = [{**size, "t_ms": 0}]
        w, h = size["width_px"], size["height_px"]
        nav = m["navigation"]
        check(
            type(w) is int
            and type(h) is int
            and 300 <= w <= 2048
            and (100 if motion else 120) <= h <= 2048
            and type(nav["included_in_crop"]) is bool
            and 0 <= nav["reference_bottom_px"] < h
            and round(720 * h / w) + (0 if nav["included_in_crop"] else 48) <= 880,
            "Недопустимые границы клавиатуры.",
        )
        prev, seen = -1, set()
        for i, frame in enumerate(frames):
            sha, t = frame["sha256"], frame["t_ms"]
            expected = f"frames/{sha}.png" if motion else f"keyboard-{sha}.png"
            check(
                expected == frame["path"]
                and type(t) is int
                and prev < t <= m.get("duration_ms", 0)
                and (i != 0 or t == 0),
                "Нарушена последовательность изображений.",
            )
            data = self.read(frame, "keyboard")
            if sha not in seen:
                seen.add(sha)
                check(len(seen) * w * h * 4 <= 256 * 1024**2, "Слишком много кадров клавиатуры.")
                _image(data, (w, h))
            prev = t
        check(not motion or len(seen) > 1, "Отсутствует движение клавиатуры.")
        meta = {
            "width": w,
            "height": h,
            "navigation": nav,
            "frames": [{"t_ms": f["t_ms"], "sha256": f["sha256"]} for f in frames],
        }
        if motion:
            check(
                all(
                    isinstance(d["text"], str)
                    and len(d["text"].encode("utf-16-le")) <= 160
                    and all(not (ord(c) < 32 or 127 <= ord(c) <= 159) for c in d["text"])
                    for d in m["draft_events"]
                ),
                "Неподдерживаемый черновик клавиатуры.",
            )
            if "bursts" in m:
                bursts = check_bursts(m)
                check(
                    2 <= len(bursts) <= 3
                    and bursts[0]["start_ms"] == 0
                    and all(b["start_ms"] >= a["send_ms"] + 600 for a, b in pairwise(bursts)),
                    "Неподдерживаемые границы групп FlorisBoard.",
                )
                meta["bursts"] = bursts
            else:
                drafts = m["draft_events"]
                last = m["duration_ms"] + 300
                single = {
                    "start_ms": 0,
                    "send_ms": last,
                    "text": drafts[-1]["text"],
                    "draft_events": drafts,
                }
                meta["bursts"] = check_bursts({**m, "duration_ms": last, "bursts": [single]})
        return ("replay" if motion else "static"), meta

    def gift(self, m):
        kind, src = m["type"], m["provenance"]
        check(
            type(m["schema"]) is int
            and m["schema"] == 1
            and m["demo_only"] is True
            and m["display_label"] == STAGED
            and src in (DEMO, "user-licensed-local", "telegram-readonly", BOT, MIRROR)
            and kind in ("regular", "collectible"),
            "Недопустимый тип или источник подарка.",
        )
        check(
            set(m)
            <= {
                "schema",
                "type",
                "title",
                "provenance",
                "demo_only",
                "display_label",
                "animation",
                "pattern",
                "backdrop",
                "model_name",
                "pattern_name",
                "private_demo_only",
                "commercial_rights_claimed",
                "source_evidence",
                "stars",
                "test_only",
            },
            "Неизвестное поле материала.",
        )
        meta = {"title": m["title"]}
        check(
            isinstance(m["title"], str) and 0 < len(m["title"].encode("utf-16-le")) <= 320,
            "Проверьте название подарка.",
        )
        evidence = m.get("source_evidence", {})
        if src == DEMO and m.get("test_only"):
            check(
                evidence.get("live_authenticated_api_used") is not True,
                "Тестовый материал не подтверждает обращение к API.",
            )
        if src == MIRROR:
            _public_gift(m, evidence, kind)
        if src == BOT:
            methods = set(evidence["methods"])
            check(
                m["private_demo_only"] is True
                and m["commercial_rights_claimed"] is False
                and m.get("test_only", False) is False
                and evidence["live_authenticated_api_used"] is True
                and evidence["source"].startswith("official Telegram Bot API")
                and {"getFile", "getUniqueGift" if kind == "collectible" else "getAvailableGifts"}
                <= methods
                <= {"getFile", "getUniqueGift", "getAvailableGifts"},
                "Нет подтверждения источника Bot API.",
            )
        if kind == "collectible":
            check(
                m.get("pattern") and m.get("model_name") and m.get("pattern_name") and m.get("backdrop"),
                "Для коллекционного подарка нужны модель, палитра и узор.",
            )
            palette = m["backdrop"]
            keys = (
                ("center", "edge", "pattern", "text")
                if "center" in palette
                else (
                    "center_color",
                    "edge_color",
                    "symbol_color" if "symbol_color" in palette else "pattern_color",
                    "text_color",
                )
            )
            check(
                all(type(palette.get(k)) is int and 0 <= palette[k] <= 0xFFFFFF for k in keys),
                "Цвета фона должны быть целыми RGB.",
            )
            meta.update(model=m["model_name"], pattern=m["pattern_name"], backdrop=palette)
            if src in (BOT, MIRROR):
                check(
                    evidence["verified_public_visual_attributes"]
                    == {
                        "title": m["title"],
                        "model": m["model_name"],
                        "pattern": m["pattern_name"],
                        "backdrop": palette["name"],
                    },
                    "Данные карточки расходятся с источником.",
                )
        else:
            check(not m.get("pattern"), "Обычная карточка не принимает узор.")
            meta["stars"] = m.get("stars", 15)
            check(type(meta["stars"]) is int and 1 <= meta["stars"] <= 100000, "Некорректная цена подарка.")
            if src in (BOT, MIRROR):
                check(meta["stars"] == evidence["catalog_stars"], "Не совпала цена подарка.")
        for role in ["animation", "pattern"] if kind == "collectible" else ["animation"]:
            part = m[role]
            check(
                "/" not in part["path"] and not part["path"].endswith((".", " ")),
                "Нужен файл из корня набора.",
            )
            data = self.read(part, role, MAX_LOTTIE)
            if role == "pattern" and part["format"] == "bitmap" and src not in (BOT, MIRROR):
                _image(data)
                continue
            check(part.get("format", "lottie") == "lottie", "Нужна анимация Lottie.")
            if src in (BOT, MIRROR) or "source_tgs" in part:
                raw = self.read(part["source_tgs"], role + "-tgs", MAX_TGS)
                bot_limits(len(raw), len(data), meta.get("stars"))
                check(
                    part["catalog_asset_size"] == len(raw)
                    and part["catalog_asset_sha256"] == digest(raw)
                    and (
                        src == MIRROR
                        or part.get("catalog_asset_url", "")
                        in ("", "https://core.telegram.org/bots/api#getfile")
                    ),
                    "Данные источника TGS расходятся с файлом.",
                )
                if src == MIRROR:
                    check(_strict_tgs(raw) == data, "TGS отличается от JSON.", "ASSET_CORRUPT")
                else:
                    with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
                        check(
                            stream.read(MAX_LOTTIE + 1) == data, "TGS отличается от JSON.", "ASSET_CORRUPT"
                        )
            anim = parse(data)
            check(
                0 < anim["w"] <= 4096
                and 0 < anim["h"] <= 4096
                and 0 < anim["fr"] <= 240
                and anim["op"] > anim["ip"]
                and anim["layers"]
                and not any("p" in a or "u" in a for a in anim.get("assets", [])),
                "Нужна автономная векторная анимация.",
            )
        return kind, meta


def _check_manifest(value):
    """Reject acquisition-only metadata before any bytes enter the local revision."""
    if isinstance(value, dict):
        for key, child in value.items():
            check(
                key.lower()
                not in {
                    "token",
                    "api_hash",
                    "authorization",
                    "bot_token",
                    "file_id",
                    "file_path",
                    "file_unique_id",
                    "owner",
                    "owner_id",
                    "owner_user",
                    "owner_chat",
                    "serial",
                    "number",
                    "session",
                    "raw_response",
                    "api_response",
                    "password",
                    "secret",
                },
                "Манифест содержит закрытые данные импорта.",
                "USAGE_DENIED",
            )
            _check_manifest(child)
    elif isinstance(value, list):
        for item in value:
            _check_manifest(item)
    elif isinstance(value, str):
        check(
            "api.telegram.org/" not in value.lower()
            and not re.search(r"[?&]token=", value, re.IGNORECASE)
            and not re.search(r"\b[0-9]{5,}:[a-zA-Z0-9_-]{20,}", value),
            "Ссылка с данными авторизации в манифесте.",
            "USAGE_DENIED",
        )


def _load(ref, m, source, public):
    _check_manifest(m)
    validate_ref(ref)
    reader = _Reader(source)
    if m["schema"] in ("telegram-demo-ime/v1", "telegram-demo-ime-motion/v1"):
        check(len(canonical(m)) <= 256 * 1024, "Манифест клавиатуры больше допустимого.")
        kind, meta = reader.keyboard(m)
    else:
        check(len(canonical(m)) <= 64 * 1024, "Манифест подарка больше допустимого.")
        kind, meta = reader.gift(m)
    purposes = ["private-demo"]
    if public:
        check(
            m["provenance"] in (DEMO, "synthetic-demo", "user-licensed-local")
            and not m.get("private_demo_only")
            and not m.get("test_only"),
            "Этот материал предназначен только для частного демо.",
            "USAGE_DENIED",
        )
        purposes.append("public-demo")
    reader.add("manifest.json", "manifest", canonical(m))
    revision = {
        "ref": ref,
        "kind": kind,
        "source": m["provenance"],
        "purposes": purposes,
        "metadata": meta,
        "files": sorted(reader.files.values(), key=lambda f: (f["role"], f["path"])),
    }
    return Material(revision, reader.blobs)


def read_material(path: Path, ref: str, public=False) -> Material:
    try:
        check(path.is_file() and not path.is_symlink(), "Манифест отсутствует.", "ASSET_MISSING")
        base = path.resolve().parent
        m = parse(local_file(base, path.name, 1024 * 1024))
        if m["schema"] == "asset.v1":
            check(
                set(m) == {"schema", "ref", "manifest"} and (not ref or ref == m["ref"]),
                "Неверная оболочка версии или конфликт параметра --ref.",
            )
            ref = m["ref"]
            m = parse(local_file(base, m["manifest"], 1024 * 1024))
        if not ref:
            ref = {
                "keyboard-generic": "generic-ru@1",
                "keyboard-generic-en": "generic-en@1",
                "florisboard-original-full": "floris-ru-full@1",
                "florisboard-original-host": "floris-ru-single@1",
            }.get(base.name)
        return _load(ref, m, lambda name, limit: local_file(base, name, limit), public)
    except Problem as exc:
        if exc.stage == "assets":
            raise
        raise Problem("ASSET_CORRUPT", "Неверный JSON материала.", stage="assets") from exc
    except (
        OSError,
        EOFError,
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        AttributeError,
        Image.DecompressionBombError,
        zlib.error,
        OverflowError,
    ) as exc:
        raise Problem(
            "ASSET_CORRUPT", "Проверьте формат и комплектность материалов.", stage="assets"
        ) from exc
