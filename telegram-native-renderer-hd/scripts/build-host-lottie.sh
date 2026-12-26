#!/usr/bin/env bash
# Build the small Linux JNI bridge, not an Android system or application.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
d="$root/.toolchain"
mkdir -p "$d"
if [[ -z "${JAVA_HOME:-}" ]]; then JAVA_HOME="$(find "$d" -maxdepth 1 -name 'zulu*' -type d -print -quit)"; fi
[[ -f "$JAVA_HOME/include/jni.h" ]] || { echo "Set JAVA_HOME to JDK 21." >&2; exit 1; }
lottie="$root/tlottie-experiment"
[[ -f "$lottie/.target/release/libtlottie.a" ]] || { echo "Run tlottie-experiment/build_and_test.sh first." >&2; exit 1; }
cc -O2 -Wall -Wextra -Werror -fPIC -shared \
    -I"$JAVA_HOME/include" -I"$JAVA_HOME/include/linux" -I"$lottie/.src/include" \
    "$root/fixture/host-lottie/bridge.c" "$lottie/.target/release/libtlottie.a" \
    -ldl -lpthread -lm -o "$d/libtelegram-host-lottie.so"
