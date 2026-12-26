#!/usr/bin/env bash
# Offline-capable after first-time source/toolchain bootstrap. No system installations.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
ROOT="$PWD"
PIN=59164037c284f877c75b9b791d2cdd098b4352a9
RUST_VERSION=1.101.0
export RUSTUP_HOME="$ROOT/.rustup" CARGO_HOME="$ROOT/.cargo" CARGO_TARGET_DIR="$ROOT/.target"
export PATH="$CARGO_HOME/bin:$PATH"
mkdir -p .generated
if [[ ! -d .src/.git ]]; then
  git init -q .src
  git -C .src remote add origin https://github.com/dkaraush/tlottie.git
  git -C .src fetch --depth 1 origin "$PIN"
  git -C .src checkout --detach FETCH_HEAD
fi
[[ "$(git -C .src rev-parse HEAD)" == "$PIN" ]] || { echo 'Wrong tlottie source pin' >&2; exit 1; }
if ! [[ -x "$CARGO_HOME/bin/rustup" ]]; then
  test "$(uname -s):$(uname -m)" = 'Linux:x86_64' || { echo 'Automatic bootstrap supports Linux x86_64 only.' >&2; exit 1; }
  mkdir -p .download
  (
    cd .download
    curl --fail --location --retry 2 -o rustup-init https://static.rust-lang.org/rustup/dist/x86_64-unknown-linux-gnu/rustup-init
    curl --fail --location --retry 2 -o rustup-init.sha256 https://static.rust-lang.org/rustup/dist/x86_64-unknown-linux-gnu/rustup-init.sha256
    sha256sum -c rustup-init.sha256
    chmod +x rustup-init
    ./rustup-init -y --profile minimal --no-modify-path --default-toolchain "$RUST_VERSION"
  )
fi
if ! rustc --version | grep -q "^rustc $RUST_VERSION "; then
  rustup toolchain install "$RUST_VERSION" --profile minimal
  export RUSTUP_TOOLCHAIN="$RUST_VERSION"
fi
rustc --version; cargo --version
(cd .src && cargo rustc --locked --release --features c-api --lib --crate-type staticlib)
cc -O2 -Wall -Wextra -Werror -I.src/include render_frames.c .target/release/libtlottie.a -ldl -lpthread -lm -o .generated/render_frames
python3 verify_frames.py
