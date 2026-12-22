#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
work="$PWD/build/qa-next/hud-test"
mkdir -p "$work"
export TMPDIR="$work"
xcrun clang++ -std=c++20 -Wall -Wextra -Werror -I native tools/tests/hud.cpp -o "$work/hud"
FABLE_HUD_HZ=60 "$work/hud" 60
FABLE_HUD_HZ=120 "$work/hud" 120
FABLE_HUD_HZ=x "$work/hud" 120
