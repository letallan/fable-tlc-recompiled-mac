#!/bin/sh
# Exercise the exact state model used by the app, using only a new local home.
set -eu
cd "$(dirname "$0")/../.."
cache="$PWD/build/qa/installer"
mkdir -p "$cache"
scratch="$(mktemp -d "$cache/flow.XXXXXXXX")"
mkdir -p "$scratch/home" "$scratch/tmp"
echo "$scratch"
export TMPDIR="$scratch/tmp"
xcrun swiftc -swift-version 5 -parse-as-library -DINSTALLER_UI_TEST -module-cache-path "$cache/module-cache" \
    native/launcher/Theme.swift installer/Swift/*.swift tools/tests/installer_flow.swift -o "$scratch/check"
installer=${1:-"$PWD/dist/Fable TLC Installer.app"}
source=${2:-"$PWD/Fable The Lost Chapters"}
/usr/bin/codesign --verify --deep --strict "$installer"
export HOME="$scratch/home" CFFIXED_USER_HOME="$scratch/home"
export CLANG_MODULE_CACHE_PATH="$scratch/clang-cache" SWIFT_MODULECACHE_PATH="$scratch/swift-cache"
export DEVELOPER_DIR=/Library/Developer/CommandLineTools
"$scratch/check" "$scratch" "$installer" "$source" "${3:-}"
if [ "${3:-}" = "--full" ]; then
    "$installer/Contents/Resources/python/bin/python3" -B tools/check_installer.py --install "$source" --verify-installed "$scratch/My Games/fable-tlc"
fi
