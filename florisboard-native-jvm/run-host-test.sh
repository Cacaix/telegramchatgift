#!/usr/bin/env bash
set -euo pipefail
# Run from the patched FlorisBoard checkout. Caller supplies a trusted SDK/JDK.
: "${ANDROID_HOME:?Android SDK platform 36 and build-tools 36.0.0 required}"
: "${JAVA_HOME:?Java 17+ JDK required}"
export PATH="$JAVA_HOME/bin:$PATH"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
if [[ -n "${FLORIS_CACERTS:-}" ]]; then export JAVA_TOOL_OPTIONS="${JAVA_TOOL_OPTIONS:-} -Djavax.net.ssl.trustStore=$FLORIS_CACERTS"; fi
# Use the executor's current configured network proxy, if any. Do not copy stale
# proxy host/port values between environments; don't publish proxy settings.
readarray -t proxy < <(python3 - <<'PY'
import os, urllib.parse
for n in ('http','https'):
    raw=os.getenv(n+'_proxy') or os.getenv(n.upper()+'_PROXY')
    if raw:
        u=urllib.parse.urlsplit(raw)
        if u.hostname:
            print('-D'+n+'.proxyHost='+u.hostname)
            print('-D'+n+'.proxyPort='+str(u.port or (443 if u.scheme=='https' else 80)))
PY
)
target=(:app:testDebugUnitTest --tests "${FLORIS_TEST_FILTER:-dev.patrickgold.florisboard.host.HostKeyboardCaptureTest}")
if [[ "${1:-}" == --live-classpath ]]; then
  shift
  here="$(cd "$(dirname "$0")" && pwd)"
  bash "$here/prepare-emoji.sh" "$@"
  export FLORIS_LIVE_SOURCES="$here/live"
  target=(-I "$here/live.gradle" :app:liveTypingClasspath)
fi
exec "${FLORIS_GRADLE:-./gradlew}" --no-daemon --console=plain --max-workers=3 \
  -Dorg.gradle.jvmargs="-Xmx1500m -XX:MaxMetaspaceSize=640m" "${proxy[@]}" \
  "${target[@]}" "$@"
