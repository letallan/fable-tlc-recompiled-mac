#!/usr/bin/env python3
"""Exercise the packaged installer's backend with an isolated user profile."""

import argparse
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def check_linked_libraries(binary):
    """Verify that the runtime can resolve its dependencies on a clean Mac."""
    contents = binary.parent.parent
    frameworks = contents / 'Frameworks'
    commands = subprocess.check_output(['/usr/bin/otool', '-l', binary], text=True)
    for image in [binary, *sorted(frameworks.glob('*.dylib'))]:
        architectures = subprocess.check_output(['/usr/bin/lipo', '-archs', image], text=True).split()
        assert 'arm64' in architectures, f'{image.name} cannot be loaded by the ARM64 process'
        linkage = subprocess.check_output(['/usr/bin/otool', '-L', image], text=True)
        for line in linkage.splitlines()[1:]:
            name = line.strip().split(' (compatibility version ', 1)[0]
            if name.startswith(('/System/Library/', '/usr/lib/')):
                continue
            if name.startswith('@rpath/'):
                assert re.search(r'cmd LC_RPATH\s+cmdsize \d+\s+path @executable_path/\.\./Frameworks \(', commands), binary
                dependency = frameworks / name.removeprefix('@rpath/')
            elif name.startswith('@loader_path/'):
                dependency = image.parent / name.removeprefix('@loader_path/')
            elif name.startswith('@executable_path/'):
                dependency = binary.parent / name.removeprefix('@executable_path/')
            else:
                raise AssertionError(f'External library in {image.name}: {name}')
            assert dependency.resolve().is_relative_to(contents.resolve()) and dependency.is_file(), (image, name)


def verify_installed(root, source):
    """Check a finished installation against the Steam folder used to build it."""
    manifest = json.loads((root / '.recomp-toolkit/installation.json').read_text())
    assert manifest['gameId'] == 'fable-tlc'
    assert manifest['profileId'] == 'Fable TLC'
    assert manifest['profile']['relativeRoot'] == ''
    assert set(manifest['ownedArtifacts']) == {
        'Fable TLC.app', 'Configure Fable The Lost Chapters.app', 'Game Data', '.recomp-toolkit/logs'
    }
    for key in ('game', 'configure'):
        binary = root / manifest['launchPaths'][key]
        assert subprocess.check_output(['/usr/bin/lipo', '-archs', binary], text=True).strip() == 'arm64'
        app = binary.parents[2]
        with (app / 'Contents/Info.plist').open('rb') as stream:
            assert plistlib.load(stream)['LSMinimumSystemVersion'] == '14.0'
        subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', app], check=True)
        check_linked_libraries(binary)
    data = root / 'Game Data'

    def file_names(folder):
        return {p.relative_to(folder) for p in folder.rglob('*') if p.is_file() and p.name != '.DS_Store'}

    def digest(path):
        with path.open('rb') as stream:
            return hashlib.file_digest(stream, 'sha256').digest()

    original, copied = file_names(source), file_names(data)
    if original != copied:
        raise ValueError(f'Game Data differs from Steam: missing {sorted(original - copied)}, extra {sorted(copied - original)}')
    size = 0
    for name in sorted(original):
        expected, actual = source / name, data / name
        size += expected.stat().st_size
        if expected.stat().st_size != actual.stat().st_size or digest(expected) != digest(actual):
            raise ValueError(f'Game Data file differs from Steam: {name}')
    print(f'Verified both ARM64 bundles and {len(original)} Steam files ({size:,} bytes) in {root}.')


def check_launcher(python, resources, storage, root, env):
    # Resolve the Play button without opening a GUI or accepting an agreement.
    target = subprocess.check_output(
        [python, '-c', 'import library, sys; from pathlib import Path; '
         'print(library.play({"game": "fable-tlc"}, Path(sys.argv[1]))["binary"])', storage],
        cwd=resources / 'kit/tools', env=env, text=True).strip()
    manifest = json.loads((root / '.recomp-toolkit/installation.json').read_text())
    assert Path(target) == root / manifest['launchPaths']['configure'], target
    info = plistlib.loads((Path(target).parent.parent / 'Info.plist').read_bytes())
    assert info.get('FableLauncherVersion') == 1
    if (resources / 'launcher.icns').is_file():
        art = Path(target).parent.parent / 'Resources'
        assert (art / 'icon.icns').read_bytes() == (resources / 'launcher.icns').read_bytes()
        assert (art / 'Woodland.png').read_bytes() == (resources / 'Woodland.png').read_bytes()
    for language in ('en', 'ru'):
        info_strings = Path(target).parent.parent / 'Resources' / (language + '.lproj') / 'InfoPlist.strings'
        assert 'Fable Launcher' in info_strings.read_text(), language
    game_contents = (root / manifest['launchPaths']['game']).parent.parent
    game_info = plistlib.loads((game_contents / 'Info.plist').read_bytes())
    assert game_info.get('FableMetalFXVersion') == 3
    installer_info = plistlib.loads((resources.parent / 'Info.plist').read_bytes())
    if int(installer_info['CFBundleVersion']) >= 2:
        assert game_info.get('FableShadowMapMax') == 2048
    if int(installer_info['CFBundleVersion']) >= 3:
        assert game_info.get('FableUIScaling') is True
    print('Play resolves to the installed native Fable Launcher.', flush=True)


