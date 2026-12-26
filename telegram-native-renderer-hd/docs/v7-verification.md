# Verified V7 optional keyboard-open mode (2026-12-25)

The original verified V6 native row animator, true xhdpi Android Skia and
native gift renderer are unchanged. V7 also uses the original
`ChatInputViewsContainer`, `ChatActivityEnterView` and native EditText with
its own send/mic/attach behavior. The keyboard is an external, explicitly
labeled original generic visual layer. No proprietary Gboard binary or real
user screenshot was used; no actual IME service, actual input events or
personalized suggestions are running. The manifest supports a separately
user-reviewed, authorized keyboard-only Gboard visual crop.

## Russian keyboard sample

- 720×1600 true xhdpi (320dpi); 720×580 original Cyrillic keyboard artwork,
  unscaled, includes a synthetic navigation strip 48px.
- Native max/IME bottom inset: 580px, delta to closed nav 532px.
- Native input bubble bottom: 1002px, external visual top: 1020px, gap 18px
  (original 9dp). The native composer and list move to the open-inset state.
- The real editable field receives grapheme-safe prefixes of the fictional
  `Вот любимый!` using native `setFieldText`, and its real text and cursor
  selection must agree. 14 updates: initially empty, all 12 graphemes, then
  empty again at the local outgoing message event (1100ms). Native send icon
  is visible during typing and mic returns afterward. No send method used.
- The native composer delegates needed for local view notifications are
  inert; any attempted send/typing notification/attachment/recording call
  throws. No actual messages or gift transfers ever occur.
- Full native Gradle test PASS in 1m10s, six total test methods with five
  intentionally skipped, 0 failures. FFprobe verifies 6.000s silent H.264
  MP4, 720×1600, 30/1 FPS, 180 decoded frames, no dropped captures in
  deterministic mode. Native animator 250ms, 7 interior samples per event,
  118 source native gift updates, 49 distinct decoded gift-region frames.
- Native view initialization 10.850s; layer cache 0.640s; capture loop
  2.5241s (71.311 actual native captures/sec), p50 10.564ms/p95 31.998ms;
  8 captures exceeded 33.333ms frame budget, but deterministic mode missed
  none. Native draw mean 6.720ms, raw copy mean 0.457ms, pipe total 1152.120ms,
  encoder drain 31.766ms. Real-time-paced keyboard mode was not benchmarked
  separately, so do not equate faster deterministic throughput with zero
  wall-clock drops.
- Keyboard profile capture metrics: 14 draft-layer updates; max 12 graphemes.
  A decoded eight-frame QA contact sheet and a separate full-resolution
  screenshot at 0.98s were visually inspected. Actual editable draft and
  send button are native; the keyboard visual is clearly marked
  `ДЕМО КЛАВИАТУРА`, not purported actual Gboard pixels.

Hashes:
- Verified Russian keyboard MP4 (1,156,654 bytes):
  `2db9601a041538c2ae99d26586be4e3f24d02dee40b87eabaaac2987abe649a2`
- QA screenshot of encoded native draft at 0.98s (720×1600):
  `5bb29a580f7369faae8273399415630ece15d47d3aae650fc5594950204e86c4`
- Authored Cyrillic keyboard source PNG:
  `5b1b84372cb520407370df07351b4cb00acece78993f0e551fa6e671dfe8bed9`
- Authored English keyboard source PNG:
  `88c3bb4f6270aeae3acff3d529c73dbf7a9b11867b38f791c09b555ffd91b01e`

An earlier English generic keyboard asset confirmed native typing/inset
behavior but showcased Russian draft text; it was corrected with language-
matched presets before final Russian verification. The keyboard-only asset
producer/validator is separate source (25 offline tests covering Cyrillic
and Latin original art, manifest/hash validation and safe crop workflow).
The renderer revalidates the manifest/hash itself. The test only uses the
supplied original synthetic art; no test of real user Gboard pixels has been
conducted. The layer stays open throughout the demo (no keyboard open/close
animation). Native input layer is cached and redrawn on actual draft changes;
no full-screen PNG intermediate is used for recording. QA PNGs are extracted
only after the video is encoded.

## English preset and disabled-mode regression

Final English preset with actual native `My favorite!` draft also passed its
native quick-test and FFprobe verification: 180/180 frames, 6.000s 30 FPS,
720×1600 H.264 silent, 14 native draft updates, 12 graphemes, 49 distinct
decoded gift crop frames. Capture loop 2.5044s (71.873 actual captures/sec),
P95 31.869ms, zero skipped deterministic slots. MP4 SHA-256
`31fed06bcd2ec6d6b3dc5ae329392543e7144907092649ad6f3365125ace1fd3`.
The optional keyboard-disabled V5 outline render still reproduces exactly
its prior `dcaafe914962e741684d20f80c28a9adf596f4a75f53f4ff173b4d894e47d19b`
PNG SHA-256, with zero test failures.
