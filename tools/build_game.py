#!/usr/bin/env python3
"""Build the native Fable TLC host from a local Steam installation."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
from apfs import copy2_fresh
from build_renderer import build_dependencies


ROOT = Path(__file__).resolve().parents[1]
TOOLKIT_REVISION = "05392effc17c354a7315fd0102d2a304925be80d"


def verify_host_cache(kit, build, game=ROOT):
    """Compare the pinned Toolkit's per-image input fingerprints and emitted source counts."""
    cache = build / "recomp"
    if not (cache / "translate.stamp").is_file():
        raise ValueError(f"No translation stamp in {cache}. Run a regular build first.")
    if not (kit.parent / "dependencies/manifest.json").is_file():
        raise ValueError("Host-only validation requires the bundled translator.")
    toolkit = runpy.run_path(str(kit / "tools/build.py"))
    cfg = toolkit["game_config"].load(game, build)
    expected = toolkit["rust_translation_fingerprints"](cfg, build)
    try:
        recorded = toolkit["read_translation_stamp"](cache / "translate.stamp")
    except AttributeError as error:
        raise ValueError(f"Malformed translation stamp in {cache}. Run a regular build first.") from error
    stale = sorted(key for key in expected.keys() | recorded.keys()
                   if expected.get(key) != recorded.get(key))
    if stale:
        raise ValueError("Translation inputs changed or stamp is incomplete for: "
                         + ", ".join(stale) + ". Run a regular build first.")
    for key in expected:
        main = key == "main"
        directory = cache / "gen" if main else cache / "gen" / ("aux-" + key)
        report = cache / ("translate-report.json" if main else f"translate-{key}-report.json")
        if not toolkit["image_generated"](build, key) or not report.is_file():
            raise ValueError(f"Incomplete generated image {key}. Run a regular build first.")
        counts = json.loads(report.read_bytes())
        entries = len(list(directory.glob("chunk_entries_*.c")))
        bodies = len(list(directory.glob("chunk_*.c"))) - entries
        if (not isinstance(counts, dict) or bodies != counts.get("body_chunks") or entries != counts.get("entry_chunks")
                or not all((directory / f).is_file() for f in ("table.c", "body.h", "funcs.h", "call_facts.c"))):
            raise ValueError(f"Incomplete generated sources for {key}. Run a regular build first.")


def prepare_toolkit(app, destination, *, upstream_wgpu=False):
    resources = app.resolve() / "Contents/Resources"
    manifest = json.loads((resources / "dependencies/manifest.json").read_text())
    if manifest["source"] != TOOLKIT_REVISION or manifest["sourceDirty"]:
        raise ValueError(f"Expected Recomp Toolkit source revision {TOOLKIT_REVISION}")
    destination.mkdir(parents=True, exist_ok=True)
    patches = sorted((ROOT / "patches").rglob("*.patch"))
    if upstream_wgpu:
        patches.remove(ROOT / "patches/zz-metal-presentation/wgpu-source.patch")
        patches.append(ROOT / "variants/upstream-wgpu.patch")
    digest = hashlib.sha256(TOOLKIT_REVISION.encode())
    for patch in patches:
        digest.update(patch.relative_to(ROOT).as_posix().encode() + b"\0" + patch.read_bytes())
    signature = digest.hexdigest()
    stamp = destination / "source.sha256"
    kit = destination / "kit"
    if not stamp.exists() or stamp.read_text() != signature or not kit.is_dir():
        with tempfile.TemporaryDirectory(dir=destination) as tmp:
            source = Path(tmp) / "kit"
            shutil.copytree(resources / "kit", source, symlinks=True, copy_function=copy2_fresh)
            for patch in patches:
                subprocess.run(["/usr/bin/patch", "-t", "-p1", "-i", str(patch)], cwd=source, check=True)
            if kit.exists() or kit.is_symlink():
                if kit.is_symlink() or not kit.is_dir():
                    raise ValueError(f"Expected a local toolkit directory: {kit}")
                subprocess.run(["/usr/bin/rsync", "-rclp", "--delete", str(source) + "/", str(kit) + "/"],
                               check=True)
            else:
                # Preserve the clones in a new build or installer staging tree.
                source.rename(kit)
        stamp.write_text(signature)
    dependencies = build_dependencies(kit, resources / "dependencies", upstream_wgpu=upstream_wgpu)
    for name, target in (("sources", resources / "sources"), ("dependencies", dependencies)):
        link = destination / name
        if link.is_symlink() and link.resolve() != target:
            link.unlink()
        if not link.exists():
            link.symlink_to(target, target_is_directory=True)
    return kit, resources / "python/bin/python3"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, default=ROOT / "Fable The Lost Chapters")
    parser.add_argument("--toolkit", type=Path, default=Path("/Applications/Recomp Toolkit.app"))
    parser.add_argument("--build-root", type=Path, default=ROOT / "build")
    parser.add_argument("--target", choices=("app", "headless", "smoke", "gen"), default="app")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--regenerate", metavar="MODULES",
                      help="Regenerate all images, or selected comma-separated modules in an existing build")
    mode.add_argument("--host-only", action="store_true",
                      help="Build with existing translated sources; reject stale or incomplete image caches")
    parser.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 2))
    parser.add_argument("--upstream-wgpu", action="store_true",
                        help="use the original checksum-pinned wgpu-hal crate without the Metal patches")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    build = args.build_root.resolve()
    if args.host_only and not (build / "recomp/translate.stamp").is_file():
        parser.error("--host-only needs an existing translation stamp; run a regular build first")
    build.mkdir(parents=True, exist_ok=True)
    with (build / ".fable-build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        kit, python = prepare_toolkit(args.toolkit, build / "toolkit", upstream_wgpu=args.upstream_wgpu)
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PATH"] = str(python.parent) + os.pathsep + env["PATH"]
        common = ["--game-dir", str(ROOT), "--build-root", str(build)]
        install = args.install.expanduser().resolve()
        subprocess.run([python, ROOT / "tools/verify_steam.py", install], env=env, check=True)
        subprocess.run([python, kit / "tools/setup.py", *common, "--install", install],
                       check=True, env=env)
        if args.host_only:
            verify_host_cache(kit, build)
        generation = [] if args.host_only else ["--regenerate", args.regenerate or "all"]
        subprocess.run([python, kit / "tools/build.py", *common, "--target", args.target,
                        *generation, "--no-pcode", "--jobs", str(args.jobs)],
                       check=True, env=env)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
