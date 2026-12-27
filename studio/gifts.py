"""Prepare selected Telegram gift visuals outside the offline renderer."""

from __future__ import annotations

import argparse
import json
import re
import tempfile
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

from studio.adapters.files import lock_file
from studio.adapters.materials import (
    STAGED,
    _load,
    _strict_tgs,
    collectible_catalog,
    read_material,
    regular_catalog,
)
from studio.errors import Problem
from studio.media.domain import BOT, MAX_LOTTIE, MAX_TGS, MIRROR, check, validate_ref
from studio.wire import digest

LINK = re.compile(r"(?:https://t\.me/nft/)?([A-Za-z0-9]{1,64})-([1-9][0-9]{0,9})/?")
STICKER = re.compile(
    r"https://cdn[0-9]{1,2}\.telesco\.pe/file/sticker\.tgs\?token=[A-Za-z0-9_=%.-]{10,4096}"
)
MAX_PAGE = 512 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download(url, limit):
    # All callers construct fixed HTTPS routes. Never log the ephemeral media URL.
    client = urllib.request.build_opener(_NoRedirect())
    request = urllib.request.Request(
        url, headers={"User-Agent": "TelegramChat-Studio/1.1 (private gift preview)"}
    )
    for attempt in range(3):
        try:
            with client.open(request, timeout=18) as response:
                data = response.read(limit + 1)
            check(0 < len(data) <= limit, "Размер материала вне ограничений.", "ASSET_CORRUPT")
            return data
        except urllib.error.HTTPError as error:
            if error.code not in (502, 503, 504):
                break
        except OSError:
            pass
        if attempt < 2:
            time.sleep(1 + attempt)
    raise Problem("GIFT_UNAVAILABLE", "Не удалось получить материал из каталога.", stage="assets")


class _GiftPage(HTMLParser):
    """Project visual attributes only. Discard owners, comments and other page data."""

    def __init__(self):
        super().__init__()
        self.title = self.sticker = ""
        self.fields = {}
        self.colors = {}
        self.gradient = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "meta" and values.get("property") == "og:title":
            self.title = values.get("content", "")
        if tag == "meta" and values.get("property") == "og:description":
            for line in values.get("content", "").splitlines():
                field, sep, value = line.partition(": ")
                if sep and field in ("Model", "Backdrop", "Symbol") and field not in self.fields:
                    self.fields[field] = value.strip()
        if tag == "source" and values.get("type") == "application/x-tgsticker":
            self.sticker = values.get("srcset", "")
        if tag == "radialgradient":
            self.gradient = values.get("id") == "giftGradient"
        if tag == "stop" and self.gradient:
            key = {"0%": "center_color", "100%": "edge_color"}.get(values.get("offset"))
            if key:
                self.colors[key] = values.get("stop-color")
        if tag == "feflood" and values.get("id") == "giftGradienPatternColor":
            self.colors["pattern_color"] = values.get("flood-color")
        if tag == "div" and values.get("class") == "tgme_gift_number_label":
            color = re.search(r"(?:^|;)\s*color:\s*(#[0-9a-fA-F]{6})\b", values.get("style", ""))
            if color:
                self.colors["text_color"] = color[1]

    def handle_endtag(self, tag):
        if tag == "radialgradient":
            self.gradient = False

    def parse(self, page, collection, number):
        self.feed(page.decode("utf-8"))
        self.close()
        title, _, actual = self.title.rpartition(" #")
        check(
            actual == number
            and re.sub("[^A-Za-z0-9]", "", title).lower() == collection.lower()
            and set(self.fields) == {"Model", "Backdrop", "Symbol"}
            and all(0 < len(v) <= 128 for v in self.fields.values())
            and len(self.colors) == 4
            and all(re.fullmatch(r"#[a-fA-F0-9]{6}", v or "") for v in self.colors.values())
            and STICKER.fullmatch(self.sticker),
            "Проверьте ссылку и доступность модели, фона и символа Telegram.",
            "GIFT_UNAVAILABLE",
        )
        return title, {k: int(v[1:], 16) for k, v in self.colors.items()}


def _base(title, kind):
    return {
        "schema": 1,
        "type": kind,
        "title": title,
        "provenance": MIRROR,
        "display_label": STAGED,
        "demo_only": True,
        "private_demo_only": True,
        "commercial_rights_claimed": False,
        "source_evidence": {
            "source": "Public gift visuals with Gift Changes archive",
            "live_authenticated_api_used": False,
            "rights_caveat": "No rights claimed. Private technical preview only.",
        },
    }


def _part(files, name, reference, data):
    check(0 < len(data) <= MAX_TGS, "Слишком большой TGS.")
    animation = _strict_tgs(data)
    check(len(animation) <= MAX_LOTTIE, "Слишком большой JSON анимации.")
    files[name + ".tgs"] = data
    files[name + ".json"] = animation
    return {
        "path": name + ".json",
        "format": "lottie",
        "size": len(animation),
        "sha256": digest(animation),
        "catalog_asset_url": reference,
        "catalog_asset_size": len(data),
        "catalog_asset_sha256": digest(data),
        "source_tgs": {"path": name + ".tgs", "size": len(data), "sha256": digest(data)},
    }


