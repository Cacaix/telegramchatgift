# Verified actual public-mirror gift art in private staged V8 demonstrations

These two videos are explicitly marked **ПОСТАНОВКА · ДЕМО / Не отправка
и не владение**. No real Telegram account, transfer, receipt, purchase,
ownership claim, or actual collectible serial is represented. The native
collectible card uses the invalid local #0 placeholder. The user authorized
a private technical demonstration only. Public visibility or downloadable
third-party archive files does not establish commercial reuse rights;
none are claimed. Official endpoints were inaccessible from the cloud
test environment; no authenticated Telegram API or access workaround used.

## Source evidence

Ordinary **Love Heart** catalog gift ID 5170145012310081615, published
price 15 Stars. Three independently archived public TGS files are
byte-for-byte identical; exact compressed SHA-256, decoded JSON SHA-256,
and source references are in regular.json and verification.json.

Collectible art **Plush Pepe**, **Yellow Hug** model, **Steel Grey**
backdrop, **Star** symbol: previously observed public metadata reference
https://t.me/nft/PlushPepe-900. That reference identifies visual attributes
only, not ownership or a transfer. The actual model and pattern vector
TGS were read from the independently published Changes static archive;
backdrop colors match its catalogue. Exact source URLs and hashes are
in collectible.json and verification.json. The mirror binary bytes were
not independently verified against live authenticated Telegram or Fragment.
No owner information is copied. The simulator never uses the real
reference's collectible serial.

This source archive intentionally does **not** contain the third-party
gift TGS, decoded gift art, or rendered videos. It contains exact source
metadata and validation. Authorized local source copies are required to
re-materialize the two art assets. The original separately licensed
FlorisBoard evidence is retained under the existing source profiles.

## Reproduce from authorized local copies

Use the verified names heart.tgs, yellow-hug.tgs, star-pattern.tgs from
the source evidence references, only for use you are permitted to make.
Place the local original files in a private directory. No download is
performed by the renderer or preparation script.

    python3 scripts/prepare-public-mirror-demo.py --raw-dir /path/to/authorized-local-tgs --variant regular --reviewed-private-demo-only
    python3 scripts/prepare-public-mirror-demo.py --raw-dir /path/to/authorized-local-tgs --variant collectible --reviewed-private-demo-only

The local preparation verifies exact compressed and bounded decompressed
SHA-256/size, source timeline and vector-only assets. Java independently
verifies the original compressed source and decoded JSON equality, the
explicit private demo flag/no commercial rights claim, actual visual
attribute evidence, and requires the visible staged labels.

    export RENDER_QUICK=true
    export RENDER_KEYBOARD_MANIFEST=profiles/florisboard-original-full/floris-motion.json
    RENDER_RECORDING_GIFT=tlottie-experiment/.generated/v6-assets/public-mirror-private-demo/regular/regular.json RENDER_OUTPUT_DIR=output/private-love-heart ./scripts/run-recording.sh
    RENDER_RECORDING_GIFT=tlottie-experiment/.generated/v6-assets/public-mirror-private-demo/collectible/collectible.json RENDER_OUTPUT_DIR=output/private-plush-pepe ./scripts/run-recording.sh

Quick mode requires previous successful native Telegram Gradle build
and local dependency cache; follow the main README for initial setup.
The previously verified original FlorisBoard motion profile is reused;
its source build and capture are separate, not performed during each
generation. The native composer replays only the actual observed original
keyboard dispatcher payloads, and native Telegram gift renderer uses the
exact original vector bytes, not a drawn stand-in.

## Measured warm generation

Ten point five seconds, 720×1600 H264 30 fps 315/315 frames, no drops,
three native composer typing bursts, eight native message row animations,
49 distinct decoded animated gift-region hashes, and original FlorisBoard
Smartbar for each clip.

| Stage | Love Heart | Plush Pepe |
|---|---:|---:|
| Whole warm command (local prepared assets, quick compile/start, render, QA) | 25.683s | 24.981s |
| Native scene initialization | 9.931s | 10.166s |
| Native cache initialization | .505s | .528s |
| Capture and FFmpeg pipe | 2.926s | 3.522s |
| Final encoder drain | .016s | .018s |
| Native combined init/cache/capture/drain | 13.378s | 14.233s |
| Measured native capture throughput | 107.7 fps | 89.4 fps |

The native source art reports 179 frames at 60 fps (Love Heart, original
in-point 30) and 180 at 60 fps (Yellow Hug). The pinned upstream Tlottie
renderer adds the original in-point internally; JSON is not rewritten.
The encoder samples this native source at output 30 fps.

These timings are measured on the warm host machine, sequentially; they
are not clean first-time dependency downloads, original full keyboard
compile/capture, or persistent production server latency. The earlier
original keyboard source test's 1m56s run is another cost for generating
new native keyboard states, not counted here. Clean environment build
from scratch was not timed as one comparable run. Full measured
generation-benchmark.json is included. Each actual clip passed the six
native renderer tests and independent encoded-frame verification. Local
transport structural tests and prior burst tests are separate from
asset provenance verification.
