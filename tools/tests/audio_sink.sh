#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
root=${1:-dist/Fable TLC Installer.app/Contents/Resources}
if [ -d "$root/toolkit/kit" ]; then
    root="$root/toolkit"
fi
kit="$root/kit"
if ! grep -q 'FABLE_QA_QUIET' "$kit/host/audio/sdl_sink.cpp"; then
    echo "Expected a prepared Fable build or installer Resources directory with quiet playback." >&2
    exit 1
fi
tmp="$(mktemp -d)"
bin="$tmp/test"
trap 'rm -f "$bin"; rmdir "$tmp"' EXIT
set --
if grep -q 'struct PullBudget' "$kit/host/audio/sink.h"; then
    set -- -DFABLE_LIVE_RESERVE
fi
/usr/bin/clang++ "$@" -O2 -std=c++20 -I"$kit/host/audio" -I"$kit/platform" \
    -I"$root/dependencies/sdl/include" tools/tests/audio_sink.cpp \
    "$kit/host/audio/sdl_sink.cpp" -o "$bin"
"$bin"
