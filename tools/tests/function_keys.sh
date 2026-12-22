#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
cache="$PWD/build/qa/launcher"
mkdir -p "$cache"
scratch="$(mktemp -d "$cache/keys.XXXXXXXX")"
xcrun swiftc -swift-version 5 -parse-as-library -module-cache-path "$cache/module-cache" \
    native/launcher/FunctionKeys.swift tools/tests/function_keys.swift -o "$scratch/check"
"$scratch/check"
