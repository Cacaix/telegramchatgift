"""Read the existing GiftImporter cache through its verification boundary."""

from __future__ import annotations

from pathlib import Path

from studio.errors import Problem
from studio.media.domain import MAX_LOTTIE, check
from studio.wire import digest

from .materials import _load


def from_cache(path: Path, ref: str, public=False):
    """Import only visual metadata. Cache grants, identifiers and sessions stay outside."""
    try:
        from gift_importer import AssetCache, ImportFailure
    except ImportError as exc:
        raise Problem(
            "IMPORTER_UNAVAILABLE",
            "Установите локальный пакет telegram-gift-importer.",
            stage="assets",
            exit_code=5,
        ) from exc
    check(
        path.is_file() and not path.is_symlink() and (path.parent / "assets").is_dir(),
        "Манифест кэша не найден.",
        "ASSET_MISSING",
    )
    try:
        cache = AssetCache(path.parent)
        original = cache.load(path.name)
        files = {}

        def asset(name, entry):
            if entry["mime"] == "application/x-tgsticker":
                data = cache.lottie_json(entry)
                fmt = "lottie"
                filename = name + ".json"
            elif name == "pattern" and entry["mime"] in ("image/png", "image/webp"):
                data = cache.read_verified(entry)
                fmt = "bitmap"
                filename = name + "." + entry["mime"].split("/")[-1]
            else:
                raise Problem("ASSET_INCOMPATIBLE", "Для модели нужен анимированный TGS.", stage="assets")
            check(len(data) <= MAX_LOTTIE, "Размер декодированного файла превышает ограничение профиля.")
            files[filename] = data
            return {
                "path": filename,
                "format": fmt,
                "sha256": digest(data),
                "size": len(data),
                "catalog_asset_sha256": entry["sha256"],
            }

        m = {
            k: original[k]
            for k in (
                "schema",
                "type",
                "title",
                "provenance",
                "demo_only",
                "display_label",
                "backdrop",
                "model_name",
                "pattern_name",
            )
        }
        collectible = m["type"] == "collectible"
        m["animation"] = asset("animation", original["assets"]["model" if collectible else "sticker"])
        if collectible:
            m["pattern"] = asset("pattern", original["assets"]["pattern"])
        return _load(ref, m, lambda name, limit: files[name], public)
    except (ImportFailure, ValueError, KeyError, OSError, AttributeError, TypeError) as exc:
        raise Problem("ASSET_CORRUPT", "Ошибка проверки кэша импортёра.", stage="assets") from exc
