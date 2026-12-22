#!/bin/sh
# Run against any prepared Toolkit, with or without the proposed patch.
set -eu
cd "$(dirname "$0")/../.."
kit="${1:-dist/Fable TLC Installer.app/Contents/Resources/kit}"
tmp="$(mktemp -d)"
trap 'rm -f "$tmp/test" "$tmp/mixer.cpp"; rmdir "$tmp"' EXIT
cp "$kit/host/audio/mixer.cpp" "$tmp/mixer.cpp"
if grep -q 'uint32_t head_at = stream_cursor_locked' "$tmp/mixer.cpp" && [ "${2:-}" != --as-is ]; then
    /usr/bin/patch -s "$tmp/mixer.cpp" < patches/audio/render-cursor.patch
fi
if ! grep -q 'RingGaps g_ring_gaps' "$tmp/mixer.cpp"; then
    if [ "${2:-}" = --as-is ]; then
        echo "This build lacks Fable's delayed-refill guard." >&2
        exit 1
    fi
    /usr/bin/patch -s "$tmp/mixer.cpp" < patches/audio/stream-guard.patch
fi
if grep -q 'struct PullBudget' "$kit/host/audio/sink.h"; then
    set -- -DFABLE_LIVE_RESERVE
elif [ "${2:-}" = --as-is ]; then
    echo "This build lacks adaptive SDL buffering." >&2
    exit 1
else
    set --
fi
if grep -q 'last_write_ns' "$tmp/mixer.cpp"; then
    set -- "$@" -DFABLE_REFILL_TIMES
fi
/usr/bin/clang++ "$@" -std=c++17 -arch arm64 -O2 -Wl,-dead_strip -I"$tmp" -I"$kit/host/audio" \
    -I"$kit/host" -I"$kit/dx" -I"$kit/runtime" tools/tests/audio_ring.cpp \
    "$kit/host/audio_math.cpp" "$kit/host/audio_capture.cpp" -o "$tmp/test"
"$tmp/test"
