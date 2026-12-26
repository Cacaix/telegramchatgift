# V5 native typography verification (2026-12-25)

All experiments use the same staged fictional scene, pinned Telegram Android
source from V4, Robolectric native graphics Android API 35, xhdpi 320dpi,
720×1600 physical PNG / 360×800dp logical size, no canvas upscaling.
All delivered PNGs are fully opaque. Original upstream message cells,
header, pinned panel, composer and collector card remain; see README for
runtime/fixture limitations and original asset licensing/provenance.

## Tested outputs

| Profile | Native first scene time | SHA-256 PNG |
|---|---:|---|
| `android-default` | 9.779 s | `6d120b193bd9841996affbd669b83ff3105d588bb2ed5175c931ade03301f0a7` |
| `noto-sans` | 10.400 s (repeat), 11.606 s initial | `6bd0dd79c7f5e810ea8c43edb0233e3d0829fdf8d6e570467ae0e829d37753f7` |
| `android-high-contrast` | 10.764 s | `e037a0f6307064d8e526b7502a189a25b10b97af62a5ae311534d3d00d17a14e` |
| `android-high-contrast-outline` | 10.403 s | `dcaafe914962e741684d20f80c28a9adf596f4a75f53f4ff173b4d894e47d19b` |

Times cover initialization, wallpaper/frost, view setup, layout, drawing
and PNG export. They are first scene latency, not per-frame throughput or
video encoding. The default PNG matches verified V4 byte for byte; the
second Noto run matches the first byte for byte. The full Gradle cold
build resolved dependencies, compiled application and tests; initial
attempt (10m41s) hit transient Maven network failures, then successful
cached retry took 3m39s. Each selected quick-test profile passed its
native fixture (other fixtures skipped by their own config conditions).
Warm Noto repeat JUnit 14.839s, contrast default 15.951s, outline 14.737s.

## Native font measurements

At 40px body font: Russian probe “Покажешь свою коллекцию?” native default
554px across both profiles; Roboto medium 555px/bold 560px vs Noto native
medium 567px/bold 599px. Second phrase “Эти цвета невероятные” measured
447px Roboto, 459px Noto. The actual original Telegram chat `TextPaint`
returned the same measurements as the respective native system default.
The Noto system regular glyph bitmap was pixel-identical to the explicit
selected font raster and differed from stock by 5,826 pixels; full scene
changed 483,542 pixels, including native line wrapping and vertical layout.
Serif and monospace measurements were preserved (mono 288px), Android
emoji glyph availability remained true, and `AndroidUtilities.bold()`
followed its original bundled/system preference. Note that Noto Sans is an
independently licensed demo family, not a purported OEM font.

Overriding platform fontScale to 1.3 independently yielded 16sp=40.40px
while 16dp=32px, and Telegram's explicit 20dp chat font remained 40px. This
is Android's actual SP scaling behavior, not a canvas scale multiplier.

## Native accessibility contrast

The real Android hidden `HardwareRenderer.setHighContrastText` switch
changes the real Canvas query from false to true. A 300×120 direct-Canvas
probe changed 5,340 pixels with actual white glyphs and black borders.
The framework's current default places black rectangles behind layout
lines; that full scene changed 218,585 pixels from stock. The separate
outline profile selects the original AOSP Layout branch by setting just
`highContrastTextSmallTextRect=false` in the Java framework flags provider
and uses the native HWUI high-contrast glyph drawing already available
in this runtime. That full scene changed 88,897 pixels from stock; visual
inspection confirms black outlines, not rectangles or manual borders.
Original message text sizes and measurements remain unchanged. No
antialiasing filter, postprocessing or manually painted strokes are used.
The flag is a compatibility setting of this test JVM, not an assertion
that all devices/OEM builds enable the same default. Native GPU optical
refraction, actual SystemUI status/nav bar and IME remain out of scope.

Upstream references:
- [Android 35 Layout.java](https://android.googlesource.com/platform/prebuilts/fullsdk/sources/+/refs/heads/androidx-exifinterface-release/android-35/android/text/Layout.java):
  original background and flag paths, native Canvas query.
- [AOSP DrawTextFunctor.h](https://android.googlesource.com/platform/frameworks/base/+/3da1c92644c025a236770f37aaa3450402cb8d34/libs/hwui/hwui/DrawTextFunctor.h):
  original high-contrast native glyph drawing branch.

V5 is a verified preview pipeline; legacy V2 batch videos were not rerendered
with the new device profiles. This is not a full native Telegram app/runtime
and does not perform online messages, wallet or gift transfers.
