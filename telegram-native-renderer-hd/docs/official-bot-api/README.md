# Official Bot API read-only acquisition and native rendering

The private staged demo can obtain actual gift visuals directly from the
official Telegram Bot API, instead of a static third-party mirror.
No real receipts, purchases, transfers, blockchain activity, ownership,
private user details or real collectible serial are represented by the
renderer. Every clip carries persistent ПОСТАНОВКА · ДЕМО / Не отправка
и не владение. The unique card uses an invalid local #0 placeholder.

Official read-only methods:
- https://core.telegram.org/bots/api#getavailablegifts for regular catalog
  data and sticker (Gift has no title field; the display label is local).
- https://core.telegram.org/bots/api#getuniquegift for public unique gift
  visual metadata/model/symbol/backdrop; added in Bot API 10.4.
- https://core.telegram.org/bots/api#getfile for actual original TGS bytes.
The importer permits these methods only. No sendGift or other mutating
API is used. A live authenticated response is distinctly tagged
telegram-bot-api-readonly; synthetic/offline response fixtures are
test_only and cannot enter the official rendering driver.

The renderer independently verifies exact original TGS SHA-256, bounds,
GZIP decoded bytes, provenance/methods, and matching visual attributes.
Token-bearing download URLs, Bot API file identifiers, owner/serial/data
are not persisted in rendering manifests or reports. It never uses the
token, never contacts Telegram, and consumes local verified bytes only.
Public visibility or API retrieval does not grant commercial art rights;
this path is authorized for private technical staging, not publication.

## Actual official acquisition verification

The dedicated authorized Bot API credential was used read-only by the
separate importer, then cleared. Actual source media verified locally:

- Ordinary Love Heart: catalog ID 5170145012310081615, 15 Stars. Original
  TGS 25,528 bytes; source SHA-256 and exact decoded vector SHA-256 in
  live-acquisition-evidence.json. Actual official download 35.081 seconds.
- Collectible Plush Pepe visual attributes: Yellow Hug model, Steel Grey
  backdrop, Star symbol. Actual official getUniqueGift/getFile download
  43.746 seconds. Original model and pattern bytes verified, matching the
  respective prior mirror's decoded JSON despite different gzip containers.

Pinned native tlottie independently decoded every actual source state:
regular 179 frames at 60 fps, all distinct; collectible model 180 frames
at 60 fps, all distinct; static star pattern optimizes to one native frame.
The source archive intentionally includes only metadata/checksums,
acquisition code/tests and original open-source keyboard evidence. No
third-party gift TGS/decoded art, API response, token or rendered video.

## Reproduction using a dedicated authorized token

After following the native renderer README's local toolchain setup and
installing the accompanying gift importer source, supply a dedicated bot
token through a protected environment (or the hidden real terminal
prompt). Never put a token in command-line arguments, logs, files,
repository, screenshots, archived manifests or chat. For example, on
a local Linux machine, while inside the renderer directory:

    python3 scripts/run-official-bot-gift-recording.py \
      --private-demo-only --label heart-official \
      --kind regular --id 5170145012310081615 --title 'Love Heart' \
      --importer /path/to/gift-importer --prompt-token

    python3 scripts/run-official-bot-gift-recording.py \
      --private-demo-only --label collectible-official \
      --kind collectible --name PlushPepe-900 \
      --importer /path/to/gift-importer --prompt-token

The importer uses HTTPS to the official API only and the token never
reaches native Java/Gradle/FFmpeg. Alternatively, inject the token via
a protected TELEGRAM_BOT_TOKEN environment secret instead of the prompt.
When rendering previously verified actual official media, no token is
needed:

    python3 scripts/run-official-bot-gift-recording.py \
      --private-demo-only --label existing-official \
      --prepared-manifest /private/path/to/actual/regular.json

This accepts live official provenance only and rejects mirror or fixture
data; validates exact raw/decoded byte equality. It records acquisition
wall time (null for already acquired local assets), local verification,
native render command wall time, native scene/capture/encoder metrics
and decoded verification separately. Default quick mode assumes previous
successful native Gradle compile; --cold requests full Gradle build.
Cold environment dependency fetching, SDK downloads and original
FlorisBoard profile production are separate costs, not per-scene time.
The 3-burst original FlorisBoard profile is reused unchanged.

The code's staged composition uses actual original host keyboard press
state captures and observed event payloads, not an actual Android OS
IME service or any networked Telegram account/session.

## Verified final live-source full native videos

Both actual official-source full scenes were successfully regenerated
through the new official-only driver after a fresh native build. No mirror
or synthetic fallback was used. Exact source proofs and encoded metrics
are preserved in generation-report.json (Russian summary:
generation-report-ru.md). Both actual native mode tests passed; the five
other renderer mode tests were conditional skips in each invocation.
57 official importer tests and 39 renderer transport/validation tests
passed, with both actual media acquisitions verified independently.

| Stage | Love Heart | Plush Pepe |
| --- | ---: | ---: |
| Actual official API acquisition | 35.081s | 43.746s |
| Exact local staging verification | .0085s | .0049s |
| Warm complete render and encoded QA | 31.9998s | 30.6506s |
| Sum of independently measured stages | 67.0893s | 74.4015s |
| Native combined init/cache/capture/encoder drain | 15.7719s | 18.1620s |
| Native capture and FFmpeg pipe | 4.0473s | 5.6323s |
| Measured capture throughput | 77.83 fps | 55.927 fps |

Each 10.5s, 720×1600 H264 30 fps, 315/315 decoded frames; no missed
slots, native original gift animations, 49 changing gift-region decoded
frame hashes and all three original keyboard dispatcher text bursts
verified against the native composer. The stage totals are additive,
not a single uninterrupted end-to-end wall measurement.

Cold successful Gradle compile/test was 843.6252s, 257 executed tasks
after a fresh cloud reset, excluding initial toolchain/SDK downloads
and a 19.735s failed plugin lookup corrected by the fresh daemon proxy.
Do not confuse cold environment preparation with per-scene generation.