def prepare_upgrade(previous, storage, root, home, profile):
    """Clone a completed QA install. The original install and its registry stay untouched."""
    previous = previous.resolve(strict=True)
    if root.is_relative_to(previous):
        raise ValueError('The upgrade workspace must be separate from the previous test')
    record = Path('fable-tlc/registry.json')
    registry = json.loads((previous / 'library' / record).read_text())
    if (registry.get('gameId') != 'fable-tlc' or registry.get('activeJobs') or
            Path(registry['destination']).resolve() != previous / 'installed' or
            not (previous / 'clean-home').is_dir()):
        raise ValueError('Use the --work directory of a completed --full test')
    before = json.loads((previous / 'installed/.recomp-toolkit/installation.json').read_text())
    subprocess.run(['/bin/cp', '-cR', previous / 'installed', root], check=True)
    registry['destination'] = str(root)
    (storage / record).parent.mkdir()
    (storage / record).write_text(json.dumps(registry))
    support = home / 'Library/Application Support'
    seed = support / 'Fable TLC'
    if profile:
        if not (profile / 'Documents/My Games/Fable/Saves').is_dir() or home.is_relative_to(profile.resolve()):
            raise ValueError('Expected a separate QA profile with a save directory')
        shutil.copytree(profile, seed, ignore=shutil.ignore_patterns('session.lock', 'game-path.txt'))
    else:
        slot = seed / 'Documents/My Games/Fable/Saves/Default/QA/Save.qs'
        slot.parent.mkdir(parents=True)
        slot.write_bytes(os.urandom(256))
    pack = support / 'Fable TLC Launcher/Language Packs/QA/marker'
    pack.parent.mkdir(parents=True)
    pack.write_bytes(os.urandom(32))
    marker = root / 'qa-unmanaged-file.txt'
    with marker.open('xb') as stream:
        stream.write(os.urandom(32))
    tracked = [path for path in seed.rglob('*') if path.is_file()] + [marker, pack]
    return before['jobId'], {path: hashlib.sha256(path.read_bytes()).digest() for path in tracked}


