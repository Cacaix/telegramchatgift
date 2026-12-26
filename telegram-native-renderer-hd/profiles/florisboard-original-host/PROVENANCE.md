# Original FlorisBoard native host key-state baseline

The captured pixels in this directory were produced by the actual open
source FlorisBoard project, release v0.5.2, commit
2e82060251897226c0739b9f52d1d051b02305fb.
Source: https://github.com/florisboard/florisboard/tree/v0.5.2

Original visual code: TextKeyboardLayout, FlorisImeTheme night theme,
Snygg rendering, KeyboardManager, PopupUiController. Russian ЙЦУКЕН
layout from the original bundled assets. Apache License 2.0 included.

Test: original Compose Android pointer down/up on the computed 'м' key;
assert original key.isPressed, original visible preview popup, original
dispatcher events and source payload. Test passed 1/1 on Robolectric
4.18.1 native graphics API35, xhdpi, host JVM. No Android emulator or
IME service, no account, no private text. Bootstrap-only original assets
transport fixes (immediate directory children in host AssetManager), original
resource parser and evaluator synchronization, and dummy native smoke
call excluded. No changes to original key appearance or popup code.

The original evidence comprises 5 time-labeled PNG samples, 2 distinct
pixel states (idle and actual held-popup), 720×425 pixels, opaque. Timeline
labels are deterministic media samples, not wall-clock screen recording.
Observed original dispatcher text is «м» on release. The native Telegram
fixture consumes that observed payload; it is not a direct platform
InputConnection. The native full composed clip is a visibly staged
demonstration, not a genuine Telegram conversation or transfer.

This is the keys-only baseline, not the later complete Smartbar/multi-key
proof. The original source/toolchain test adapter is delivered separately.
