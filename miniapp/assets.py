"""Fetch pinned, non-executable wallpaper and the expression-free Lottie player at build time."""

import hashlib
import time
import urllib.request
from pathlib import Path

PLAYER = "https://cdn.jsdelivr.net/npm/lottie-web@5.13.0/"
TELEGRAM = "https://raw.githubusercontent.com/DrKLO/Telegram/4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7/"
FONT = "https://cdn.jsdelivr.net/npm/@fontsource-variable/inter@5.2.6/"
ASSETS = {
    "latin.woff2": (
        FONT + "files/inter-latin-wght-normal.woff2",
        "3100e775e8616cd2611beecfa23a4263d7037586789b43f035236a2e6fbd4c62",
    ),
    "cyrillic.woff2": (
        FONT + "files/inter-cyrillic-wght-normal.woff2",
        "62cc01daef72c3ea76a258445368d2f4ab8d05a91f91c53fd12f7c42e3325942",
    ),
    "inter-license.txt": (
        FONT + "LICENSE",
        "18aabf190848725e2576eefb5c29ba06aac1029d02132252a7f312eac2e50cf3",
    ),
    "player.js": (
        PLAYER + "build/player/lottie_light.min.js",
        "9588432bec30c8ef8200bac4a67d8aaad881047bc2a6c9fa624d90ec96402410",
    ),
    "lottie-license.txt": (
        PLAYER + "LICENSE.md",
        "9d8d4d8b4bb99572ee8b51025a30b8493d949798cac465c6c15b1b29420bcb06",
    ),
    "wallpaper.svg": (
        TELEGRAM + "TMessagesProj/src/main/res/raw/default_pattern.svg",
        "30e6db943765f576843a349e00d4d2db8074666d4a475675e5b916e84033007c",
    ),
}


def fetch():
    root = Path("vendor")
    root.mkdir(exist_ok=True)
    for name, (url, expected) in ASSETS.items():
        for attempt in range(3):
            try:
                with urllib.request.urlopen(url, timeout=25) as source:
                    data = source.read(1024 * 1024)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Unexpected digest for {name}")
        (root / name).write_bytes(data)


if __name__ == "__main__":
    fetch()
