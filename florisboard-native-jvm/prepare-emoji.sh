#!/usr/bin/env bash
# Run in the FlorisBoard checkout. No font downloads at render time.
set -euo pipefail
font=app/build/live-emoji/NotoColorEmoji.ttf
sha=39ee3c587e10e89669b9ff32703261d10d5f9c4dd5ad147b6b5a1c5200591817
verify() {
    printf '%s  %s\n' "$sha" "$1" | sha256sum --check --status
}
if [[ -f "$font" ]] && verify "$font"; then exit 0; fi
mkdir -p "$(dirname "$font")"
tmp=$(mktemp "$font.XXXXXX")
trap 'rm -f -- "$tmp"' EXIT
if [[ -n "${FLORIS_EMOJI_FONT:-}" ]]; then
    cp -- "$FLORIS_EMOJI_FONT" "$tmp"
elif [[ " $* " == *" --offline "* ]]; then
    echo 'For an offline build, point FLORIS_EMOJI_FONT at NotoColorEmoji.ttf v2.047.' >&2
    exit 1
else
    curl -fsSL --retry 2 --max-time 120 \
        https://raw.githubusercontent.com/googlefonts/noto-emoji/v2.047/fonts/NotoColorEmoji.ttf -o "$tmp"
fi
verify "$tmp" || { echo 'Noto Color Emoji checksum mismatch' >&2; exit 1; }
mv -- "$tmp" "$font"
