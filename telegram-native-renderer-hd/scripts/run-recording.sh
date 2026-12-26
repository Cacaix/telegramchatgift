#!/usr/bin/env bash
# V6 staged native screen capture. First full build, then reuse the existing JVM classpath.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
export RENDER_RECORDING=true RENDER_GLASS=true RENDER_TRUE_DENSITY=true
export RENDER_TYPOGRAPHY="${RENDER_TYPOGRAPHY:-android-high-contrast-outline}"
export RENDER_CAPTURE_CLOCK="${RENDER_CAPTURE_CLOCK:-deterministic}"
export RENDER_CAPTURE_FPS="${RENDER_CAPTURE_FPS:-30}"
export RENDER_KEYBOARD_MANIFEST="${RENDER_KEYBOARD_MANIFEST:-}"
export RENDER_RECORDING_GIFT="${RENDER_RECORDING_GIFT:-}"
export RENDER_FFMPEG="${RENDER_FFMPEG:-ffmpeg}"
output="${RENDER_OUTPUT_DIR:-output/recording-v6}"
[[ "$output" == output/* && "$output" != *..* ]] || { echo 'RENDER_OUTPUT_DIR must be a child of output/' >&2; exit 1; }
# Actual imported art must never invoke the synthetic fallback preparation.
# The fixture validates exact source/decoded bytes from its local manifest.
if [[ -z "$RENDER_RECORDING_GIFT" ]]; then
    python3 "$root/scripts/prepare-recording-assets.py"
fi
if [[ "${RENDER_QUICK:-false}" == true ]]; then
    export RENDER_OUTPUT="$root/$output"
    "$root/scripts/quick-test.sh"
else
    "$root/scripts/run-native.sh" -PrendererGlass=true -PrendererTrueDensity=true -PrendererRecording=true \
        "-PrendererTypography=$RENDER_TYPOGRAPHY" "-PrendererCaptureClock=$RENDER_CAPTURE_CLOCK" \
        "-PrendererCaptureFps=$RENDER_CAPTURE_FPS" "-PrendererRecordingGift=$RENDER_RECORDING_GIFT" \
        "-PrendererKeyboardManifest=$RENDER_KEYBOARD_MANIFEST" "-PrendererFfmpeg=$RENDER_FFMPEG" "-PrendererOutput=$output"
fi
python3 "$root/scripts/verify-recording.py" "$root/$output"
