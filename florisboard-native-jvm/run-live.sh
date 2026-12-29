#!/usr/bin/env bash
# Run from the patched FlorisBoard checkout. The message is read only from stdin.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
vm=(-Xmx512m)
if [[ "${1:-}" == --compact ]]; then
    shift
    vm=(-Xms24m -Xmx128m -XX:+UseSerialGC -XX:ActiveProcessorCount=2 -XX:TieredStopAtLevel=1)
fi
if [[ $# != 1 || ! -d app/src/main ]]; then
    echo 'From FlorisBoard: printf %s "Привет" | bash /path/to/run-live.sh [--compact] OUTPUT_DIRECTORY' >&2
    exit 2
fi
output="$(realpath -m "$1")"
if [[ -e "$output" && ( ! -d "$output" || -n "$(ls -A -- "$output")" ) ]]; then
    echo 'Choose an empty output directory. It will contain the message, trace and PNG frames.' >&2
    exit 2
fi
umask 077
mkdir -p "$output"
cpfile=app/build/live-typing.classpath
driver=app/build/tmp/kotlin-classes/debugUnitTest/dev/patrickgold/florisboard/host/LiveTypingTest.class
if [[ ! -s app/build/live-emoji/NotoColorEmoji.ttf || ! -s "$cpfile" || ! -f "$driver" || "$here/live.gradle" -nt "$cpfile" || "$here/live/LiveTypingTest.kt" -nt "$cpfile" ||
      app/src/test/kotlin/dev/patrickgold/florisboard/host/HostKeyboardCaptureTest.kt -nt "$cpfile" ]]; then
    bash "$here/run-host-test.sh" --live-classpath </dev/null
fi
opts=()
if [[ -n "${FLORIS_ROBO_M2:-}" ]]; then
    opts+=("-Dmaven.repo.local=$FLORIS_ROBO_M2")
fi
cp="$(cat "$cpfile")"
cd app
exec "${JAVA_HOME:?}/bin/java" "${vm[@]}" -Dfile.encoding=UTF-8 -Djava.awt.headless=true \
    -Drobolectric.dependency.repo.url=https://repo.maven.apache.org/maven2 \
    "${opts[@]}" -Dfloris.output="$output" -cp "$cp" dev.patrickgold.florisboard.host.LiveTypingTest
