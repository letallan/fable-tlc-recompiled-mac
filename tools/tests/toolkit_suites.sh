#!/bin/sh
# Run upstream suites against an already prepared local build. They assume a
# checkout-relative build tree and mutate fixtures, so give them a private one.
set -eu
cd "$(dirname "$0")/../.."
engine="$(cd "$1" && pwd)"
kit="$engine/toolkit/kit"
bin="$engine/recomp"
shift
if [ "$#" -eq 0 ]; then set -- runtime mods; fi
if [ "$#" -eq 1 ] && [ "$1" = --full ]; then
    set -- runtime mods platform seh entry_dispatch entry_dispatch_nohooks call_trace \
        interp gdi profile_off profile_on input_script input_touch controls ui_layer \
        gpu_fake gpu_wgpu dx host presenter
fi
mkdir -p build/qa/toolkit
root="$(mktemp -d "$PWD/build/qa/toolkit/suites.XXXXXXXX")"
echo "$root"
cp game.toml "$root/"
cd "$root"
mkdir -p home build/recomp/mods mods/tests
case " $* " in
    *" mods "*|*" runtime "*)
        python="${RECOMP_PYTHON:-$engine/toolkit/python/bin/python3}"
        if [ -z "${RECOMP_PYTHON:-}" ] && [ ! -x "$python" ] && [ -L "$engine/toolkit/sources" ]; then
            # The direct build links to Resources/sources in the pinned app.
            resources=$(cd "$engine/toolkit/sources" && pwd -P)
            python="$(dirname "$resources")/python/bin/python3"
        fi
        if [ ! -x "$python" ]; then python="$(command -v python3)"; fi
        python="$("$python" -c 'import pefile, sys; print(sys.executable)')"
        cp -Rc "$kit/mods/tests/fixtures" mods/tests/
        cp -Rc "$bin/mods-fixtures" "$bin/symbols.json" build/recomp/
        ln -s "$python" ./python
        export RECOMP_PYTHON=./python
        ;;
esac
export HOME="$root/home" TMPDIR="$root/home" CFFIXED_USER_HOME="$root/home"
export XDG_CONFIG_HOME="$HOME" XDG_CACHE_HOME="$HOME"
unset RECOMP_BUILD_ROOT RECOMP_PROFILE_DIR RECOMP_MODS_DIR RECOMP_RESOURCES_DIR RECOMP_DISCOVERY RECOMP_PROFILE
# layout.cpp searches the nearest 12 ancestors for a developer checkout.
# Keep the mock installed application outside that search radius, even if
# the user cloned the sources inside another directory with a game.toml.
installed_tmp="$HOME/installed/1/2/3/4/5/6/7/8/9/10/11/12"
mkdir -p "$installed_tmp"
run_suite() {
    case "$1" in
        host) TMPDIR="$installed_tmp" "$bin/host_tests" ;;
        presenter) TMPDIR="$installed_tmp" "$bin/host_tests" --presenter-gpu ;;
        profile_off) RECOMP_PROFILE=0 "$bin/profile_tests" disabled ;;
        profile_on) RECOMP_PROFILE=1 "$bin/profile_tests" enabled ;;
        runtime|mods)
            cp -c "$bin/${1}_tests" build/recomp/ || return
            "build/recomp/${1}_tests"
            ;;
        platform|seh|entry_dispatch|entry_dispatch_nohooks|call_trace|interp|gdi|\
        input_script|input_touch|controls|ui_layer|gpu_fake|gpu_wgpu|dx)
            "$bin/${1}_tests"
            ;;
        *) echo "Unexpected suite $1" >&2; return 2 ;;
    esac
}
failed=0
for suite in "$@"; do
    case "$suite" in
        ""|*[!a-z_0-9]*) echo "Invalid suite name" >&2; exit 2 ;;
    esac
    status=0
    run_suite "$suite" >"$suite.log" 2>&1 || status=$?
    echo "$suite exit $status"
    tail -2 "$suite.log"
    if [ "$status" -ne 0 ]; then failed=1; fi
done
exit "$failed"
