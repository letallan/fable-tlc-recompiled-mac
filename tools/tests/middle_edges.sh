#!/bin/sh
# The kit argument must already include patches/input/middle-edges.patch.
set -eu
cd "$(dirname "$0")/../.."
kit="${1:-build/audio-rc/toolkit/kit}"
generated="${2:-build/audio-rc/cmake/macos/generated}"
tmp="$(mktemp -d)"
trap 'rm -f "$tmp/test"; rmdir "$tmp"' EXIT
/usr/bin/clang++ -std=c++17 -arch arm64 -O2 -Wl,-dead_strip -I"$kit" -I"$generated" \
    tools/tests/middle_edges.cpp "$kit/host/input.cpp" -o "$tmp/test"
"$tmp/test"
