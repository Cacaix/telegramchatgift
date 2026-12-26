# Original FlorisBoard host-only motion bridge (V8)

Status: verified original host keys-only baseline. The pinned original
FlorisBoard native Compose test passes 1/1; a real pointer-down press on
its actual computed Russian «м» key renders the native preview popup,
and original dispatcher down/up produces «м». Five 720×425 frames
(2 distinct pixel states), with explicit evidence/Apache-2.0 provenance:
`profiles/florisboard-original-host/`. These are deterministic
media-time samples of original actual UI states, not a wall-clock screen
recording; no system IME session.

Native Telegram integration passed 6/6 tests and encoded 195/195 frames
of 720×1600 H264 at 30 FPS (6.5s, silent), then independently verified
49 distinct decoded animated gift-region frames. The native Telegram
draft changes from empty to actual «м» at 900ms and clears at staged
send 1600ms. Capture wall 2.592s after scene init 10.236s and cache
init .660s (75.2 capture fps). The 12 new strict import validator tests
pass. The full original Smartbar and three distinct typing bursts were then
verified 1/1 in the actual original host keyboard test, followed by
6/6 native Telegram fixture tests, exactly 315/315 H264 frames at
720×1600 and 30 FPS (10.5s), eight original native Telegram row
animations, 49 distinct decoded gift frames and 95 distinct decoded
keyboard region hashes. The native composer verified every original
dispatcher payload and staged clear: «да», «спс», «рад» with 8 individual
original key down/up events. Full reproducible profile and original
capture evidence: profiles/florisboard-original-full. Capture wall
3.416s after scene/cache initialization 11.738/.762s (92.2 capture fps;
original separate keyboard host process startup not included). 16
strict importer tests pass.

Pinned source: https://github.com/florisboard/florisboard/tree/v0.5.2
(commit `2e82060251897226c0739b9f52d1d051b02305fb`, Apache-2.0).
No Android emulator is used for the host route; no proprietary keyboard
APK or real conversation is involved.

The bridge receives opaque keyboard-only PNGs from the actual original
Compose view and observed original local event trace. It verifies source
pin, provenance, SHA-256, bounds, geometry, non-static pixel states,
bounded decoded cache, and the monotonic draft events. It composites the
original captured keyboard states alongside the actual native Telegram
`ChatActivityEnterView`; never generates new keyboard artwork or invents
key geometry or popup states. The Telegram draft changes according to the
observed dispatcher output, not merely a script independently typing a string.
This is replay of original host-rendered keyboard UI, not a live system
IME hooked directly into Telegram. The pointer event harness may use a
neutral original event receiver rather than an Android InputConnection.
The scene retains its visible staged label and fictional chat/gift data.

Replay the full already verified original host capture directly:

```bash
RENDER_QUICK=true \
RENDER_KEYBOARD_MANIFEST=profiles/florisboard-original-full/floris-motion.json \
RENDER_OUTPUT_DIR=output/recording-florisboard \
  ./scripts/run-recording.sh
```

The trace contains `source_commit`, `release`, `mode`, a verified
`event_trace_verified` flag, actual original capture timestamps/relative
PNG paths, observed draft events beginning with empty text at time zero,
the duration, optional explicit original dispatcher burst groups and separate media-time staged send boundaries, and real keyboard navigation/crop geometry. Never use a
generic or drawn keyboard image with the FlorisBoard provenance.

The existing V7 generic mode remains available as a separately labeled
generic demonstration; it is **not** branded FlorisBoard.
