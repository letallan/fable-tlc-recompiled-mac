#!/usr/bin/env python3
"""Build a standalone ARM64 launcher for an existing Fable installation."""
import argparse
from pathlib import Path
import plistlib
import subprocess
import tempfile

from package_installer import build_art, publish
from qa_common import ROOT, DEFAULT_INSTALL, resolve_install

NAME = "Fable Launcher.app"
IDENTIFIER = "dev.fablerecomp.tlc.launcher"


def build(install, destination):
    resolve_install(install)
    destination.mkdir(parents=True, exist_ok=True)
    title = Path(NAME).stem
    output = destination / NAME
    with tempfile.TemporaryDirectory(dir=destination) as folder:
        app = Path(folder) / output.name
        contents = app / "Contents"
        exe = contents / "MacOS/FableLauncher"
        exe.parent.mkdir(parents=True)
        (contents / "Resources").mkdir()
        cache = ROOT / "build/launcher-module-cache"
        subprocess.run(["/usr/bin/xcrun", "swiftc", "-swift-version", "5", "-O", "-parse-as-library",
                        "-target", "arm64-apple-macos14.0", "-module-cache-path", cache,
                        *sorted((ROOT / "native/launcher").glob("*.swift")), "-o", exe], check=True)
        plist = dict(CFBundleExecutable=exe.name, CFBundleName=title, CFBundleDisplayName=title,
                     CFBundleIdentifier=IDENTIFIER, CFBundlePackageType="APPL", CFBundleIconFile="icon.icns",
                     CFBundleVersion="3", CFBundleShortVersionString="1.1",
                     FableLauncherVersion=1, LSMinimumSystemVersion="14.0",
                     CFBundleDevelopmentRegion="en", CFBundleLocalizations=["en", "ru"],
                     NSHighResolutionCapable=True, NSPrincipalClass="NSApplication")
        (contents / "Info.plist").write_bytes(plistlib.dumps(plist))
        build_art(Path(folder), contents / "Resources", installer=False)
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", app], check=True)
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app], check=True)
        publish(app, output, IDENTIFIER)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, default=DEFAULT_INSTALL)
    args = parser.parse_args()
    root = args.install.resolve(strict=True)
    print(build(root, root.parent))
