#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
root=${1:-build/fast-rc}
export FABLE_D9_SRC="$(cd "$root/toolkit/kit/graphics/d3d8-wgpu/src" && pwd)"
export CARGO_HOME="$PWD/build/rust/cargo" RUSTUP_HOME="$PWD/build/rust/rustup"
export RUSTUP_TOOLCHAIN=1.99.1
"$CARGO_HOME/bin/rustc" --edition=2024 -Dwarnings --test -O tools/tests/draw_memos.rs \
    -o "$root/draw-memos-test"
"$root/draw-memos-test"
