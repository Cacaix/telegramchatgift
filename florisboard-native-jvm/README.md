# FlorisBoard v0.5.2 native JVM/Skia host capture

## Live text input

[LiveTypingTest.kt](live/LiveTypingTest.kt) runs the original FlorisBoard layout,
Smartbar, popup controller, dispatcher, KeyboardManager, EditorInstance and
FlorisImeService on Android API 35 under Robolectric. The host connects the service
to the focused Android EditText using the view's own InputConnection and forwards
selection updates. This replaces the Android system binding step for this test.
The host never assigns the requested string to the field. For each grapheme it
checks the actual field contents and selection after a simulated touch.

The [optional HTTP renderer](../docs/http-api.md#live-keyboard) starts the same
driver as a warm worker in a separate JVM. Each job gets a private FIFO. The
worker sends the idle layout followed by the actual committed grapheme and
its touch states. Telegram commits the whole string via its own InputConnection
and verifies the expected prefix. A 112 px transparent margin above the 505 px
keyboard preserves popups over the composer. The worker resets the editor and
Russian layout and clears temporary emoji history at the end of each scene.
The standalone commands below save captures to disk independently of Telegram.

Use the pinned checkouts, patches, SDK, JDK and environment described under
[Reproduction](#reproduction). Run from the patched FlorisBoard checkout. Keep
the scripts, [Gradle init script](live.gradle) and `live/` together.

```bash
driver=/path/to/TelegramChat/florisboard-native-jvm
printf %s 'Привет, Telegram! 2026 год.' | bash "$driver/run-live.sh" /tmp/floris-normal
printf %s 'Привет! 👩🏽‍💻 Ещё 5 минут 👍🏽❤️' | bash "$driver/run-live.sh" --compact /tmp/floris-small
```

Supply a new or empty output directory. The Linux runner accepts 1–4096 UTF-16
units from stdin, including any trailing newline. It saves the local message,
press and release frames, cursor positions, popup counts and memory samples.
Use fictional messages. Each run produces fresh images. The first run builds
the test classpath with Gradle, then a separate JVM runs the input test.
Rebuild with `bash "$driver/run-host-test.sh" --live-classpath` after changing
dependencies. The original snapshots below still use the neutral receiver.

The test taps visible Russian and English letters, Shift, language and symbol
switches, spaces, digits and punctuation. It holds Е/е and Ь/ь and selects
Ё/ё, Ъ/ъ and extended punctuation in the native popup. Double-space period
correction is disabled to preserve the input. A missing key or text mismatch
stops the process with a nonzero exit code. Only a successful run writes
`trace.json`.

A media-mode action opens FlorisBoard's original `MediaInputLayout`. The
detached host populates the Recent tab with up to 24 different keys from
the reply and fills unused slots with common emoji. It uses no personal
history. Each emoji is selected by a real pointer down/up over its native
TextView. The host highlights that view on press so that silent video also
shows the selection. The complete result is read back from Android, including
skin tones, variation selectors, flags, keycaps and ZWJ sequences. Each
commit is one length-prefixed Java UTF string (stream version 2).

The shared [emoji list](../studio/resources/emoji.json) comes from the
[FlorisBoard v0.5.2 root data](https://github.com/florisboard/florisboard/blob/2e82060251897226c0739b9f52d1d051b02305fb/app/src/main/assets/ime/media/emoji/root.txt),
generated from CLDR 45 ([Unicode license](../studio/resources/Unicode-LICENSE.txt)).
The Docker packager checks all 3,773 keys against the merged IME assets.
[prepare-emoji.sh](prepare-emoji.sh) verifies and caches
[Noto Color Emoji v2.047](https://github.com/googlefonts/noto-emoji/releases/tag/v2.047)
([OFL 1.1](NotoColorEmoji-LICENSE.txt)) for keys missing in the host's older
system font. Keep it alongside the other scripts. Set `FLORIS_EMOJI_FONT` to a
local copy of `NotoColorEmoji.ttf` for offline builds. Rendering is offline.
Telegram uses its bundled pack first and falls back to this font for
missing glyphs in the live build.

To exercise every catalog entry, bare variation and text key in one worker,
run this from the Studio repository with the prepared Linux host. The test
also checks multi-page replies, layout changes, cursor commits, press/release
packets and scene resets. It drains the frames without writing video files.

```bash
STUDIO_FLORIS_APP=/path/to/floris-052/upstream/app python -m tests.floris_acceptance
```

The trace reports Linux process RSS, peak RSS, anonymous RSS, used Java heap
in KiB and monotonic host time in milliseconds. The first sample already
includes the JVM, Robolectric, Android activity and FlorisApplication. Sampling
continues after layout, editor attachment, the first character and the last
character. The typing interval includes PNG compression and disk writes.
`--compact` selects Serial GC, a 24–128 MiB heap, two logical CPUs for JVM
ergonomics and tier 1 compilation. All IME features follow the same code path.
The heap limit alone does not bound process RSS.

## Original fixed-phrase capture

The original FlorisBoard full TextInputLayout and Smartbar are rendered with
Robolectric's Android Native Graphics in an isolated Linux JVM. No Android emulator,
Android account, live InputMethodService, real message transaction or external input.
This is the actual original keyboard composable, geometry, Snygg dark theme and
popup code; not an authored keyboard imitation. The official input event dispatcher
receives simulated pointer down/up events on actual computed original key bounds.
A neutral local receiver records the original emitted text; there is deliberately no
real OS InputConnection. Native Telegram demo sends are separately scripted.

## Exact upstream sources

- FlorisBoard stable v0.5.2, commit `2e82060251897226c0739b9f52d1d051b02305fb`
  (Apache-2.0): https://github.com/florisboard/florisboard/tree/2e82060251897226c0739b9f52d1d051b02305fb
- JetPref source revision `d6e12dda6517345dacc3682aa476a8448a71c34b`
  (Apache-2.0): https://github.com/patrickgold/jetpref/tree/d6e12dda6517345dacc3682aa476a8448a71c34b
  FlorisBoard pins a dated JetPref snapshot `20251119T222500Z-SNAPSHOT` which now
  returns HTTP 404. The selected official JetPref revision was committed at
  2025-11-19T22:24:31Z immediately before the snapshot timestamp, has matching pinned
  Kotlin/AGP/Compose versions, and built successfully. This is a source rebuild,
  not a byte-verified copy of the historical snapshot binary.

## Captures and verified evidence

`full-capture/trace.json` enumerates 31 **actual** PNG captures, each 720×505 px,
opaque. The original source selected actual Russian (ЙЦУКЕН) subtype and
`floris_night` theme. All native Smartbar and original button/popup art is intact.
8 key press/release pairs dispatched the actual text `даспсрад`. 3 staged messages:

| Text | Original typing window (scripted media timestamp) | Local fictional send boundary |
| --- | ---: | ---: |
| да | 0–700ms | 1000ms |
| спс | 1700–2800ms | 3100ms |
| рад | 3800–4900ms | 5200ms |

Final idle sample 5900ms. 6 distinct rendered pixel states; identical repeated
held/released/idle pixels are intentionally preserved as sampled states. The frame
and draft timestamps are scripted media labels, NOT a measured 30fps wall-clock
recording. Each original pointer-down/hold/up sample is genuinely rendered.
Navigation strip is not part of this capture. The actual original Smartbar is
rendered; it contains local default controls, no personal learned suggestions.
The host test checks original pressed state, popup composed, release clears popup,
original input dispatcher up/down event sequence and exact cumulative Cyrillic
payload. `text_commit_verified:false` honestly indicates no OS text commit.
`verification.json` reports the test and independent pixel/trace validation.

## Host adapters for the fixed-phrase capture

- Use original Gradle9.2.0 (official archive SHA256
  `df67a32e86e3276d011735facb1535f64d0d88df84fa87521e90becc2d735444`), AGP8.12.0,
  Kotlin2.2.20, actual Compose BOM2025.11.00. AGP8.12 is incompatible with later
  Gradle9.9.2's removed internal API. Pin already installed Build Tools36.0.0,
  resolve Android SDK platform36, and use Robolectric4.18.1, @GraphicsMode(NATIVE),
  API35 and actual xhdpi 360dp width. Filter official Maven repositories by Android
  artifact group. Remove build-time publication/coverage plugins only.
- Build the historical JetPref dependency from sibling source via Gradle composite.
  Skip FlorisApplication's unused native `dummyAdd` bootstrap smoke test and its
  NDK task (the only native function in this version, unrelated to keyboard).
- Robolectric returns recursive flattened asset names where Android AssetManager
  normally returns immediate children. Normalize directory enumeration and asset
  copy in two transport functions so the actual original bundled extension JSON,
  original locale/layout merger and original Snygg stylesheet load correctly.
- Detached host lifecycle observers did not consume the indexed resources reliably.
  Test invokes original private resource parser with original parsed extension
  objects; invokes original evaluator recomputation, public ThemeManager loader.
  These are actual upstream methods, not reconstructed resource or key data.
- Use original IME's ProvideLocalizedResources/ProvideKeyboardRowBaseHeight and
  FlorisImeTheme wrapper in a Compose test Activity. Add an optional default-no-op
  Modifier passthrough to TextInputLayout's original TextKeyboardLayout for a test
  tag. All original button, Smartbar, layout, popup and gesture code unchanged.
- Actual input event receiver is swapped for local in-memory evidence sink for the
  staged proof only. Actual original Compose pointer event hit-testing/dispatch
  drives the visual state. Android native PixelCopy or same attached original
  view's native Bitmap/Canvas capture is accepted only if it has genuine visual
  detail, measured width720 and opaque background. No external sends.

## Reproduction

Clone pinned official repositories as siblings `upstream` and `jetpref`; apply
respective patches `florisboard-host-proof.patch`, `jetpref-composite.patch` using
`git apply`. Copy `run-host-test.sh` outside the repo. Use trusted existing Android
SDK platform36 / Build Tools36.0.0 and Java17+ JDK. Optional `FLORIS_ROBO_M2` is an
existing verified Robolectric framework cache; optional `FLORIS_CACERTS` for an
approved network trust store. Run from `upstream`:

```sh
export FLORIS_TEST_FILTER=dev.patrickgold.florisboard.host.HostKeyboardCaptureTest.originalFullKeyboardWithMotionEvents
/path/to/run-host-test.sh
```

Use the official pinned Gradle wrapper by default. `FLORIS_GRADLE` can specify an
already verified local Gradle9.2.0 binary. The script uses the current environment
proxy if set; don't copy machine proxy settings between environments. Captures
are generated at `app/build/host-capture-full/`. The one-key baseline test has
separately verified native keys-only proof, but the full capture is recommended.

These staged visual assets do not prove any real Telegram transaction or message,
Gboard is not included, and the renderer should retain a visible demo disclosure.
The source licenses are provided alongside the patches. No private data or SDK
binaries are included in this archive.
