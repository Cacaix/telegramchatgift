# Headless host tlottie experiment

Native animation is independently proven; this experiment **does not** render the Telegram Android chat interface. It uses a pinned copy of the exact Lottie engine referenced by the Telegram Android source commit `4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7`: tlottie `59164037c284f877c75b9b791d2cdd098b4352a9`, version 1.0.7. Source: https://github.com/dkaraush/tlottie (MIT). The two original vector drawings in `make_fixtures.py` are intentionally fictional demo art, not replicas of Telegram collectibles or ownership records. No accounts, endpoints, secrets, or transactions are involved.

## Reproduce

On x86_64 Linux with `git`, `curl`, `sha256sum`, C compiler, Python 3 and Pillow:

```sh
./build_and_test.sh
```

The script bootstraps the pinned Git checkout and a local checksum-verified rustup toolchain (`rustc 1.101.0`) in ignored directories. It does not modify user PATH, install packages system-wide, or start Android. After source/toolchain bootstrap, reruns can work offline with the cached optional Cargo registry index.

The upstream library is built with `cargo rustc --locked --release --features c-api --lib --crate-type staticlib`; the standalone C test program links the archive and uses `tlottie_new_with_options(..., TLOTTIE_CHANNEL_RGBA)`, `tlottie_frame_rate`, `tlottie_frame_count`, and `tlottie_render`. It generates raw premultiplied RGBA frames. The Python verifier checks raw stream size, alpha bounds, visible motion, and byte-identical output from a repeated native rendering invocation. Pillow's `RGBa` to `RGBA` conversion unpremultiplies before PNG encoding. `frames/results.json` contains timing and hashes; `frames/{regular,collectible}-{256,512}/` contains 000–059 transparent PNGs plus a four-frame preview. Generated source and binaries are ignored by Git.

## Observed results

Tested in Linux x86_64 with Rust 1.101.0, GNU C 14.2 and Pillow 13.0; static archive 9.1 MiB. Two 60-frame, 30 fps (2 s) original animations at 256×256 and 512×512 — 240 PNG frames, all four repeat hashes identical. Each animation has 31–32 distinct frames and 31 distinct bounding boxes. Frame render timings in the first successful run, in ms (exclusive of asset parsing, raw disk/output, PNG conversion, composition and video encoding):

| Asset | Width | Mean | Max |
|---|---:|---:|---:|
| Gift | 256 | 0.068 | 0.288 |
| Gift | 512 | 0.131 | 0.389 |
| Fictional collectible | 256 | 0.058 | 0.168 |
| Fictional collectible | 512 | 0.147 | 0.585 |

These very simple synthetic vector assets are not representative of complex real gifts, and results must not be extrapolated to full Telegram UI or video throughput. Use the actual authorized input assets and intended server settings to benchmark.

## Integration seam

For an offline staged scene, decode a locally licensed `.tgs` (gzipped JSON) or JSON vector asset; parse once, sample frames by scene timestamps, compose RGBA into native layout or another explicitly labeled staged scene, and cache decoded frames by content hash, pinned engine build and rendering settings. The Android upstream [`lottie.cpp`](https://github.com/TelegramMessenger/Telegram-Android/blob/4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7/TMessagesProj/jni/lottie.cpp) uses the same tlottie engine with a platform-specific `AndroidBitmap_lockPixels` bridge. This host driver replaces that bridge with a normal C buffer. Accurate Android equivalence of a given animation requires selecting the same options (antialiasing, curve tolerance, dimensions, color replacement, frame timing, etc.) and comparing reference frames. It does not remove the need to adapt or render Android View/Canvas classes separately.

## Additional staged-scene vectors (10 variants)

After `./build_and_test.sh`, run:

```sh
python3 make_scenes.py
```

This produces 600 transparent PNG frames via the exact same native C runner. The five ordinary motifs are `01-birthday`, `02-coffee`, `03-rocket`, `04-balloon`, `05-star`. The five fictional collectible motifs are `06-moon`, `07-whale`, `08-sun`, `09-gem`, `10-comet`; each artwork has a distinct motif, color palette and a decorative circular backdrop. All are independent original geometric shapes (no Telegram assets, identifiers, real collectible names or ownership claims).

Use `frames/scenes/<slug>/000.png` through `059.png` for frames at 30 fps. Every asset folder also contains its generated Lottie `fixture.json`. The contact sheet is `frames/scenes/preview.png`. `frames/scenes/results.json` contains exact hashes and timings; rerender equality, alpha extrema and motion were verified independently for all ten sequences. Observed 31–35 distinct motion frames and native drawing-only mean times 0.067–0.155 ms for these simple 256² fixtures. The thumbnails were visually checked. Frames and binaries remain ignored; all fixture source is reproducible with these scripts.
