#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
pin=4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7
if [[ ! -d "$root/.upstream/.git" ]]; then
  git init "$root/.upstream"
  git -C "$root/.upstream" remote add origin https://github.com/TelegramMessenger/Telegram-Android.git
  git -C "$root/.upstream" fetch --depth 1 origin "$pin"
  git -C "$root/.upstream" checkout --detach "$pin"
fi
[[ "$(git -C "$root/.upstream" rev-parse HEAD)" == "$pin" ]] || {
    echo 'Refusing to modify a checkout at another revision.' >&2; exit 1;
}
git -C "$root/.upstream" submodule update --init --depth 1 TMessagesProj_Modules/media TMessagesProj_Modules/jlatexmath
git -C "$root/.upstream/TMessagesProj_Modules/media" sparse-checkout set --no-cone '/*' '!/libraries/test_data/src/test/assets/'
