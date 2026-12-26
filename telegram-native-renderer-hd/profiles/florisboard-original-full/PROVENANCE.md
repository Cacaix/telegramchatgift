# Verified original FlorisBoard full native host keyboard

Actual original upstream source:
https://github.com/florisboard/florisboard/tree/v0.5.2
commit 2e82060251897226c0739b9f52d1d051b02305fb.
Apache-2.0 LICENSE included. Original TextInputLayout, Smartbar,
TextKeyboardLayout, Snygg theme and popup controller, original bundled
Russian ЙЦУКЕН resources and original Floris night theme.

Test result: 1/1 passed using Robolectric 4.18.1 native graphics API35,
xhdpi. Actual original Compose pointer down/up for eight individual
Russian characters, with genuine pressed key and popup state assertions;
actual original InputEventDispatcher event payloads observed. No Android
emulator, proprietary keyboard, instrumented device, account, private
chat, or actual gift/send transactions.

The 31 original PNG samples contain six distinct actual UI states,
including native Smartbar, 720×505 opaque pixels. Event timestamps are
scripted deterministic media samples, not a wall-clock system screen
recording. Each staged send boundary is explicit and separate from the
original dispatcher events. The original host app has narrow bootstrap
and AssetManager host platform compatibility fixes, and a default-no-op
Modifier passthrough to identify native keyboard subtree. Actual visual
resources, key layout, Smartbar, pressed state and popups are original.

The native Telegram renderer consumes the observed dispatcher payloads
and validates that real ChatActivityEnterView text and cursor match
every original cumulative event and staged clear. Actual native
ChatMessageCell outgoing message text is asserted against each original
dispatcher burst. Native ChatListItemAnimator handles row movement and
scrolling, native gift card and animation use staged fictional data.
The fixture is a simulation, not a live system IME/service or a
Telegram session. Every scene has visible ПОСТАНОВКА/demo label.

Timing (original source samples + 400ms clip offset):
- 0.7s д, 1.1s да; staged send and clear 1.4s;
- 2.4s с, 2.8s сп, 3.2s спс; staged send and clear 3.5s;
- 4.5s р, 4.9s ра, 5.3s рад; staged send and clear 5.6s.
The actual capture trace in original-evidence/trace.json and verified
native Telegram composer trace under verification/ are included.

Independent encoded verification: H264 720×1600, 30 fps, 315/315
decoded frames, 10.5s, silent, no duplicates due missed capture slots,
49 distinct decoded gift-region frame hashes, 95 distinct decoded
keyboard-region frame hashes, 6 distinct original UI states drawn.
Native capture processing 3.4160s, scene initialize 11.738s and cache
initialize 0.762s; original keyboard host compile/render startup is
separate. These figures are deterministic rendering throughput, not
real-time device playback or fresh build duration.
