#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
cache="$PWD/build/qa/launcher"
mkdir -p "$cache"
scratch="$(mktemp -d "$cache/panels.XXXXXXXX")"
game=${1:-"$PWD/build/Fable Current/fable-tlc"}
bundle="$scratch/UITest.app/Contents"
mkdir -p "$bundle/MacOS" "$bundle/Resources" "$scratch/home"
cp -X installer/Assets/Woodland.png "$bundle/Resources/"
cat >"$bundle/Info.plist" <<'PLIST'
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>check</string>
<key>CFBundleIdentifier</key><string>dev.fablerecomp.tlc.layouttest</string>
<key>FableLauncherVersion</key><integer>1</integer>
<key>CFBundleLocalizations</key><array><string>en</string><string>ru</string></array>
</dict></plist>
PLIST
xcrun swiftc -swift-version 5 -parse-as-library -DLAUNCHER_UI_TEST -module-cache-path "$cache/module-cache" \
    native/launcher/*.swift tools/tests/game_profile.swift tools/tests/launcher_ui.swift -o "$bundle/MacOS/check"
echo "$scratch"
for lang in en ru; do
    mkdir "$scratch/$lang"
    # Stale neighbouring apps must not change what the launcher runs.
    mkdir -p "$scratch/$lang/Shadows/Fable TLC.app/Contents/MacOS"
    CFFIXED_USER_HOME="$scratch/home" "$bundle/MacOS/check" "$scratch/$lang" "$game" -AppleLanguages "($lang)"
done
