#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
cache="$PWD/build/qa/launcher"
mkdir -p "$cache"
xcrun swiftc -swift-version 5 -parse-as-library -module-cache-path "$cache/module-cache" \
  native/launcher/Language.swift native/launcher/Library.swift tools/tests/launcher.swift -o "$cache/check"
"$cache/check" "${FABLE_TEST_INSTALL:-build/Fable Current/fable-tlc}" "$cache" "$@"
