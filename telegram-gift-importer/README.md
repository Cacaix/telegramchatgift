# Read-only gift visual importer for staged offline videos

This standalone Python module projects ordinary gift and collectible visual metadata from the official Telegram MTProto gift API, retrieves only explicitly authorized visual documents, validates bounded media, and publishes a local SHA-256 asset manifest. It also has an offline licensed-file input and a fully synthetic demo. It **does not** send, buy, upgrade, transfer, list, sell or mint gifts, create conversations, access chats, inspect real accounts, or prove ownership. All manifests require a visible `STAGED DEMO — NOT AN ACTUAL TRANSACTION` label when composed into videos. Fictitious scenes must never be shown as evidence of actual purchases, transfers or ownership. This project is not Telegram's product and should not be represented as such.

## Tested offline (no account access)

- Python 3.12.16, Pillow 13.0; optional Telethon 1.45.0 was installed in an isolated project-local dependency location.
- 31 `unittest` cases pass, including the actual Telethon TL request/response classes driven by a fake in-process transport, exact constructor IDs, document selection, denying unrelated methods, no account connection, all-rights-before-download, malformed media, gzip/depth/finite-value bounds, precomp cycles, atomic cache, path/symlink containment, content verification, replay and privacy filtering.
- A standalone CLI produced two **synthetic** redacted manifests and three original assets (2 gzipped Lottie TGS files and 1 PNG); no external asset was used. The static pattern frame bridge was executed. Animated bridge protocol was tested with an explicitly fake engine, not a fresh native tlottie build. The previously built renderer's `render_frames` executable can render the validated TGS JSON.
- **No live MTProto calls, sign-in or actual Telegram art imports were made.** No credentials, account/session files, raw API results, ownership records or generated outputs appear in the source package. Official API signatures were confirmed against current docs and Telethon 1.45.0's generated TL classes. A real network import is not verified and requires eligible authorization and rights as below.

## Quick offline run

```sh
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install .
python -m unittest discover -s tests -v
python -m gift_importer.demo --output demo-output
```

This produces `regular-demo.json`, `collectible-demo.json` and `assets/<sha256>.<ext>` under `demo-output`. The `-201` gift ID and `DemoHalo-1` slug only exist in the fixture backend: they are not real gift identifiers. Tests for the optional MTProto adapter are skipped unless Telethon is installed. To run all tests, install `pip install '.[live]'` (optional real SDK, still no network Telegram calls in tests).

## Real read-only API integration (optional, caller-managed)

Official endpoints:

| Method | Result | Authentication |
|---|---|---|
| `payments.getStarGifts(hash=0)` | Public ordinary gift catalog; `StarGift.sticker` | Authorized user or bot |
| `payments.getUniqueStarGift(slug=...)` | One chosen collectible by public link slug; model and pattern documents, backdrop colors | Authorized user only |
| File download | The requested visual `Document` bytes | SDK implements official `upload.getFile` and associated file/DC/CDN retrieval, no arbitrary URL fetching |

