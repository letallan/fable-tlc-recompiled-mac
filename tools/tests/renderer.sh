#!/bin/sh
# Both libraries must be tested separately. The presenter FFI is omitted by
# d3d8-wgpu's compositor dependency. Use the same staged sources as the app.
set -eu
cd "$(dirname "$0")/../.."
work="$PWD/build/qa-next/renderer-test"
mkdir -p "$work"
export TMPDIR="$work"
if [ -x "$PWD/build/rust/cargo/bin/rustc" ]; then
    export CARGO_HOME="$PWD/build/rust/cargo" RUSTUP_HOME="$PWD/build/rust/rustup"
    export PATH="$CARGO_HOME/bin:$PATH"
fi
export RUSTUP_TOOLCHAIN=1.99.1 CARGO_NET_OFFLINE=true MACOSX_DEPLOYMENT_TARGET=14.0
CARGO_TARGET_DIR="$(cd tools && python3 -B -c 'from build_renderer import graphics_target; print(graphics_target())')"
export CARGO_TARGET_DIR
source_dir="$PWD/build/renderer-source/graphics"
out="$(mktemp -d "$work/check.XXXXXXXX")"
echo "Renderer tests in $out"
for crate in compositor d3d8-wgpu; do
    cargo test --locked --offline --release --jobs 4 --manifest-path "$source_dir/$crate/Cargo.toml" \
        --lib -- --include-ignored --test-threads=1 >"$out/$crate.log" 2>&1 || {
        tail -24 "$out/$crate.log"
        exit 1
    }
    grep 'test result:' "$out/$crate.log"
done
