#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
cache="$PWD/build/qa/launcher"
mkdir -p "$cache"
scratch="$(mktemp -d "$cache/settings.XXXXXXXX")"
xcrun swiftc -swift-version 5 -parse-as-library -module-cache-path "$cache/module-cache" \
  native/launcher/Language.swift native/launcher/Library.swift native/launcher/GameProfile.swift \
  native/launcher/EngineSettings.swift \
  tools/tests/game_profile.swift tools/tests/engine_settings.swift -o "$scratch/check"
for lang in en ru; do
  mkdir "$scratch/$lang"
  "$scratch/check" "$scratch/$lang" -AppleLanguages "($lang)"
done
if [ "$#" -eq 1 ]; then
  xcrun clang++ -std=c++20 -Wall -Wextra -Werror -I"$1/toolkit/kit/runtime" \
    tools/tests/interface_scale.cpp -o "$scratch/check-scale"
  "$scratch/check-scale" <"$scratch/en/scale-cases.txt"
fi
