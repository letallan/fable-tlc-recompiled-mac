#!/usr/bin/env python3
"""Package the pinned desktop installer and the Fable translation recipe."""

import argparse
import ctypes
import hashlib
import os
import plistlib
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

from apfs import copy2_fresh
from build_game import ROOT, prepare_toolkit


NAME = 'Fable TLC Installer.app'
BUNDLE_ID = 'dev.fablerecomp.tlc.installer'
VERSION = '0.1.0'
BUILD_NUMBER = '4'
MAP_FILES = ('entries.tsv', 'metadata.txt', 'noreturn.tsv', 'spans.tsv', 'tables.tsv')
# Positive list. Never package a local mod, save, language bank, Finder
# metadata or an arbitrary file dropped beside the native sources.
PROFILE_SOURCES = (
    'cache_hints.py', 'crt_hints.py', 'd3d9-methods.json', 'dialog_macos.mm', 'format_hints.py',
    'fable_fx.h', 'fable_fx_inspect.h', 'fable_fx_motion.h', 'fable_hud.h',
    'fable_interpolation.h', 'fable_temporal.h',
    'microthread.cpp', 'microthread.h', 'qa_observers.cpp', 'texture_hints.py',
    'launcher/EnginePanel.swift', 'launcher/EngineSettings.swift', 'launcher/GameProfile.swift',
    'launcher/Launcher.swift', 'launcher/FunctionKeys.swift', 'launcher/Library.swift', 'launcher/Language.swift', 'launcher/Theme.swift',
)


def public_file(source, destination):
    source = Path(source)
    if source.resolve() != source or not source.is_file() or not source.is_relative_to(ROOT):
        raise ValueError(f'Expected a regular project file for {destination.name}')
    destination.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(source, destination)


def prepare_license_permissions(folder):
    """Keep local third-party notices readable with the same modes as in the ZIP."""
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError('Expected a local license directory')
    for path in folder.rglob('*'):
        if not path.is_symlink() and path.is_file():
            path.chmod(0o755 if path.stat().st_mode & 0o111 else 0o644)


INSTALLER_SOURCES = (
    'installer/Swift/Backend.swift', 'installer/Swift/FableInstaller.swift',
    'installer/Swift/InstallModel.swift', 'installer/Swift/InstallerActions.swift',
    'installer/Swift/InstallerCopy.swift', 'installer/Swift/InstallerView.swift',
    'installer/Swift/PlayerGuide.swift',
    'native/launcher/Theme.swift',
)
WOODLAND = 'installer/Assets/Woodland.png'
ICON_SOURCE = 'installer/Assets/Emblem.swift'
EXECUTABLE = 'FableInstaller'


