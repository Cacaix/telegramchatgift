#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export GRADLE_USER_HOME="${GRADLE_USER_HOME:-$root/.toolchain/.gradle}"
export ANDROID_USER_HOME="${ANDROID_USER_HOME:-$root/.toolchain/.android}"
export ANDROID_HOME="${ANDROID_HOME:-$root/.toolchain/sdk}"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
if [[ -z "${JAVA_HOME:-}" && -d "$root/.toolchain" ]]; then
  JAVA_HOME="$(find "$root/.toolchain" -maxdepth 1 -name 'zulu*' -type d -print -quit)"
fi
if [[ -n "${JAVA_HOME:-}" ]]; then export JAVA_HOME; export PATH="$JAVA_HOME/bin:$PATH"; fi
command -v javac >/dev/null || { echo "A Java 21 JDK (not JRE) is required." >&2; exit 1; }
[[ -f "$ANDROID_HOME/platforms/android-36/android.jar" && -x "$ANDROID_HOME/build-tools/36.0.0/aapt2" ]] || {
  echo "Android SDK platform 36 and build-tools 36.0.0 are required." >&2; exit 1;
}
mkdir -p "$root/output"
python3 "$root/scripts/prepare.py"
cd "$root/.upstream"
gradle="$root/.toolchain/gradle-9.9.2/bin/gradle"
if [[ ! -x "$gradle" ]]; then gradle=./gradlew; fi
exec "$gradle" --no-daemon --console=plain --max-workers=3 -Dorg.gradle.jvmargs="-Xmx3g -XX:MaxMetaspaceSize=768m" :TMessagesProj:testDebugUnitTest --tests org.telegram.renderer.NativeRenderTest "$@"
