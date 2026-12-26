#!/usr/bin/env bash
# Fast developer loop after Gradle has built the Android resources and classpath.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
d="$root/.toolchain"
# Reuse the instrumented runtime prepared by Gradle. Do not fetch it at render time.
mkdir -p "$d/android-runtime"
find "$d/robo-m2" -name '*.jar' -exec ln -sf -t "$d/android-runtime" '{}' +
if [[ -s "$d/studio-classpath.txt" ]]; then
    cp="$(cat "$d/studio-classpath.txt")"
else
    echo "Run the Gradle test first to export .toolchain/studio-classpath.txt." >&2
    exit 1
fi
if [[ -z "${JAVA_HOME:-}" ]]; then JAVA_HOME="$(find "$d" -maxdepth 1 -name 'zulu*' -type d -print -quit)"; fi
[[ -x "$JAVA_HOME/bin/javac" ]] || { echo "Set JAVA_HOME to JDK 21." >&2; exit 1; }
mkdir -p "$d/quick-test-classes" "$d/quick-test-tmp" "$root/output"
"$JAVA_HOME/bin/javac" -cp "$cp" -d "$d/quick-test-classes" "$root"/fixture/*.java
cd "$root/.upstream/TMessagesProj"
exec "$JAVA_HOME/bin/java" -Xmx2g -Djava.io.tmpdir="$d/quick-test-tmp" \
  -Dtelegram.renderer.offline=true "-Drenderer.batch=${RENDER_BATCH:-false}" "-Drenderer.chrome=${RENDER_CHROME:-false}" \
  "-Drenderer.glass=${RENDER_GLASS:-false}" "-Drenderer.trueDensity=${RENDER_TRUE_DENSITY:-false}" "-Drenderer.messageFontSize=${RENDER_FONT_SIZE:-}" "-Drenderer.typography=${RENDER_TYPOGRAPHY:-android-default}" "-Drenderer.platformFontScale=${RENDER_PLATFORM_FONT_SCALE:-}" "-Drenderer.systemBold=${RENDER_SYSTEM_BOLD:-}" "-Drenderer.highContrastText=${RENDER_HIGH_CONTRAST_TEXT:-}" "-Drenderer.highContrastStyle=${RENDER_HIGH_CONTRAST_STYLE:-}" "-Drenderer.recording=${RENDER_RECORDING:-false}" "-Drenderer.keyboardManifest=${RENDER_KEYBOARD_MANIFEST:-}" "-Drenderer.recordingGift=${RENDER_RECORDING_GIFT:-}" "-Drenderer.captureFps=${RENDER_CAPTURE_FPS:-30}" "-Drenderer.captureClock=${RENDER_CAPTURE_CLOCK:-deterministic}" "-Drenderer.ffmpeg=${RENDER_FFMPEG:-ffmpeg}" "-Drenderer.highContrastProbe=${RENDER_HIGH_CONTRAST_PROBE:-false}" "-Drenderer.probeRenderNode=${RENDER_PROBE_RENDER_NODE:-false}" "-Drenderer.accent=${RENDER_ACCENT:-9}" "-Drenderer.benchmarkFrames=${RENDER_BENCHMARK_FRAMES:-0}" "-Drenderer.output=${RENDER_OUTPUT:-$root/output}" "-Drenderer.projectRoot=$root" "-Dmaven.repo.local=$d/robo-m2" \
  -Drobolectric.offline=true "-Drobolectric.dependency.dir=$d/android-runtime" \
  -cp "$d/quick-test-classes:$cp" org.junit.runner.JUnitCore org.telegram.renderer.NativeRenderTest