def interface_hash(root):
    digest = hashlib.sha256()
    sources = [*INSTALLER_SOURCES, ICON_SOURCE, WOODLAND, 'tools/package_installer.py',
               'tools/apfs.py', 'tools/build_game.py', 'tools/build_renderer.py', 'tools/verify_steam.py']
    sources.extend(sorted(p.relative_to(root).as_posix() for p in (root / 'patches').rglob('*.patch')))
    for name in sources:
        path = root / name
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f'Unexpected installer source: {name}')
        digest.update(name.encode() + b'\0' + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def swift_command():
    cache = ROOT / 'build/installer-module-cache'
    cache.mkdir(parents=True, exist_ok=True)
    return ['/usr/bin/xcrun', 'swiftc', '-swift-version', '5', '-O', '-target', 'arm64-apple-macos14.0',
            '-module-cache-path', cache, '-file-prefix-map', f'{ROOT}=/build/fable',
            '-debug-prefix-map', f'{ROOT}=/build/fable']


def write_icon(iconset, destination):
    # Modern ICNS entries are PNGs framed by a four-character type and
    # a big-endian size. Keep 1x and Retina variants at their native sizes.
    def record(code, data):
        return code.encode('ascii') + (len(data) + 8).to_bytes(4, 'big') + data

    records = bytearray()
    for points, regular, retina in [(16, 'icp4', 'ic11'), (32, 'icp5', 'ic12'),
                                    (128, 'ic07', 'ic13'), (256, 'ic08', 'ic14'), (512, 'ic09', 'ic10')]:
        for code, suffix, size in [(regular, '', points), (retina, '@2x', 2 * points)]:
            data = (iconset / f'icon_{points}x{points}{suffix}.png').read_bytes()
            if data[:8] != b'\x89PNG\r\n\x1a\n' or data[16:24] != size.to_bytes(4, 'big') * 2:
                raise ValueError(f'Invalid icon for {code}')
            records.extend(record(code, data))
    destination.write_bytes(record('icns', records))


def build_art(work, resources, installer):
    public_file(ROOT / WOODLAND, resources / 'Woodland.png')
    draw = work / 'draw-emblem'
    subprocess.run([*swift_command(), ROOT / ICON_SOURCE, '-o', draw], check=True)
    launcher = work / 'launcher.iconset'
    setup = work / 'installer.iconset'
    subprocess.run([draw, launcher, *([setup] if installer else [])], check=True)
    if installer:
        write_icon(setup, resources / 'icon.icns')
    write_icon(launcher, resources / ('launcher.icns' if installer else 'icon.icns'))


def build_interface(work, contents):
    resources = contents / 'Resources'
    identity = interface_hash(ROOT)
    subprocess.run([*swift_command(), '-parse-as-library', *(ROOT / name for name in INSTALLER_SOURCES),
                    '-o', contents / 'MacOS' / EXECUTABLE], check=True)
    build_art(work, resources, installer=True)
    plist = dict(CFBundleExecutable=EXECUTABLE, CFBundleIdentifier=BUNDLE_ID, CFBundleName=NAME[:-4],
                 CFBundleDisplayName=NAME[:-4], CFBundleVersion=BUILD_NUMBER, CFBundleShortVersionString=VERSION,
                 CFBundleIconFile='icon.icns', CFBundlePackageType='APPL', LSMinimumSystemVersion='14.0',
                 NSHighResolutionCapable=True, NSPrincipalClass='NSApplication', CFBundleDevelopmentRegion='en',
                 CFBundleLocalizations=['en', 'ru'], FableInstallerSource=identity)
    (contents / 'Info.plist').write_bytes(plistlib.dumps(plist))


def copy_profile(destination):
    destination.mkdir()
    public_file(ROOT / 'game.toml', destination / 'game.toml')
    public_file(ROOT / 'installer/PLAYER.md', destination / 'README.md')
    public_file(ROOT / 'installer/steam-files.tsv', destination / 'steam-files.tsv')
    config = tomllib.loads((ROOT / 'game.toml').read_text())
    maps = [config['translate']['code_map']]
    maps += [module.get('code_map', f'metadata-{key}') for key, module in config['modules']['aux'].items()]
    for name in maps:
        if not (name == 'metadata' or name in ('metadata-' + key for key in config['modules']['aux'])):
            raise ValueError('Invalid module metadata directory')
        folder = ROOT / name
        facts = dict(line.split('=', 1) for line in (folder / 'metadata.txt').read_text().splitlines() if '=' in line)
        if int(facts['functions']) == 0:
            raise ValueError(f'No static functions in {folder}. Generate the map before packaging.')
        for item in MAP_FILES:
            public_file(folder / item, destination / name / item)
    for item in PROFILE_SOURCES:
        public_file(ROOT / 'native' / item, destination / 'native' / item)


def publish(app, output, identifier=BUNDLE_ID):
    if not output.exists():
        app.rename(output)
        return
    with (output / 'Contents/Info.plist').open('rb') as previous:
        if output.is_symlink() or plistlib.load(previous).get('CFBundleIdentifier') != identifier:
            raise ValueError(f'Another application already exists at {output}')
    # APFS exchanges the two bundles atomically, including when rebuilding from an older release.
    swap = ctypes.CDLL(None, use_errno=True).renamex_np
    if swap(os.fsencode(app), os.fsencode(output), 2) != 0:
        errno = ctypes.get_errno()
        raise OSError(errno, os.strerror(errno), str(output))


def package(toolkit, destination):
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as temp:
        work = Path(temp)
        app = work / NAME
        contents = app / 'Contents'
        resources = contents / 'Resources'
        resources.mkdir(parents=True)
        prepared, _ = prepare_toolkit(toolkit, work / 'prepared')
        original = toolkit.resolve() / 'Contents'
        (contents / 'MacOS').mkdir()
        build_interface(work, contents)
        # CMake includes an example Windows signing credential. It is not
        # needed for an Apple Silicon build. Never distribute key containers.
        ignore = shutil.ignore_patterns('.DS_Store', '._*', '__pycache__', '*.pyc', '*.orig', '*.rej',
                                        '*.pfx', '*.p12', '*.keychain-db')
        for name in ('dependencies', 'extractors.json', 'licenses', 'python', 'sources'):
            source = prepared.parent / name if name == 'dependencies' else original / 'Resources' / name
            if source.is_dir():
                shutil.copytree(source, resources / name, symlinks=True, ignore=ignore, copy_function=copy2_fresh)
            else:
                shutil.copyfile(source, resources / name)
        prepare_license_permissions(resources / 'licenses')
        kit = resources / 'kit'
        shutil.copytree(prepared, kit, symlinks=True, copy_function=copy2_fresh,
                        ignore=lambda path, names: set(ignore(path, names)) | {'games'})
        games = kit / 'games'
        games.mkdir()
        shutil.copytree(prepared / 'games/stub', games / 'stub', ignore=ignore, copy_function=copy2_fresh)
        public_file(ROOT / 'tools/verify_steam.py', kit / 'tools/verify_steam.py')
        copy_profile(games / 'fable-tlc')
        for item in ('LICENSE', 'THIRD_PARTY.md', 'LICENSES/recomp-toolkit/LICENSE',
                     'LICENSES/recomp-toolkit/NOTICE', 'installer/PLAYER.md'):
            public_file(ROOT / item, resources / item)
        subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', str(app)], check=True)
        subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(app)], check=True)
        publish(app, destination / NAME)
    return destination / NAME


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolkit', type=Path, default=Path('/Applications/Recomp Toolkit.app'))
    parser.add_argument('--destination', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    try:
        print(package(args.toolkit, args.destination.resolve()))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Packaging failed: {error}\n')
