#!/usr/bin/env python3
"""Stage and verify a local GitHub release. Does not publish or use a network."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path, PurePosixPath
import plistlib
import stat
import subprocess
import sys
import tempfile
import zipfile

from build_game import TOOLKIT_REVISION
from package_installer import (BUILD_NUMBER, BUNDLE_ID, EXECUTABLE, MAP_FILES, NAME, PROFILE_SOURCES,
                               VERSION, WOODLAND, interface_hash)
from release_audit import (Audit, AuditError, MAX_MEMBER, PUBLIC_LICENSE, ROOT,
                           check_link, checked_name, sha)

TAG = f"v{VERSION}-preview.{BUILD_NUMBER}"
BASE = f"Fable-TLC-Recompiler-{TAG[1:]}"
APP_ZIP = BASE + "-macOS-arm64.zip"
SOURCE_ZIP = BASE + "-source.zip"
RECIPE = "release/source-files.txt"
STAMP = (2000, 1, 1, 0, 0, 0)
# Only reviewed original artwork, graphs and two UI previews per language.
# Never accept a replacement screenshot just because it has the same name.
PUBLIC_IMAGES = {
    WOODLAND: "20b275c355ae8de48a48d74c0e4ef1c7bedd7ee5bdd106d9e66b584a112798bf",
    "docs/images/albion.svg": "5b0c3f5ac3ecbdc1bb3b89bfd842a3f3c85483b4238d3728d2a37ebe42dbe0ac",
    "docs/images/benchmark-en.svg": "a30bc476d5108043fa2dbed757ace0ad99a0c12d9298e46d8da89e6b49105a39",
    "docs/images/benchmark-ru.svg": "4eb58c2d1f0c8d9cfbabdc3ab5ca40076d362815cc45721953b5566fa62a1fdd",
    "docs/images/modes.svg": "d07bc74ac64585923c30a19158e47fa7fdc21663a0d13f190a00badf1a8947b1",
    "docs/images/installer-en.png": "9485ea1d92ec01f686cc9adba037e26477c585b9e884dc8192fa06bcae32012e",
    "docs/images/installer-ru.png": "4df4551c8f05c5e70131b5ccdd8ac84fada05cda9a0385f57dda82c8bf6a3fd6",
    "docs/images/launcher-en.png": "623736f5d1a5b90246e4022eeeb644f6ee1bc048404c2467bfdd0c0533b554a7",
    "docs/images/launcher-ru.png": "53b605b9cb8b1a742bfb26921536c70e9dea5a1838d7d0eb99b0eb153252fb04",
}


@dataclass(frozen=True)
class Item:
    name: str
    path: Path
    kind: str = "file"

    @property
    def mode(self):
        if self.kind == "dir":
            return stat.S_IFDIR | 0o755
        if self.kind == "link":
            return stat.S_IFLNK | 0o777
        return stat.S_IFREG | (0o755 if self.path.stat().st_mode & 0o111 else 0o644)

    def contents(self):
        if self.kind == "dir":
            return b""
        if self.kind == "link":
            return os.fsencode(os.readlink(self.path))
        if self.path.stat().st_size > MAX_MEMBER:
            raise AuditError("unexpected file size")
        return self.path.read_bytes()


def inventory(folder):
    result = {}
    if folder.is_symlink() or not folder.is_dir():
        raise AuditError("expected an ordinary folder")
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if path.is_symlink():
            kind = "link"
        elif path.is_dir():
            kind = "dir"
        elif path.is_file():
            kind = "file"
        else:
            raise AuditError("unexpected filesystem object")
        result[name] = Item(name, path, kind)
    return result


def files_for_export(root):
    """The working tree may also contain a full Steam copy and private QA."""
    recipe = root / RECIPE
    if recipe.is_symlink() or recipe.resolve() != recipe:
        raise AuditError("unsafe source manifest")
    names = recipe.read_text(encoding="utf-8").splitlines()
    if names != sorted(set(names)) or len({checked_name(n) for n in names}) != len(names):
        raise AuditError("source manifest must be sorted, unique and case safe")
    required = {RECIPE, "LICENSE", "README.md", "game.toml", "RELEASE_NOTES.md",
                "tools/release_audit.py", "tools/release.py", "release/upstream-paths.sha256"}
    if not (required | PUBLIC_IMAGES.keys()).issubset(names):
        raise AuditError("source manifest incomplete")
    if sha(root / "LICENSE") != PUBLIC_LICENSE:
        raise AuditError("review the project license before export")
    if root == ROOT:
        # Keep a stale recipe from silently dropping a new patch.
        for patch in (root / "patches").rglob("*.patch"):
            if patch.relative_to(root).as_posix() not in names:
                raise AuditError("unlisted toolkit patch")
    for name in names:
        if name.split("/")[0] in {"build", "dist", "local-checkpoints", ".git",
                                  "Fable The Lost Chapters", "PROGRESS.md", "CONTINUE.md"}:
            raise AuditError("private source selection")
        path = root / name
        if path.resolve() != path or not path.is_file() or path.stat().st_size > 32*1024**2:
            raise AuditError("expected a regular source file under the repository root")
        yield Item(name, path)


def inspect_source(root, audit):
    files = list(files_for_export(root))
    for item in files:
        audit.name(item.name)
        data = item.contents()
        if item.name in PUBLIC_IMAGES:
            if sha(item.path) != PUBLIC_IMAGES[item.name]:
                raise AuditError("unreviewed installer artwork")
        else:
            if b"\0" in data:
                raise AuditError("unexpected binary source file")
            data.decode("utf-8")
        audit.file(item.name, data)
    return files


def copy_snapshot(root, dest):
    dest.mkdir()
    for item in files_for_export(root):
        path = dest / item.name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(item.contents())
        path.chmod(item.mode & 0o777)


def verify_snapshot(root, snapshot):
    expected = {item.name: item for item in files_for_export(root)}
    folders = {str(p) for key in expected for p in PurePosixPath(key).parents if str(p) != "."}
    actual = inventory(snapshot)
    if actual.keys() != set(expected) | folders:
        raise AuditError("unexpected or missing files in source snapshot")
    for key, item in actual.items():
        if key in folders:
            if item.kind != "dir":
                raise AuditError("unsafe folder in source snapshot")
        elif (item.kind != "file" or item.mode != expected[key].mode
              or item.contents() != expected[key].contents()):
            raise AuditError("snapshot differs from source")


def verify_application(app, snapshot):
    if app.name != NAME or app.is_symlink() or not app.is_dir():
        raise AuditError("expected the packaged Fable installer")
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if (info["CFBundleIdentifier"] != BUNDLE_ID or info["CFBundleShortVersionString"] != VERSION
            or info.get("CFBundleVersion") != BUILD_NUMBER
            or info["CFBundleExecutable"] != EXECUTABLE or info.get("CFBundleLocalizations") != ["en", "ru"]
            or info.get("FableInstallerSource") != interface_hash(snapshot)):
        raise AuditError("incorrect installer identity")
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app], check=True)
    exe = app / "Contents/MacOS" / info["CFBundleExecutable"]
    if subprocess.check_output(["/usr/bin/lipo", "-archs", exe], text=True).strip() != "arm64":
        raise AuditError("installer must be arm64")
    resources = app / "Contents/Resources"
    if (resources / "Woodland.png").read_bytes() != (snapshot / WOODLAND).read_bytes():
        raise AuditError("installed woodland artwork differs from source")
    for icon in ("icon.icns", "launcher.icns"):
        data = (resources / icon).read_bytes()
        if data[:4] != b"icns" or len(data) != int.from_bytes(data[4:8], "big"):
            raise AuditError("missing native icon")
    manifest = json.loads((resources / "dependencies/manifest.json").read_text())
    if manifest["source"] != TOOLKIT_REVISION or manifest["sourceDirty"]:
        raise AuditError("unexpected toolkit base revision")
    for path in ("LICENSE", "THIRD_PARTY.md", "installer/PLAYER.md",
                 "LICENSES/recomp-toolkit/LICENSE", "LICENSES/recomp-toolkit/NOTICE"):
        if (resources / path).read_bytes() != (snapshot / path).read_bytes():
            raise AuditError("installer documentation or license mismatch")
    for filename in ("LICENSE", "NOTICE"):
        if (resources / "kit" / filename).read_bytes() != (snapshot / "LICENSES/recomp-toolkit" / filename).read_bytes():
            raise AuditError("base toolkit license mismatch")
    for path in ("dependencies/ffmpeg/NOTICE.md", "dependencies/vkd3d/LICENSE",
                 "dependencies/sdl/LICENSE.txt", "sources/ffmpeg-7.1.1.tar.xz",
                 "sources/vkd3d-2.1.tar.xz", "dependencies/bin/recomp-translate",
                 "dependencies/d3d8/libd3d8_wgpu.a", "dependencies/compositor/librecomp_compositor.a"):
        if not (resources / path).is_file():
            raise AuditError("missing toolkit dependency, source or notice")
    games = resources / "kit/games"
    if {p.name for p in games.iterdir()} != {"stub", "fable-tlc"}:
        raise AuditError("unexpected game profile")
    profile = games / "fable-tlc"
    expected = {"game.toml": "game.toml", "README.md": "installer/PLAYER.md",
                "steam-files.tsv": "installer/steam-files.tsv"}
    for item in PROFILE_SOURCES:
        expected["native/" + item] = "native/" + item
    for folder in snapshot.glob("metadata*"):
        for name in MAP_FILES:
            key = f"{folder.name}/{name}"
            expected[key] = key
    actual = {k: item for k, item in inventory(profile).items() if item.kind != "dir"}
    if (actual.keys() != expected.keys()
            or any(actual[key].kind != "file" or actual[key].contents() != (snapshot / rel).read_bytes()
                   for key, rel in expected.items())
            or (resources / "kit/tools/verify_steam.py").read_bytes() != (snapshot / "tools/verify_steam.py").read_bytes()):
        raise AuditError("embedded profile does not match the public source")


def member_name(key, item):
    return key + ("/" if item.kind == "dir" else "")


def write_archive(path, items):
    """Fixed dates and permissions. Do not copy xattrs, resource forks or owners."""
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for key, item in sorted(items.items()):
            info = zipfile.ZipInfo(member_name(key, item), STAMP)
            info.create_system = 3
            info.external_attr = (item.mode << 16) | (0x10 if item.kind == "dir" else 0)
            method = zipfile.ZIP_DEFLATED if item.kind == "file" else zipfile.ZIP_STORED
            archive.writestr(info, item.contents(), compress_type=method, compresslevel=6)


def check_archive(path, expected, audit, app_prefix=None):
    """Compare every member with the signed input or the inspected source tree."""
    seen = set()
    kinds = {key: obj.kind for key, obj in expected.items()}
    with zipfile.ZipFile(path) as archive:
        if archive.comment or len(archive.infolist()) != len(expected):
            raise AuditError("unexpected archive metadata or entry count")
        for record in archive.infolist():
            name = record.filename
            key = name.removesuffix("/")
            token = audit.name(name)
            item = expected.get(key)
            if (item is None or token in seen or name != member_name(key, item)
                    or record.extra or record.comment or record.date_time != STAMP
                    or record.create_system != 3 or record.flag_bits & ~0x800
                    or record.file_size > MAX_MEMBER or record.external_attr >> 16 != item.mode):
                raise AuditError("unexpected archive member, timestamp or permissions")
            seen.add(token)
            data = archive.read(record)
            if data != item.contents():
                raise AuditError("archive member differs from release input")
            if item.kind == "link":
                check_link(key, data, kinds)
                audit.content(data, False)
                audit.counts["safe_sibling_links"] += 1
            elif item.kind == "file" and app_prefix and key.startswith(app_prefix + "/"):
                # The public source files were already checked, then compared
                # byte-for-byte above. Only the app introduces new payloads.
                rel = key.removeprefix(app_prefix + "/")
                audit.file(rel, data, relative_app_path=rel)
    audit.counts["verified_release_archives"] += 1


def archive_inputs(snapshot, app):
    source = inventory(snapshot)
    source_files = {BASE: Item("", snapshot, "dir")}
    source_files.update({f"{BASE}/{key}": item for key, item in source.items()})
    yield SOURCE_ZIP, source_files, None
    if app is None:
        return
    folder = "Fable TLC Recompiler"
    bundle = f"{folder}/{NAME}"
    items = {folder: Item("", snapshot, "dir"), bundle: Item("", app, "dir"),
             f"{folder}/Read Me.txt": source["release/Read Me.txt"],
             f"{folder}/Source": Item("", snapshot, "dir")}
    items.update({f"{folder}/Source/{key}": item for key, item in source.items()})
    items.update({f"{bundle}/{key}": item for key, item in inventory(app).items()})
    yield APP_ZIP, items, bundle


def make_report(output, app, steam, extra, *, building):
    # Compare against an absolute spelling but keep every symlink visible
    # to the manifest and snapshot checks. Do not resolve the input here.
    output = output.absolute()
    if output.is_symlink() or output.resolve() != output:
        raise AuditError("unsafe release directory")
    snapshot = output / "repository"
    verify_snapshot(ROOT, snapshot)
    audit = Audit.for_publication(ROOT, steam, extra)
    files = inspect_source(snapshot, audit)
    if app is not None:
        verify_application(app, snapshot)
    assets = output / "assets"
    archives = []
    for name, entries, prefix in archive_inputs(snapshot, app):
        path = assets / name
        if building:
            write_archive(path, entries)
        check_archive(path, entries, audit, prefix)
        archives.append(path)
    if audit.counts["reviewed_license_files"] != (1 if app is None else 2):
        raise AuditError("license check incomplete")
    report = {
        "release": TAG,
        "public_source_files": len(files),
        "installer_checked": app is not None,
        "steam_copy_hash_check": steam is not None,
        "included_history": False,
        "checks": audit.report(),
        "scope": "Reviewed file list, local identity markers, credential patterns, known Steam files, "
                 "nested archives, relative links and ZIP metadata. Heuristic checks cannot prove anonymity."
    }
    texts = {
        assets / "PRIVACY-CHECK.json": (json.dumps(report, indent=2, sort_keys=True) + "\n").encode(),
        output / "RELEASE_NOTES.md": (snapshot / "RELEASE_NOTES.md").read_bytes(),
    }
    for path, data in texts.items():
        if building:
            path.write_bytes(data)
        if path.read_bytes() != data:
            raise AuditError("release report or notes changed")
        # Notes were inspected in the source snapshot and compared byte-for-byte above.
        if path.name != "RELEASE_NOTES.md":
            audit.content(data, False)
    sums = "".join(f"{sha(p)}  {p.name}\n" for p in sorted([*archives, assets / "PRIVACY-CHECK.json"]))
    if building:
        (assets / "SHA256SUMS").write_text(sums)
    if (assets / "SHA256SUMS").read_text() != sums:
        raise AuditError("checksum manifest changed")
    if ({p.name for p in output.iterdir()} != {"assets", "repository", "RELEASE_NOTES.md"}
            or {p.name for p in assets.iterdir()} != ({p.name for p in archives} | {"SHA256SUMS", "PRIVACY-CHECK.json"})
            or any(p.is_symlink() for p in [*output.iterdir(), *assets.iterdir()])):
        raise AuditError("unexpected release files or links")
    return report


def build(output, app, steam, extra=()):
    if output.exists() or output.is_symlink():
        raise AuditError("choose a new output directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        stage = Path(scratch) / "release"
        (stage / "assets").mkdir(parents=True)
        copy_snapshot(ROOT, stage / "repository")
        report = make_report(stage, app, steam, extra, building=True)
        stage.rename(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-only", action="store_true", help="skip the signed installer")
    parser.add_argument("--installer", type=Path, default=ROOT / "dist" / NAME)
    parser.add_argument("--steam", type=Path, help="also compare against every local game file by hash")
    parser.add_argument("--private-stdin", action="store_true",
                        help="read additional private identifiers, one per line, without logging them")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, default=ROOT / "dist/github" / TAG)
    mode.add_argument("--verify", type=Path, help="repeat all checks against an existing release")
    args = parser.parse_args()
    steam = args.steam
    if steam is None and (ROOT / "Fable The Lost Chapters").is_dir():
        steam = ROOT / "Fable The Lost Chapters"
    extra = {line.strip() for line in sys.stdin if line.strip()} if args.private_stdin else set()
    app = None if args.source_only else args.installer.absolute()
    if args.verify:
        report = make_report(args.verify, app, steam, extra, building=False)
    else:
        report = build(args.output, app, steam, extra)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (AuditError, OSError, UnicodeError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        # Keep audit failures safe to paste into an issue.
        detail = str(exc) if isinstance(exc, AuditError) else type(exc).__name__
        sys.exit(f"Release check failed ({detail}).")
