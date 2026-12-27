"""Ephemeral overlay for Telegram visuals. Never modify the renderer's static library."""

import base64

from studio.adapters.catalog import LocalMedia
from studio.adapters.materials import _load, _strict_tgs
from studio.errors import Problem
from studio.gift_transport import MAX_IMPORTS, asset_ref, selected
from studio.media.domain import BOT, MAX_TGS, check


class ImportedMedia(LocalMedia):
    def __init__(self, base, scene, bundles):
        self.base = base.base
        self.revisions = {}
        self.blobs = {}
        try:
            check(
                scene["purpose"] == "private-demo", "Импорт доступен только в частном демо.", "USAGE_DENIED"
            )
            check(
                isinstance(bundles, dict)
                and 0 < len(bundles) <= MAX_IMPORTS
                and set(bundles) == selected(scene),
                "Неверный список подарков Telegram.",
            )
            for ref, bundle in bundles.items():
                manifest = bundle["manifest"]
                check(
                    manifest["provenance"] == BOT
                    and manifest["schema"] == 1
                    and asset_ref(manifest) == ref,
                    "Неверная версия подарка.",
                )
                files = {}
                for role in (
                    ("animation", "pattern") if manifest["type"] == "collectible" else ("animation",)
                ):
                    raw = base64.b64decode(bundle[role], validate=True)
                    check(0 < len(raw) <= MAX_TGS, "Недопустимый размер TGS.")
                    files[role + ".tgs"] = raw
                    files[role + ".json"] = _strict_tgs(raw)
                material = _load(ref, manifest, lambda name, limit, files=files: files[name], False)
                self.revisions[ref] = material.revision
                self.blobs.update(material.blobs)
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError, OverflowError) as exc:
            raise Problem("ASSET_CORRUPT", "Повреждён подарок Telegram.", stage="assets") from exc

    def get(self, ref):
        if ref in self.revisions:
            return self.revisions[ref], ["private-demo"]
        return super().get(ref)

    def read_blob(self, f):
        if f["sha256"] in self.blobs:
            return self.blobs[f["sha256"]]
        return super().read_blob(f)