API/source references: [getStarGifts](https://core.telegram.org/method/payments.getStarGifts), [getUniqueStarGift](https://core.telegram.org/method/payments.getUniqueStarGift), [starGift](https://core.telegram.org/constructor/starGift), [starGiftUnique](https://core.telegram.org/constructor/starGiftUnique), [attributes](https://core.telegram.org/type/StarGiftAttribute), [stickers](https://core.telegram.org/api/stickers), [file download](https://core.telegram.org/method/upload.getFile), [Telethon sessions](https://docs.telethon.dev/en/stable/concepts/sessions.html).

**Policy gate:** public accessibility and an API login do not grant rights to republish gift artwork in advertising. Before enabling the live backend, ensure your intended third-party app and access/export comply with [Telegram API terms](https://core.telegram.org/api/terms) and [content licensing terms](https://telegram.org/tos/content-licensing), and obtain documented permission covering your external advertising reuse for each visual. This is not a scraper for user-generated content or a dataset/training tool. Only access explicitly selected catalog gifts, and don't enumerate collectible serials. If your export use is not authorized by Telegram and the rights holder, use original or separately licensed local files. The code checks caller attestations, not the underlying legal documents. Do not put credentials, signed URLs, personal data or legal documents in evidence-reference fields or paste session material into chat. Reference non-sensitive internal approval IDs.

Caller code must provide a **previously authorized, already connected, dedicated ephemeral** Telethon 1.45.0 client. The importer refuses default SQLite sessions, generic MemorySession/StringSession (which cache entities by default), clients with updates enabled and disconnected clients. In the caller's trusted application, configure `receive_updates=False`, use `VisualOnlyMemorySession` or `VisualOnlyStringSession` (overrides session entity/update storage), keep request logging disabled/redacted, and supply credentials only via the caller's existing secure authorized workflow. The module does not read API IDs, hashes, session strings, environment secrets or login codes; never calls `connect`, `start`, `sign_in`, `get_me`, `is_bot` or `is_user_authorized`; never creates or saves a persistent session. The underlying SDK may receive incidental public user/chat/owner fields in gift responses; the projector explicitly ignores and never serializes them. Session/data returned by the library is not logged by this module. The caller must not run a separate identity-fetching or update handler on this client. No login or payment fallback is attempted if denied.

```python
from gift_importer import AssetCache, GiftImporter, PermissionGrant
from gift_importer.telethon_adapter import (
    TelethonVisualBackend, VisualOnlyMemorySession, VisualOnlyStringSession,
)

# `client` is supplied by YOUR application, dedicated and already authorized
# with VisualOnlyMemorySession/VisualOnlyStringSession, receive_updates=False.
# This module does not request, create or connect that session.
async def import_selected_visual(client, gift_id, public_slug, approved_api_use_ref, grants):
    cache = AssetCache('licensed-gift-cache')
    backend = TelethonVisualBackend(client, approved_api_use_reference=approved_api_use_ref)
    importer = GiftImporter(backend, cache)
    # Metadata discovery has no file downloads or writes. It returns document IDs,
    # not file references/access hashes, users, owners, prices or unique serials.
    candidates = await importer.catalog_metadata()
    ordinary_meta = await importer.inspect_regular(gift_id)
    unique_meta = await importer.inspect_collectible(public_slug)
    # Once you have documented reuse rights, supply one PermissionGrant per exact
    # document ID returned in .assets (use stable ID strings, not floats).
    # e.g. PermissionGrant(ordinary_meta['assets']['sticker']['document_id'],
    #                       'documented_reuse', 'YOUR_APPROVAL_TICKET')
    ordinary = await importer.import_regular(gift_id, grants['regular'])
    collectible = await importer.import_collectible(public_slug, grants['collectible'])
    cache.save(ordinary, 'regular.json')
    cache.save(collectible, 'collectible.json')
```

Rights gates run before any visual bytes are requested. Catalog data is bounded; unsupported formats are skipped in catalog listing and denied for direct import. `FileReferenceExpiredError`, authorization failure, flood restrictions and other API errors are redacted; refreshing a gift explicitly can get a new reference. No retry loop to evade platform limits. Do not bypass restriction or treat a bot's lack of access to `getUniqueStarGift` as something to circumvent. `LocalLicensedBackend(catalog=..., collectibles=..., assets=...)` can read caller-supplied official-shaped visual metadata and byte maps without network; use provenance `user-licensed-local` and per-document `user_supplied_license` grants.

## Cache manifest v1 and renderer handoff

The manifest is JSON, UTF-8. Integer `base_gift_id` and `document_id` are represented as decimal strings to preserve 64-bit precision in browser/JavaScript clients. It has:

- `schema: 1`; `type: regular | collectible`; `title`; `base_gift_id`; `model_name` and `pattern_name` (collectible only); `demo_only: true`; `display_label`; `provenance: synthetic-fixture | telegram-readonly | user-licensed-local`.
- `assets.sticker` for regular; `assets.model` and `assets.pattern` for collectible. Each contains `path` relative to the manifest root (strict `assets/<sha256>.<ext>`), `sha256`, `mime`, `size`, `document_id`, `rights:{basis,evidence_ref}`, and `media:{width,height,fps,frame_count[,in_point,out_point]}`.
- `backdrop` for collectible with `name`, `center`, `edge`, `pattern`, `text` (RGB24 integers). Some ordinary gifts provide a `StarGiftBackground` palette with center/edge/text only; otherwise null. No real holder, serial, wallet, gift address, public slug, sender/receiver, message, payment, Stars balance, price, or private account data are stored. No actual NFT is created.

The module accepts TGS (`application/x-tgsticker`, gzip Lottie) and static PNG/WebP with validation and local SHA-256 content addressing. Bounds: up to 2 MiB compressed/downloaded assets, 8 MiB uncompressed JSON, max dimensions 2048, max 600 frames, vector/precomp/solid/null layers only, no external assets, text layers, expressions or recursive precomps. Unknown or unsupported video/WebM assets fail closed. These conservative limits may reject valid but unsupported artistic features; no automatic approximate substitution is made. Untrusted media still requires isolation of any native renderer. Cache permissions are restrictive and existing assets/manifests are never silently overwritten; the cache root is caller-owned. Don't put it on a shared writable filesystem. No private data is written to cache; a source manifest is published only on successful complete validation. Atomic per-asset writes can leave harmless unused immutable blobs if an OS publication fails. The output root is intentionally local, not a public URL.

Use `AssetCache(output_directory).load(manifest_filename)` to revalidate the paths/type/hash/metadata before renderer ingestion. `cache.lottie_json(entry)` returns the original validated decompressed Lottie JSON bytes. Call the existing pinned tlottie C harness with this JSON, render size and output raw RGBA buffer. Don't pass any untrusted command string or URL to an external tool. The optional helper below verifies the raw buffer length/timeline against the manifest, samples source 60 fps to 30 fps deterministically, converts premultiplied RGBA to straight RGBA PNGs and emits a separate `frames.json` with asset hash/provenance/FPS/count.

```sh
# Native model/sticker, assuming the prior renderer's trusted built render_frames executable:
python -m gift_importer.frames --cache demo-output --manifest regular-demo.json \
  --role sticker --engine /path/to/renderer/render_frames --size 256 --fps 30 --output demo-gift-frames
# Static pattern: doesn't require an engine.
python -m gift_importer.frames --cache demo-output --manifest collectible-demo.json \
  --role pattern --output demo-pattern-frame
```

Each output directory contains `frames/000.png` … `frames/NNN.png` and `frames.json`. The importer does not claim that animation accuracy or full interface rendering has been tested with live assets. Only use a trusted pinned native executable (and isolate it). For actual videos, your renderer supplies the native card UI plus repeated pattern from the local pattern asset and four exact backdrop color fields. Use an unmistakable staging overlay, not real transfer or ownership evidence.

## Official Bot API (V8.1)

See [BOT-API.md](BOT-API.md) for the read-only official hosted Bot API 10.4+ adapter, CLI, safe credential handling, actual acquisition verification, and renderer integration. This is a separate explicitly private staged demo route, not a replacement for rights-checked external publication.
