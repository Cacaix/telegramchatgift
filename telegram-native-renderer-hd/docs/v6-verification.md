# V6 persistent native viewport capture verification (2026-12-25)

All four measurements below are from an isolated Linux cloud worker, no
Android emulator, Chromium, user computer or Telegram account. The same pinned
Telegram Android and native Robolectric API 35 runtime as V5 render the original
views, dark glass/wallpaper, and 320dpi xhdpi 720×1600 viewport. The visibly
staged `ПОСТАНОВКА` header remains. All people, transaction metadata and gift
art in the supplied demonstrations are fictional/right-cleared.

## Observed capture and encode performance

| Capture | Scene init | Layer cache init | Capture wall | Actual captures / nominal slots | Frames/s measured | P50/P95 service | Encoded gift crop distinct frames |
|---|---:|---:|---:|---:|---:|---:|---:|
| Default deterministic | 9.758s | 0.492s | 2.048s | 180/180 | 87.913 | 9.583/20.595ms | 49 |
| Default wall-clock paced | 9.291s | 0.440s | 5.974s | 178/180 | 29.795 | 8.006/17.285ms | 49 |
| Imported synthetic collectible | 10.676s | 0.674s | 2.489s | 180/180 | 72.329 | 11.824/23.940ms | 49 |
| Imported synthetic regular | 10.546s | 0.499s | 2.064s | 180/180 | 87.215 | 9.150/26.471ms | 49 |

Every MP4 was verified using FFprobe to contain exactly 180 decoded frames,
720×1600, 30/1 FPS, H.264, 6.000 seconds, no audio. The realtime run missed two
nominal capture slots (1.11%); it wrote previous real frames to those slots
instead of fabricating partial frames or changing video duration. Its four
visible enter animations retained all seven interior samples each. The
faster deterministic run emitted all 180 slots from the media clock with
zero duplicates; it is not constrained by wall-clock recording duration.

Default deterministic averages: draw/animation update 5.287ms, raw readback
0.470ms, total FFmpeg stdin writes 930.126ms over the capture (mean ~5.17ms),
encoder drain 22.458ms. Three rendered frame services were over the 33.333ms
period, but none were skipped. Wall-clock paced averages: draw 5.017ms,
readback 0.437ms, total pipe 640.141ms, encoder drain 23.929ms; only one
captured frame service was over 33.333ms. Real clock cadence must be measured,
not inferred only from the deterministic throughput. Native viewport setup
and wall-clock capture are separate; the runner currently initializes one
persistent viewport per recording, not a long-running cross-job server.

No full-scene PNGs staged for the recording: a single reusable 720×1600
bitmap and verified BGRA heap buffer feed FFmpeg rawvideo, plus four cached
native message layers and cached native chrome. The gift image itself is a
reusable native bitmap updated directly by RLottieNative/host tlottie from
JSON. Only the entering row and moving gift row are redrawn where needed.
The final MP4 files are 1.37–1.45MB, no uncompressed full-frame files on disk.
The QA contact sheet is generated **after** verification from decoded video.

The original entering-row method was invoked four times. Each actual original
Android ValueAnimator used the original `CubicBezierInterpolator` and 250ms
move duration; 30 sampled transition draws, 28 non-endpoint samples (7 each).
Example observed offset at 26ms on first 136px row: 124.144px; at 16ms on
586px gift row: 565.649px. These are native property values, not calculated
from a manually invented transition. Stable preceding rows scroll by the
same sampled native offset. The full networked ChatActivity and Android
SystemUI/IME are not running. Native model decoder updated 118 times in each
recording; 54 distinct raw frames occurred during the settled gift-only
window, and 49 independent decoded video crop hashes verified actual motion.

## Local read-only importer bridge

Both verified official-adapter synthetic manifests were consumed through
`prepare-imported-recording.py`. Their TGS primary assets were decoded and
hash-verified by the separate gift-importer cache, then rendered by native
RLottieNative. Both imported assets report 120 source frames at 60 FPS;
rendered output is sampled at 30 FPS. The collectible visual inspection
shows the actual native model, backdrop and symbol table labels, exact
imported backdrop colors and repeated symbol placements drawn by native
`StarGiftPatterns` with a local verified pattern bitmap. The regular gift
uses the original native standard gift message card. The displayed serial
and star-price are staged fixture values, not actual catalog ownership or
price claims. The importer is read-only and has no live account/API
credentials in this test. Original synthetic demo media only; use actual
catalog assets only with authorization and appropriate rights.

## Verified output hashes

- Default deterministic MP4 (1,419,267 bytes): `4bccbc47ea069cda60cf8835eae2e30e529f7fe06dbf43227f0bb252e59d3a18`
- Real-time paced MP4 (1,442,800 bytes): `e9bae3a3ea3ff91d811ac6439c139fabe9acd35e56401929a33134b9f4ac4480`
- Imported synthetic collectible MP4 (1,441,042 bytes): `d33bedc874ed1ea266e0725cce9deecf3de6d2ab3cf2be3ed1a3990532dc98f2`
- Imported synthetic regular MP4 (1,368,260 bytes): `3b3a473783fc5a2aa475336c96df89177ac4280a393871747160a02a27826e33`

All four QA contact sheets were generated, and samples visually inspected.
V5 outline preview regression after V6 changes was reproduced with exact
previous SHA-256 `dcaafe914962e741684d20f80c28a9adf596f4a75f53f4ff173b4d894e47d19b`.

## Build and runtime fixes

The cold restore downloaded the pinned source/SDK/JDK/dependencies again.
Initial Maven fetch failed transiently after 9m26s, cached compile succeeded
after replacing Android Java stub-incompatible file I/O with byte I/O.
Full deterministic native recording passed (Gradle 1m48s warm), and both
importer fixture quick-test runs passed. Real-time initial run revealed an
unrelated lazy Android native SQLite startup after six seconds: the isolated
JVM renderer has no actual account database or production native runtime.
The preparation script now explicitly disables storage queue work only when
`telegram.renderer.offline=true`, refuses synchronous database access, and
keeps the existing synthetic state. After this scoped fix the full paced
Gradle test passed in 2m28s including recompile; both imported fixture tests
and V5 regression passed on the fixed runtime. No original UI renderer or
animation implementation was modified. Do not use this offline test patch
for a live account/client.
