#!/usr/bin/env bash
# Build the isolated Linux worker. No system package installation, no account.
set -euo pipefail
export LC_ALL=C.UTF-8
repo="$(cd "$(dirname "$0")/.." && pwd)"
source_root="$repo/telegram-native-renderer-hd"
cache="$HOME/.cache/telegramchat"
root="${STUDIO_HOST:-$cache/native-v1}"
mode="${1:---build}"
case "$mode" in
    --build|--compile-only) ;;
    *) echo "Use --build or --compile-only" >&2; exit 2 ;;
esac
[[ "$(uname -sm)" == "Linux x86_64" ]] || { echo "Requires Linux x86_64" >&2; exit 1; }
[[ "$root" == /* && "$root" != / && "$root" != "$source_root" ]] || {
    echo 'STUDIO_HOST must be an absolute path for a separate, disposable build.' >&2; exit 2;
}
export JAVA_HOME="${JAVA_HOME:-$(dirname "$(dirname "$(readlink -f "$(command -v javac)")")")}"
export PATH="$cache/venv/bin:$cache/bin:$JAVA_HOME/bin:$PATH"
javac -version 2>&1 | grep -Eq '^javac 21[. ]' || { echo "Select a JDK 21 with JAVA_HOME." >&2; exit 1; }
for cmd in cc c++ git ffmpeg ffprobe python3; do
    command -v "$cmd" >/dev/null || { echo "Required tool missing: $cmd" >&2; exit 1; }
done
d="$root/.toolchain"
mkdir -p "$d" "$root/fixture" "$root/scripts" "$root/profiles"
if [[ "$mode" == --build ]]; then
    export ANDROID_HOME="${ANDROID_HOME:-$d/sdk}"
    [[ -e "$ANDROID_HOME/platforms/android-36/android.jar" && -x "$ANDROID_HOME/build-tools/36.0.0/aapt2" &&
       -x "$ANDROID_HOME/platform-tools/adb" ]] || {
        echo 'Set ANDROID_HOME to an SDK with android-36, build-tools 36.0.0 and platform-tools.' >&2
        exit 1
    }
    python3 -m venv "$cache/venv"
    "$cache/venv/bin/python" -m pip install -r "$repo/tools/requirements.txt"
    "$cache/venv/bin/python" -m pip install --no-deps -e "$repo" -e "$repo/telegram-gift-importer"
fi
# Copy tracked inputs only. Never copy a checkout, previous renders or a local SDK.
cp "$source_root"/fixture/*.java "$root/fixture/"
cp -R "$source_root"/fixture/host-{lottie,mesh} "$root/fixture/"
cp "$source_root"/scripts/*.{sh,py} "$root/scripts/"
cp -R "$source_root"/profiles/. "$root/profiles/"
chmod +x "$root"/scripts/*.sh
cd "$root"
if [[ "$mode" == --build ]]; then
    mkdir -p tlottie-experiment
    cp "$source_root"/tlottie-experiment/*.{py,sh,c} tlottie-experiment/
    bash scripts/fetch-upstream.sh
    (cd tlottie-experiment && python3 make_fixtures.py && bash build_and_test.sh)
    bash scripts/build-host-lottie.sh
    bash scripts/build-host-mesh.sh
    bash scripts/run-native.sh
    sha256sum scripts/prepare.py > "$d/studio-patches.sha256"
elif ! sha256sum --status -c "$d/studio-patches.sha256"; then
    echo 'Telegram patches have changed or were never built. Run tools/prepare-host.sh --build.' >&2
    exit 1
fi
[[ -s "$d/studio-classpath.txt" ]] || { echo 'Missing runtime. Run --build first.' >&2; exit 1; }
mkdir -p "$d/studio-classes" "$d/android-runtime"
find "$d/robo-m2" -name '*.jar' -exec ln -sf -t "$d/android-runtime" '{}' +
cc -O2 -Wall -Wextra -Werror "$repo/tools/studio-offline.c" -o "$d/studio-offline"
javac -encoding UTF-8 -cp "$(cat "$d/studio-classpath.txt")" -d "$d/studio-classes" fixture/*.java
cd "$repo"
python3 -m studio doctor --host "$root"
