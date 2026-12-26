"""Import the authored pictures and the already captured keyboard profiles."""

from __future__ import annotations

from pathlib import Path

from studio.wire import digest

from .materials import DEMO, STAGED, _load, read_material


def demo_materials(renderer: Path):
    for ref, profile in (
        ("floris-ru-full@1", "florisboard-original-full/floris-motion.json"),
        ("floris-ru-single@1", "florisboard-original-host/floris-motion.json"),
        ("generic-ru@1", "keyboard-generic/keyboard.json"),
        ("generic-en@1", "keyboard-generic-en/keyboard.json"),
    ):
        yield read_material(renderer / "profiles" / profile, ref)
    vectors = Path(__file__).resolve().parents[1] / "resources"
    for collectible, slug, name, title in (
        (True, "06-moon", "moon-demo@1", "Лунная эмаль"),
        (False, "05-star", "star-demo@1", "Звезда"),
    ):
        blobs = {}

        def part(role, art, blobs=blobs):
            path = role + ".json"
            data = (vectors / (art + ".json")).read_bytes().strip()
            blobs[path] = data
            return {"path": path, "size": len(data), "sha256": digest(data), "format": "lottie"}

        m = {
            "schema": 1,
            "type": "collectible" if collectible else "regular",
            "title": title,
            "demo_only": True,
            "display_label": STAGED,
            "provenance": DEMO,
            "animation": part("model", slug),
        }
        if collectible:
            m.update(
                pattern=part("pattern", "05-star"),
                model_name="Полумесяц",
                pattern_name="Звезда",
                backdrop={
                    "name": "Сумерки",
                    "center": 0x484977,
                    "edge": 0x282956,
                    "pattern": 0x9DA4EF,
                    "text": 0xFFFFFF,
                },
            )
        yield _load(name, m, lambda path, limit, blobs=blobs: blobs[path], False)