def regular(gift_id, ref, fetch=download):
    validate_ref(ref)
    item = regular_catalog().get(gift_id)
    check(item is not None, "Неизвестный ID. Для других подарков импортируйте манифест Bot API.")
    url = f"https://api.changes.tg/original/{gift_id}.tgs"
    m = _base(item["name"], "regular")
    m["stars"] = item["stars"]
    m["source_evidence"].update(catalog_gift_id=gift_id, catalog_stars=item["stars"])
    files = {}
    m["animation"] = _part(files, "animation", url, fetch(url, MAX_TGS))
    return _load(ref, m, lambda name, _: files[name], False)


def collectible(link, ref, fetch=download):
    validate_ref(ref)
    match = LINK.fullmatch(link)
    check(match, "Укажите публичную ссылку вида https://t.me/nft/DiamondRing-1.")
    collection, number = match.groups()
    reference = f"https://t.me/nft/{collection}-{number}"
    page = _GiftPage()
    title, palette = page.parse(fetch(reference, MAX_PAGE), collection, number)
    model, pattern, backdrop = (page.fields[k] for k in ("Model", "Symbol", "Backdrop"))
    slug = re.sub("[^a-z0-9]+", "-", title.lower()).strip("-")
    symbol = f"https://api.changes.tg/symbol/{slug}/{quote(pattern, safe='')}.tgs"
    m = _base(title, "collectible")
    m.update(model_name=model, pattern_name=pattern, backdrop={"name": backdrop, **palette})
    m["source_evidence"].update(
        public_reference=reference,
        verified_public_visual_attributes={
            "title": title,
            "model": model,
            "pattern": pattern,
            "backdrop": backdrop,
        },
    )
    files = {}
    m["animation"] = _part(files, "animation", reference, fetch(page.sticker, MAX_TGS))
    m["pattern"] = _part(files, "pattern", symbol, fetch(symbol, MAX_TGS))
    return _load(ref, m, lambda name, _: files[name], False)


def publish(root, material):
    """Publish a complete immutable asset folder with a single rename."""
    ref = material.revision["ref"]
    validate_ref(ref)
    check(material.revision["source"] in (MIRROR, BOT), "Нужны подлинные материалы подарка.")
    target = root / ref
    root.mkdir(exist_ok=True, parents=True)
    with lock_file(root / ".publish.lock"):
        if target.exists():
            check(
                not target.is_symlink() and read_material(target / "manifest.json", ref) == material,
                "Версия уже занята другим материалом.",
                "VERSION_CONFLICT",
            )
            return
        with tempfile.TemporaryDirectory(dir=root, prefix=".import-") as tmp:
            folder = Path(tmp) / ref
            folder.mkdir(mode=0o755)
            for item in material.revision["files"]:
                (folder / item["path"]).write_bytes(material.blobs[item["sha256"]])
            check(read_material(folder / "manifest.json", ref) == material, "Ошибка проверки комплекта.")
            folder.rename(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--starter", action="store_true", help="Import the curated regular gifts and three collectibles"
    )
    source.add_argument("--regular", metavar="GIFT_ID")
    source.add_argument("--collectible", metavar="T.ME/NFT/LINK")
    source.add_argument(
        "--manifest", type=Path, help="Local output from the read-only Telegram Bot API importer"
    )
    parser.add_argument("--ref", help="Local immutable version, e.g. ring@1")
    parser.add_argument("--output", type=Path, default=Path(".studio/gifts"))
    args = parser.parse_args()
    if args.starter == bool(args.ref):
        parser.error("Provide --ref for one gift only. The starter pack already has versioned names.")
    if args.starter:
        jobs = [
            (regular, item["id"], item["name"].lower().replace(" ", "-") + "@1")
            for item in regular_catalog().values()
        ]
        jobs.extend((collectible, link, item["ref"]) for link, item in collectible_catalog().items())
    else:
        load = regular if args.regular else collectible if args.collectible else read_material
        jobs = [(load, args.regular or args.collectible or args.manifest, args.ref)]
    failed = False
    for loader, key, ref in jobs:
        try:
            validate_ref(ref)
            target = args.output / ref
            if args.starter and target.exists():
                check(not target.is_symlink(), "Неверная папка подарка.")
                material = read_material(target / "manifest.json", ref)
                manifest = json.loads(
                    material.blobs[
                        next(
                            file["sha256"]
                            for file in material.revision["files"]
                            if file["role"] == "manifest"
                        )
                    ]
                )
                evidence = manifest["source_evidence"]
                check(
                    manifest["provenance"] == MIRROR
                    and evidence.get("public_reference", evidence.get("catalog_gift_id")) == key,
                    "Имя занято другим материалом.",
                    "VERSION_CONFLICT",
                )
            else:
                material = loader(key, ref)
                publish(args.output, material)
            print(
                json.dumps(
                    {
                        "asset": ref,
                        "type": material.revision["kind"],
                        "title": material.revision["metadata"]["title"],
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
        except (Problem, OSError, ValueError, KeyError) as error:
            failed = True
            print(json.dumps({"asset": ref, "error": getattr(error, "code", "IMPORT_FAILED")}), flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