def check(bundle, source, work, full=False, upgrade_from=None, profile=None):
    resources = bundle / 'Contents/Resources'
    storage = work / 'library'
    storage.mkdir()
    python = resources / 'python/bin/python3'
    env = dict(os.environ, PATH=f'{python.parent}:/usr/bin:/bin:/usr/sbin:/sbin', PYTHONDONTWRITEBYTECODE='1')
    if full or upgrade_from:
        # Exercise the tools available to a player who has installed only the CLT.
        home = work / 'clean-home'
        home.mkdir()
        env = {k: v for k, v in env.items() if not k.startswith(('RECOMP_', 'FABLE_', 'RUST', 'CARGO_', 'PYTHONPATH'))}
        env.update(HOME=str(home), CFFIXED_USER_HOME=str(home), CLANG_MODULE_CACHE_PATH=str(home / 'clang-cache'),
                   SWIFT_MODULECACHE_PATH=str(home / 'swift-cache'))
        env['DEVELOPER_DIR'] = '/Library/Developer/CommandLineTools'
        subprocess.run(['/usr/bin/xcrun', '--find', 'clang'], env=env, check=True)
    cmd = [python, '-u', resources / 'kit/tools/library.py', '--storage', storage, '--request']

    def query(action, **fields):
        request = dict(action=action, game='fable-tlc', **fields)
        output = subprocess.check_output([*cmd, json.dumps(request)], env=env, text=True)
        return json.loads(output.splitlines()[-1])['result']

    if upgrade_from:
        root = work / 'installed'
        old_job, expected = prepare_upgrade(upgrade_from, storage, root, home, profile)
        verify_installed(root, source)
        item = query('catalog')['games'][0]
        assert Path(item['managedSource']) == root / 'Game Data' and Path(item['installation']) == root, item
        req = dict(action='install', game='fable-tlc', source=item['managedSource'], destination=str(root))
        log_path = work / 'upgrade.log'
        print(f'Rebuilding the cloned installation using only its Game Data. Log: {log_path}', flush=True)
        with log_path.open('w') as stream:
            subprocess.run([*cmd, json.dumps(req)], env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)
        after = json.loads((root / '.recomp-toolkit/installation.json').read_text())
        assert after['jobId'] != old_job
        for path, digest in expected.items():
            assert path.is_file() and hashlib.sha256(path.read_bytes()).digest() == digest, path
        print(f'Preserved {len(expected)} profile, language and unmanaged files during rebuild.', flush=True)
        verify_installed(root, source)
        check_launcher(python, resources, storage, root, env)
        return
    catalog = query('catalog')['games']
    assert [g['id'] for g in catalog] == ['fable-tlc']
    assert query('check')['ready']
    inspection = query('inspect', source=str(source))['candidates']
    assert len(inspection) == 1 and inspection[0]['installable'], inspection
    print('Valid Steam install recognized by packaged installer.', flush=True)

    fixture = work / 'incomplete'
    # Copy-on-write on APFS. Exercise one broken input at a time in a full layout.
    subprocess.run(['/bin/cp', '-cR', source, fixture], check=True)
    profile = tomllib.loads((resources / 'kit/games/fable-tlc/game.toml').read_text())
    executable = profile['game']['executable']
    (fixture / executable).write_bytes(b'wrong version')
    assert not any(c['installable'] for c in query('inspect', source=str(fixture))['candidates'])
    shutil.copyfile(source / executable, fixture / executable)
    for module in profile['modules']['aux'].values():
        name = module['name']
        library = fixture / name
        with library.open('r+b') as stream:
            stream.seek(-1, os.SEEK_END)
            last = stream.read(1)[0]
            stream.seek(-1, os.SEEK_END)
            stream.write(bytes([last ^ 1]))
        assert not any(c['installable'] for c in query('inspect', source=str(fixture))['candidates']), name
        shutil.copyfile(source / name, library)
    missing = 'data/Video/lionhead_logo.wmv'
    (fixture / missing).unlink()
    results = query('inspect', source=str(fixture))['candidates']
    assert results and not results[0]['installable'], results
    print('Unsupported EXE, each modified DLL and missing game resources rejected.', flush=True)

    # Cancel after a real job exists and verify the library can resume the same job.
    cancel = work / 'cancel'
    req = dict(action='install', game='fable-tlc', source=str(source), destination=str(work / 'installed'), cancelFile=str(cancel))
    for attempt in (1, 2):
        with subprocess.Popen([*cmd, json.dumps(req)], stdout=subprocess.PIPE, env=env, text=True) as job:
            errors = []
            for line in job.stdout:
                event = json.loads(line)
                # The full check interrupts Clang once an object has actually compiled.
                if full and attempt == 2:
                    interrupt = re.search(r'\[\d+/\d+\] Building (?:C|CXX) object ', event.get('text', ''))
                else:
                    interrupt = event.get('message') == 'Copying your game files'
                if interrupt:
                    cancel.touch()
                if event['kind'] == 'error':
                    errors.append(event)
            status = job.wait()
        assert status and errors and errors[-1]['diagnostic']['code'] == 'cancelled', errors
        cancel.unlink()
        jobs = query('catalog')['games'][0]['recoverableJobs']
        assert len(jobs) == 1 and jobs[0]['canResume'] and jobs[0]['stage'] == 'cancelled', jobs
        if attempt == 1:
            req['jobId'] = jobs[0]['jobId']
        else:
            assert jobs[0]['jobId'] == req['jobId']
    print('Cancellation and retry preserve the installation journal. No partial app was published.')
    assert not (work / 'installed/Fable TLC.app').exists()
    if full:
        log_path = work / 'clean-install.log'
        print(f'Resuming the build with Apple Command Line Tools. Log: {log_path}', flush=True)
        with log_path.open('w') as stream:
            subprocess.run([*cmd, json.dumps(req)], env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)
        root = work / 'installed'
        verify_installed(root, source)
        check_launcher(python, resources, storage, root, env)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installer', type=Path, default=ROOT / 'dist/Fable TLC Installer.app')
    parser.add_argument('--install', type=Path, default=ROOT / 'Fable The Lost Chapters')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--verify-installed', type=Path, help='verify an existing installation without rebuilding')
    mode.add_argument('--full', action='store_true', help='resume through a complete offline ARM64 build with standalone CLT')
    mode.add_argument('--upgrade-from', type=Path, help='clone and rebuild a previous --full work directory')
    parser.add_argument('--seed-profile', type=Path, help='copy a QA profile into the isolated home before an upgrade')
    parser.add_argument('--work', type=Path, help='keep logs and installed game in this new directory')
    args = parser.parse_args()
    if args.seed_profile and not args.upgrade_from:
        parser.error('--seed-profile requires --upgrade-from')
    if args.verify_installed:
        if args.work:
            parser.error('--work is used only when running an installation')
        verify_installed(args.verify_installed.resolve(strict=True), args.install.resolve(strict=True))
    elif args.work:
        args.work.mkdir(parents=True, exist_ok=False)
        check(args.installer.resolve(), args.install.resolve(), args.work.resolve(), args.full,
              args.upgrade_from, args.seed_profile)
    else:
        with tempfile.TemporaryDirectory() as work:
            check(args.installer.resolve(), args.install.resolve(), Path(work).resolve(), args.full,
                  args.upgrade_from, args.seed_profile)
