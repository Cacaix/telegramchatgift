# Headless native Telegram Android render experiment

**A test harness, not a Telegram client.** This project is for visually marked
staged advertising scenes; fictitious identities, local messages and
illustrations only. The native renderer never uses an account, API
credential, server session, payment, or blockchain action. The optional
separate read-only official Bot API media importer obtains authorized
local gift art before rendering; no bot token reaches native Java or
FFmpeg, and no transaction is made. See docs/official-bot-api/README.md
for the verified live-source driver and explicit private demo limitations.
No installable app or live chat integration is built.

## Studio scenes

The repository's [Studio CLI](../README.md) runs the full upstream
`org.telegram.ui.ChatActivity` in a Robolectric Activity. The
[session](fixture/ChatActivityCapture.java) attaches the fragment through
`INavigationLayout` and feeds local messages to its notification handler.
Telegram owns the header, date separators, list adapter, item animator
and input field. The subtitle identifies the scene as staged. The keyboard
comes from a local profile. No system status icons or live IME are captured.

Run `bash tools/prepare-host.sh --build` from the repository root after upgrading.
The offline build reads the merged emoji asset and applies the initial IME
insets immediately for Studio. See [setup and measurements](../docs/implementation.md#chat-activity).
The experiments and standalone scripts below retain their original
component-level capture paths. They are separate from `studio render`.

## What is and is not native in the standalone experiments

- Upstream source pinned at
  [Telegram Android 13.4.6 build 7421](https://github.com/TelegramMessenger/Telegram-Android/tree/4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7).
  The Java chat screen is 49,229 lines; ChatMessageCell 24,656; ChatActionCell
  4,663. The offline source adaptations are in [prepare.py](scripts/prepare.py).
- The harness runs the original ChatMessageCell, ChatActionCell and its
  StarGiftUniqueActionLayout under Robolectric Native Graphics (Android Skia
  in JVM). This is the alternative to Paparazzi/Layoutlib chosen for Android
  resources, preferences, and Context compatibility. It does not need an
  Android emulator or Chromium.
- The header, scene composition, offline fixture values, and original synthetic
  artwork are written for this demo. The artwork is animated with the **actual**
  Telegram-pinned tlottie library (host Linux C API), then put into the original
  cells' Android ImageReceiver. These are not real official Telegram collectible
  assets; no ownership, transfer, on-chain, or pixel-perfect whole-client claim.
- The disposable upstream checkout drops app modules and NDK build and adds
  local test configuration. It skips production ApplicationLoader.onCreate
  and disables native network manager initialization and TL request dispatch.
  Do not point it at real configuration.

## Build and validate
Requirements: Git, Java 21 JDK, Android SDK 36 plus build-tools 36.0.0,
Python 3, FFmpeg and ffprobe with VP9 support. Use a Linux x86_64 worker, enough
space for Gradle, SDK and source, and supported connectivity to public
dependency repos during setup. No emulator or Docker required. Upstream
Gradle wrapper pins 9.9.2. Use ANDROID_HOME and JAVA_HOME or install a
local toolchain inside .toolchain.

```bash
./scripts/fetch-upstream.sh
./scripts/run-native.sh                            # Native cell smoke test
# First generate the 60 tlottie PNGs per staged scene (see tlottie-experiment).
./scripts/run-native.sh -PrendererBatch=true       # 10 staged chat scenes
python3 scripts/encode.py                          # Refuses incomplete captures
```

A successful smoke produces output/native-cells.png. A successful batch
produces 10 frame directories, 5 standard gifts and 5 collectible transfers;
84 frames each. The encoder checks key-frame differences and asserts
VP9/360×640/24 fps/3.5 s via ffprobe. Visually inspect outputs in addition to
checking encoding. See status notes or build logs for the last actual run;
the presence of these scripts alone does not mean footage was validated.

Telegram code remains under its original license; source fetched in
.upstream is not bundled with this harness. This demo itself is not
associated with Telegram.

## Verified demonstration (2026-12-25)

The offline Android test rendered **840 native canvas frames** and both tests
passed using the cached-Gradle test runtime (`RENDER_BATCH=true ./scripts/quick-test.sh`).
FFmpeg produced ten silent VP9 WebM clips; ffprobe checked 84 decoded frames
each, 24 FPS and 3.500 seconds, at 360×640. The static proof image contains
original message cells, timestamps and delivery checks. Five clips use original
ordinary gift cards; five use the original collectible transfer card.

Headless accommodation: the fixture initializes an offline ApplicationLoader,
seeds the actual APK string table in memory, provides offline networking values,
and translates the tiny particle-bitmap blur JNI call to a host implementation
of its premultiplied separable triangular convolution. The chat-bubble and gift-
card drawing code is unchanged. The animated drawings are fictional,
but computed by the same upstream tlottie engine; the header, absence of the
Telegram composer in these scenes, and background mean this is not a full
pixel-identical screen. Some current cloud-language-pack gift strings revert to
the English strings embedded in the pinned app source.

## Native header and composer variant

The optional chrome variant puts original Telegram `ActionBar`,
`ChatAvatarContainer`, `AvatarDrawable` and `ChatActivityEnterView` components
around the existing test chat. The small Linux JNI bridge feeds actual
Telegram's tlottie rendering into the same original `RLottieDrawable` icons.
It only supports local unmodified vector icon resources needed by this fixture.
This is not a port of the networked chat Activity or a full Android system.
The harness arranges the components, chooses a fixed palette/viewport and
controls events and sample timing; it does not draw the header/composer itself.

```bash
./scripts/fetch-upstream.sh
./tlottie-experiment/build_and_test.sh
(cd tlottie-experiment && python3 make_scenes.py)
./scripts/build-host-lottie.sh
./scripts/run-native.sh -PrendererBatch=true -PrendererChrome=true -PrendererOutput=output/chrome-v2
# Or, after a Gradle pass, the fast runtime-only test:
RENDER_OUTPUT="$PWD/output/chrome-v2" RENDER_CHROME=true RENDER_BATCH=true ./scripts/quick-test.sh
python3 scripts/encode.py --output output/chrome-v2 --scale 2
```

The native layout is measured at 360×640 logical pixels and rasterized with
a 2× Android Canvas transform (720×1280), rather than upscaling video frames.

Verified the optional native UI chrome batch on 2026-12-25: ten scenarios,
840 images drawn by original Android View implementations, VP9 720×1280 at
24 FPS and 3.500 seconds, no audio. The alternate MP4 is a transcode of one
verified scenario. Media uses authored demo artwork, not a buyer's or
seller's real Telegram content. Resource fallback leaves some native
system labels in English in otherwise Russian demo conversations.

## V3 dark glass experiment (opt-in)

Do not treat the optional V3 render as a screenshot of a real Telegram account.
It uses the original pinned built-in `Dark Blue` theme (accent ID 9, the existing legacy slate/blue accent; ID 0 is the home
blue/purple-accent variant),
`Theme.reloadWallpaper(false)`, bundled wallpaper mask and
`MotionBackgroundDrawable`, `ActionBar.setupGlass`,
`ChatAvatarContainer`, `ChatActivityTopPanelLayout`, `PinnedLineView`,
`ChatInputViewsContainer`, and `ChatActivityEnterView`. Inset and frame
composition are explicitly provided by the test. The pinned panel uses the
same native child classes and geometry of the simple pinned text case in
`ChatActivity.createPinnedMessageView`; the whole ChatActivity is not run.

`scripts/build-host-mesh.sh` extracts and compiles the original pinned C++
mesh gradient, soft-light, alpha-inversion and multiply routines from
`TMessagesProj/jni/image.cpp` unchanged, wrapping only Android Bitmap transport
for the Linux JVM. No wallpaper/colors are manually redesigned. The JVM SAX fallback uses Telegram's
original SVGHandler in namespace-aware mode. The test-only empty-path shortcut
is disabled **only on the parser's thread during rasterization**; the resulting
ARGB mask is converted using Android Bitmap.extractAlpha(). The original
default Dark Blue wallpaper mask and palette (including the default 38%
pattern intensity) are selected through the built-in theme.

The glass is the original Telegram frosted drawable with an offscreen bitmap
source, not the device's optical GPU RenderNode effect. The blur is a 36dp
host triangular blur over the static wallpaper using the same previous CPU blur
adapter; exact Gaussian RenderEffect and dynamic content behind glass are not
yet verified. Real Android SystemUI status/navigation icons and IME keyboard
are outside this app-only fixture, and are not painted as imitations. V3 uses
360×800 logical → 720×1600 native bitmap and a configurable message font
(default 20dp for the reference's enlarged text). As before, all content and
animated drawings are fictitious and visibly labelled ПОСТАНОВКА.

```bash
./scripts/build-host-mesh.sh
RENDER_GLASS=true RENDER_FONT_SIZE=20 RENDER_ACCENT=9 RENDER_OUTPUT="$PWD/output/glass-v3" ./scripts/quick-test.sh
```

Check `native-dark-glass-preview.png` visually. This is a separate opt-in
still; no batch V3 videos are produced by it.

**Verified V3 still (2026-12-25):** The corrected 720×1600 PNG passed the
native JVM fixture with 51,652 nonzero pixels in the original bundled SVG
mask; all screenshot pixels were opaque, and an empty chat background sample
had 5,006 high-frequency horizontal color changes corresponding to the
visible pattern. Actual checked screenshot uses the built-in Dark Blue accent
9, 20dp text and the genuine app's rounded glass, pinned bar, message and gift
cells, and composer. No fake Android SystemUI icons or keyboard are drawn.

### Measured V3 performance and fonts

The full corrected Gradle entry point passed in 54 seconds on the already
populated cloud cache. Its PNG and a separate warm runtime PNG are
byte-identical to the originally delivered screenshot, SHA-256:
`028a9c9dc1e120783717873627474c4cc16876a693b64720f9467b3bcd921681`.
This is a fixed staged scene, not a guarantee of determinism for every chat.

The warm benchmark invocation (same environment):
```bash
RENDER_GLASS=true RENDER_FONT_SIZE=20 RENDER_ACCENT=9 RENDER_BENCHMARK_FRAMES=12 RENDER_OUTPUT="$PWD/output/glass-v3-bench" ./scripts/quick-test.sh
```
Observed sample: fixture native app/theme setup 4682.47 ms; wallpaper
704.88 ms (includes standalone debug PNG); CPU static frost 342.58 ms;
view construction 1238.94 ms; layout 83.54 ms; first draw + bitmap allocation
364.71 ms; final PNG compression 155.56 ms; timed fixture total 7572.70 ms.
Full command 15.753 s elapsed including javac/JVM/test startup and 12 extra
draws. Cached static draws averaged 74.33 ms (70.86–76.18 ms), without
remeasuring/re-layout, PNG output or video encoding. **These are still-render
measurements, not a V3 video throughput claim.** V2's original 840-frame run
took about 73 s before encoding; V3 batches remain untested.

The unchanged Telegram `Theme.chat_msgTextPaint` and `chat_timePaint` use the
Android default sans-serif family; Robolectric native runtime's actual
`fonts/fonts.xml` maps it to Roboto Regular weight 400. Runtime confirmed the
20.0px logical chat paint, 12.0px time paint, `useSystemBoldFont=false` and
the bundled `fonts/rmedium.ttf` (Roboto Medium) loaded. Telegram's original
`AndroidUtilities.bold()` uses that asset with its builder weight setting
700; `ChatAvatarContainer` original glass title is 17.5dp, subtitle 13.5dp;
the composer is 18dp and the pinned text 14dp. The native runtime also
includes Android Noto fallback fonts. Source raster drawable density is
MDPI with a 2× native Canvas bitmap; raster icons can look softer than on an
actual xhdpi device. A further native-density profile is a separate task.

## V4: true Android xhdpi profile

This optional profile changes **density**, not design or post-processing.
Robolectric's Android configuration is `w360dp-h800dp-xhdpi`, runtime
density 2.00 / 320dpi, display 720×1600 pixels. All layout geometry is
computed from the same upstream DP dimensions at runtime. The final Bitmap
and Canvas are **720×1600, scale 1**. Android selects the true density-specific
drawables and renders text at physical pixel size. The original theme,
built-in accent, wallpaper, pinned panel geometry, and fictional staged
scene remain unchanged.

The actual overflow uses the upstream `ComposeDrawable` from ChatActivity,
with the original `R.drawable.ic_ab_other` bitmap and hidden `mini_attach`
overlay for a normal chat. The handset is the original vector
`R.drawable.call`. The source has 24×24 mdpi, 36×36 hdpi, 48×48 xhdpi and
72×72 xxhdpi lossless WebP overflow assets. Runtime V4 explicitly verified
`res/drawable-xhdpi-v4/ic_ab_other.webp`, source bitmap and intrinsic size
48×48, density 320, while the handset remained VectorDrawable. No arbitrary
sharpening, font swap or icon recreation is performed.

```bash
./scripts/run-native.sh -PrendererGlass=true -PrendererTrueDensity=true -PrendererFontSize=20 -PrendererAccent=9 -PrendererOutput=output/glass-v4
# Cached developer fixture, optional repeated static-draw benchmark:
RENDER_GLASS=true RENDER_TRUE_DENSITY=true RENDER_FONT_SIZE=20 RENDER_ACCENT=9 RENDER_BENCHMARK_FRAMES=12 RENDER_OUTPUT="$PWD/output/glass-v4" ./scripts/quick-test.sh
python3 scripts/compare-density.py output/glass-v3/native-dark-glass-preview.png output/glass-v4/native-xhdpi-glass-preview.png
```

Measured actual warm-run result: native setup 5210.80 ms, wallpaper
1098.19 ms, static frost 2702.97 ms, view construction 1408.12 ms,
layout 98.68 ms, draw+allocation 441.17 ms, PNG 123.09 ms; fixture total
11083.05 ms. Full quick command 21.875 s with javac/JVM/test startup and
12 repeated native still draws (80.89 ms mean, 71.54–93.08 min/max),
no relayout, PNG or encoding in repeated timings. The screenshot is fully
opaque. Original native SVG mask 720×1480 contains 144,487 nonzero alpha
pixels. Body 40 physical px and time text 24 physical px are the same
20dp and 12dp values; bundled Roboto asset loaded. Pixel snap/edge
comparison in fixed regions (luminance threshold core ≥235,
transition 90–234): three dots V3 72/108 core/transition vs V4 132/24;
the handset 350/68 in both; header title core fraction 0.245→0.681.
Regular chat text fraction 0.662→0.671.

V4 still was visually inspected, preserving visible ПОСТАНОВКА and the
fictional pinned demo statement. Actual SystemUI status/navigation glyphs,
IME, genuine remote gift media, full live ChatActivity, and optical GPU
refraction remain outside the test harness. No V4 batch videos are produced
until the preview is reviewed.

**Full V4 Gradle entry point verified:** build successful in 56 seconds
with populated caches; reproduced V4 preview byte-identically at SHA-256
`6d120b193bd9841996affbd669b83ff3105d588bb2ed5175c931ade03301f0a7`.
The original visual test and full Gradle test each execute the native
xhdpi scene; inactive profiles are skipped.

## V5: explicit device typography configuration

Optional stock or local-font profiles live under `profiles/`. They keep
true xhdpi rendering, the same built-in theme/wallpaper and fictional demo
chat from V4. The default `android-default` profile preserves Android's
Roboto system sans family and Telegram's bundled bold asset. The independent
`noto-sans` profile uses the included Noto Sans variable font under SIL OFL
1.1, not a purported OEM font.

On the Android 35 JVM only, `DeviceTypographyProfile` builds an actual
Android `FontFamily` from local regular/medium/bold files, with optional
variable settings, TTC indices, and italic/boldItalic files. It builds the
native Typeface using Android's original sans-serif system fallback
collection and updates Android's native system font map before Telegram's
text paints/views are constructed. It replaces only ordinary sans-serif
and regular/medium system aliases; condensed/thin, serif, monospace,
emoji, script fallback, and Telegram's explicit font asset paths are not
substituted. It runs one isolated profile at a time and restores the
system map/config after the fixture. The app's existing
`AndroidUtilities.bold()` branch is selected by `systemBold`: false uses
Telegram's bundled Roboto asset; true uses Android system weight 500.
No custom stroke or simulated font is painted over message cells. V5 applies
to the native dark-glass preview path (`rendererGlass=true`); the older
V2 ten-clip batch path has not yet been migrated to this profile system.

The profile properties are:
- `name`, `mode=android-default|local-sans`
- `regular`, `medium`, `bold` local file paths (required for local-sans),
  relative to the profile; optional `regularVariation`, `mediumVariation`,
  `boldVariation`, corresponding `*TtcIndex`, and `italic`/`boldItalic`.
  Only use font files you own or may license for this use.
- `messageFontSize`: Telegram chat size in dp (UI's independent setting).
- `platformFontScale`: actual Android Resources Configuration.fontScale;
  affects SP-based text only. Telegram uses DP explicitly in many places,
  so it correctly does not resize every element.
- `systemBold`: opt into Telegram's original system-bold branch.
- `highContrastText`: actual Android `HardwareRenderer.setHighContrastText`
  preference (false by default).
- `highContrastStyle=native|outline`: preserve the runtime's default
  high-contrast background rectangles, or select the original upstream
  Layout flag-disabled glyph outline branch in this isolated host.

```bash
./scripts/run-native.sh -PrendererGlass=true -PrendererTrueDensity=true -PrendererTypography=android-default -PrendererOutput=output/typography-roboto
RENDER_GLASS=true RENDER_TRUE_DENSITY=true RENDER_TYPOGRAPHY=noto-sans RENDER_OUTPUT="$PWD/output/typography-noto" ./scripts/quick-test.sh
RENDER_GLASS=true RENDER_TRUE_DENSITY=true RENDER_TYPOGRAPHY=android-high-contrast-outline RENDER_OUTPUT="$PWD/output/typography-contrast-outline" ./scripts/quick-test.sh
RENDER_GLASS=true RENDER_TRUE_DENSITY=true RENDER_TYPOGRAPHY=android-high-contrast RENDER_OUTPUT="$PWD/output/typography-contrast" ./scripts/quick-test.sh
# Example user-provided licensed fonts in a custom profile:
RENDER_GLASS=true RENDER_TRUE_DENSITY=true RENDER_TYPOGRAPHY=profiles/my-font.properties RENDER_FONT_SIZE=22 RENDER_PLATFORM_FONT_SCALE=1.2 RENDER_SYSTEM_BOLD=true RENDER_OUTPUT="$PWD/output/custom-typography" ./scripts/quick-test.sh
```

Profiles do not pretend to model arbitrary OEM UI, font hinting, system
navigation bars or IME. Native hidden API availability is specific to the
pinned Android 35 headless test runtime. The fixture logs native measured
text widths, compares real glyph rasters, and validates font map, serif,
monospace and emoji fallback preservation rather than assuming a successful
configuration from filenames. See `docs/v5-verification.md` for the
actual tested outputs, timings, pixel results, and remaining limitations.

Actual accessibility support (not a manually drawn outline): the Android 35
framework default places solid rectangles behind text layouts, but native
Canvas itself draws the original black glyph border. The outline profile
sets the exact upstream `com.android.graphics.hwui.flags.Flags`
`highContrastTextSmallTextRect=false` in this isolated JVM; native HWUI
contrast stays enabled. This reproduces the older branch without changing
Telegram text views or painting our own borders. Both variants were tested.
The framework flag and contrast preference are restored at fixture exit.

Optional diagnostic:
```bash
RENDER_HIGH_CONTRAST_PROBE=true RENDER_OUTPUT="$PWD/output/contrast-probe" ./scripts/quick-test.sh
```
This runs the actual framework high-contrast-text switch and compares
software Canvas pixels. Optional `RENDER_PROBE_RENDER_NODE=true` tests
actual hardware RenderNode capture availability. An unchanged pixel image
or unavailable API is an explicit limitation, not an instruction to draw a
black stroke.

## V6: persistent native viewport capture (screen-recording-style)

This path opens one offline xhdpi V5 viewport and keeps its native views alive.
The static chrome and stable native message rows are raster-cached. It invokes
Telegram's original `ChatListItemAnimator.animateAddImpl` for each staged row,
seeks the resulting actual Android `ValueAnimator` at the media clock, and
composes the scroll position from the original native translate value. No
invented incoming easing is used. It is not a real OS screen recorder or the
online `ChatActivity`; event sequencing, viewport composition and bottom
anchoring are provided by the test fixture. It does not duplicate the whole
Android app, SystemUI or real keyboard.

The gift uses `RLottieNative` / Telegram-pinned host `tlottie` to update one
mutable Android bitmap; the original `ImageReceiver` and card draw that asset.
The renderer reads full native bitmap bytes with verified pixel channel order
and streams the same buffers directly to a separate local FFmpeg process
(`rawvideo` stdin, H.264, no audio). No screen frame PNG staging, no Chromium,
no Android emulator. A contact sheet created afterward is for QA only. The
recording path renders one six-second synthetic staged scene; it is separate
from the V2 ten-clip generator.

Use the already set-up SDK/JDK/host adapters described above, then:

```bash
# Cold/normal Gradle entry; only original local gift JSON is needed for V6.
./scripts/run-recording.sh
# Warm record: retain original layout/cache and sample a constant-FPS timeline
RENDER_QUICK=true RENDER_OUTPUT_DIR=output/recording-deterministic ./scripts/run-recording.sh
# Wall-clock paced: missed capture slots duplicate the previous real frame
RENDER_QUICK=true RENDER_CAPTURE_CLOCK=realtime RENDER_CAPTURE_FPS=30 RENDER_OUTPUT_DIR=output/recording-realtime ./scripts/run-recording.sh
# Any validated V5 typography profile can be selected:
RENDER_QUICK=true RENDER_TYPOGRAPHY=noto-sans RENDER_CAPTURE_FPS=24 RENDER_OUTPUT_DIR=output/recording-noto ./scripts/run-recording.sh
```

Deterministic mode renders every logical frame at the chosen fixed media time,
not necessarily in real time. Real-time mode paces to wall-clock deadlines,
records actual native captures and duplicates the prior captured frame for
missed nominal slots, preserving six seconds of constant-FPS video. The
metrics distinguish capture wall time/throughput and dropped capture slots,
initialization, native draw/readback, pipe and encoder drain. The FFprobe
verification checks codec, dimensions, cadence, frame count, duration and
absence of audio; a decoded gift-region crop must show motion. The renderer
also checks native animator interior samples and animated visible gift pixels.

### Local gift importer integration

Optional separate `gift-importer` checkout provides read-only catalog adapters
and a content-addressed asset cache. Only authorized credentials and rights-
cleared media should be used in that separate tool. The renderer never contacts
Telegram or asks for credentials. Translate a previously verified local import:

```bash
python3 scripts/prepare-imported-recording.py --importer /path/to/gift-importer --manifest /path/to/cache/collectible-demo.json --name importer-collectible
RENDER_QUICK=true RENDER_RECORDING_GIFT=tlottie-experiment/.generated/v6-assets/importer-collectible/recording-gift.json RENDER_OUTPUT_DIR=output/recording-imported ./scripts/run-recording.sh
```

The adapter re-verifies importer hashes/rights and decodes local TGS JSON. It
copies only explicitly staged title, model and pattern labels, backdrop colors
and verified local asset bytes into the renderer. The original card, RGBA
native model animation, `StarGiftPatterns` layout and `SwapAnimatedEmojiDrawable`
place the pattern; the latter renders the first native Lottie frame or a
verified local bitmap according to the asset. No actual serial/ownership or
transfer identity is created. V6 motion requires animated TGS main model;
unsupported static or WebM inputs fail explicitly. All scenes remain visibly
marked as staged `ПОСТАНОВКА`. Public catalog access does not imply a license
for commercial use of someone else's art. The verified sample uses only
original synthetic art. See the separate importer README for API constraints.

V6 verified: see [`docs/v6-verification.md`](docs/v6-verification.md) for all
actual performance metrics, native animation proof, imported fixture outputs,
exact video hashes and the V5 visual regression. The offline fixture also now
suppresses unrelated background account database initialization under the
explicit offline property; it never creates/opens a production SQLite store.

## V7: optional keyboard-open profile and genuine Telegram draft

Two original, deliberately generic static keyboard layers (Russian ЙЦУКЕН
and English QWERTY) are supplied for staged previews. Neither is Gboard.
The external keyboard visual is kept separate from the real Telegram native
composer, as Android IMEs are separate windows. The native input container
receives an actual configured IME inset; `checkInsets()`/native layout
place its real composer above the keyboard. Existing message rows are
bottom-anchored and clipped to the smaller chat viewport. The layer remains
open throughout this optional six-second recording; opening/closing and
actual keyboard keypress/autocorrect animation are not implemented.

The fixture enters a fictional draft as grapheme prefixes through the real
`ChatActivityEnterView.setFieldText()`, validates EditText and selection,
uses the original `checkSendButton(false)` to settle native mic/send states,
and clears the draft at the staged outgoing event. Its offline delegate
blocks actual sending, typing notifications, attachments and recording.
Only the composer layer is redrawn when the draft changes. The keyboard
bitmap is static and never claims to run an actual Gboard IME.

```bash
# Original generic Cyrillic preview (matching Russian typed draft):
RENDER_QUICK=true RENDER_KEYBOARD_MANIFEST=generic RENDER_OUTPUT_DIR=output/recording-keyboard-ru ./scripts/run-recording.sh
# English generic preset with an English draft:
RENDER_QUICK=true RENDER_KEYBOARD_MANIFEST=generic-en RENDER_OUTPUT_DIR=output/recording-keyboard-en ./scripts/run-recording.sh
```

To use a user-authorized real Gboard **keyboard-only visual crop**, the separate
`keyboard-layer` tool verifies PNG integrity/dimensions, requires reviewed
keyboard-only content and authorization for staged use, and strips image
metadata. It accepts a manually supplied local crop, not a Gboard APK or an
unreviewed full screenshot. Remove chat content, personal suggestions, account
identifiers and private notifications before supplying the image.

```bash
python3 /path/to/keyboard-layer/keyboard_layer.py import-crop \
  --source /path/to/reviewed-keyboard-only.png \
  --output profiles/my-keyboard --includes-nav --reference-nav-px 48 \
  --reviewed-keyboard-only --authorized-for-demo
RENDER_QUICK=true RENDER_KEYBOARD_MANIFEST=profiles/my-keyboard/keyboard.json RENDER_OUTPUT_DIR=output/recording-keyboard-crop ./scripts/run-recording.sh
```

`KeyboardLayerInput` re-verifies the local hash/dimensions, kind/provenance,
opaque PNG and safe local path. For a crop without navigation bar choose
`--excludes-nav`; the native composer inset accounts for it and the preview
uses a neutral bottom strip. Assets can be width-scaled to the actual
viewport if needed. The supplied verified generic profile is 720×580px
(including nav48px), exactly 720px wide and unscaled at V7 xhdpi.
No user screenshot/Gboard pixels were available for the test; only the
original synthetic keyboard assets were used. A licensed crop controls
appearance, not live input behavior, and must not be represented as the
Gboard application actually running.

See [`docs/v7-verification.md`](docs/v7-verification.md) for verified output,
actual native composer geometry, draft checks, capture timing and limitations.
