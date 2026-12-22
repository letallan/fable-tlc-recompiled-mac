#!/bin/sh
# Metal tests create an image on disk. Keep all output inside a per-run directory.
set -eu
cd "$(dirname "$0")/../.."
root=${1:-build/fast-rc}
binary=$(cd "$root/recomp" && pwd)/d3d9_guest_tests
test -x "$binary"
mkdir -p build/qa-next
result=$(mktemp -d "$PWD/build/qa-next/metal.XXXXXXXX")
echo "D3D9 Metal logs in $result"
cd "$result"
unset FABLE_TEST_SHORT2 FABLE_TEST_POINTS FABLE_TEST_SHADERS FABLE_TEST_D3DX25 FABLE_TEST_STAGED
failed=0
for group in ABI SHORT2 POINTS SHADERS D3DX25 STAGED; do
    if (
        if test "$group" != ABI; then export "FABLE_TEST_$group=1"; fi
        if test "$group" = STAGED; then
            unset RECOMP_D3D9_TRACE RECOMP_D3D9_STATS
            export FABLE_TRACE_DRAW_QUEUE=1 FABLE_DRAW_QUEUE=1
        fi
        "$binary"
    ) >"$group.log" 2>&1 && grep -E ': [1-9][0-9]* checks, 0 failures$' "$group.log"; then
        if test "$group" = STAGED; then
            # Pixel equality would also pass if the worker were never used.
            frame=0
            for direct in 256 0 10 64 128 0; do
                frame=$((frame + 1))
                if ! grep -Fq "[fable-stage] frame=$frame direct=$direct staged=$((256 - direct)) " "$group.log"; then
                    echo "unexpected indexed dispatch counts for frame $frame" >&2
                    grep -F '[fable-stage]' "$group.log" >&2 || true
                    failed=1
                    break
                fi
            done
        fi
        continue
    fi
    echo "$group failed" >&2
    tail -10 "$group.log" >&2
    failed=1
done
exit "$failed"
