#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
cache="$PWD/build/qa/installer"
mkdir -p "$cache"
scratch="$(mktemp -d "$cache/panels.XXXXXXXX")"
bundle="$scratch/UITest.app/Contents"
mkdir -p "$bundle/MacOS" "$bundle/Resources" "$scratch/home"
cp -X installer/Assets/Woodland.png "$bundle/Resources/"
cat >"$bundle/Info.plist" <<'PLIST'
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>check</string>
<key>CFBundleIdentifier</key><string>dev.fablerecomp.tlc.installertest</string>
<key>CFBundleLocalizations</key><array><string>en</string><string>ru</string></array>
</dict></plist>
PLIST
xcrun swiftc -swift-version 5 -parse-as-library -DINSTALLER_UI_TEST -module-cache-path "$cache/module-cache" \
    native/launcher/Theme.swift installer/Swift/*.swift tools/tests/installer_ui.swift -o "$bundle/MacOS/check"
echo "$scratch"
for lang in en ru; do
    mkdir "$scratch/$lang"
    CFFIXED_USER_HOME="$scratch/home" "$bundle/MacOS/check" "$scratch/$lang" -AppleLanguages "($lang)"
done
