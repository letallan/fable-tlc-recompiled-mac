"""Prepare the port's Metal library for the developer build or installer package."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
RUST_VERSION = "1.99.1"
ARCHIVE = Path("d3d8/libd3d8_wgpu.a")
COMPOSITOR = Path("compositor/librecomp_compositor.a")
BRIDGE = Path("d3d8/d3d_bridge.h")
BUILD_POLICY = b":presenter-ffi-v5-cxx-header"


def graphics_target():
    """Partition both Cargo and packaged archives when Apple's native tools change."""
    def version(*args):
        output = subprocess.check_output(["/usr/bin/xcrun", "--sdk", "macosx", *args], text=True)
        # Clang's full report includes the absolute developer directory.
        return output.strip().splitlines()[0]

    identity = (RUST_VERSION, os.uname().machine, version("--show-sdk-version"),
                version("--show-sdk-build-version"), version("clang", "--version"))
    key = hashlib.sha256("\0".join(identity).encode()).hexdigest()[:24]
    return ROOT / "build/rust-graphics" / ("macos-" + key)


def rust_environment(minimum):
    env = os.environ.copy()
    local = ROOT / "build/rust"
    if (local / "cargo/bin/rustc").is_file():
        env.update(CARGO_HOME=str(local / "cargo"), RUSTUP_HOME=str(local / "rustup"),
                   PATH=str(local / "cargo/bin") + os.pathsep + env["PATH"])
    env.update(RUSTUP_TOOLCHAIN=RUST_VERSION, MACOSX_DEPLOYMENT_TARGET=minimum)
    # Rust embeds panic and location strings even without debug information.
    # Remap crate sources as well as native C/C++ dependencies. Use Cargo's
    # argument separator for paths containing whitespace.
    flags = []
    native = []
    # rustc applies the last matching prefix. A project-local Cargo cache
    # must look the same as a cache outside a downloaded source tree.
    remaps = [(Path.home().resolve(), "/build/home"), (ROOT.resolve(), "/build/fable"),
              (Path(env.get("CARGO_HOME", Path.home()/".cargo")).resolve(), "/build/cargo"),
              (Path(env.get("RUSTUP_HOME", Path.home()/".rustup")).resolve(), "/build/rustup")]
    for path, replacement in sorted(remaps, key=lambda entry: len(entry[0].parts)):
        prefix = f"{path}={replacement}"
        flags.append("--remap-path-prefix=" + prefix)
        native += ["-ffile-prefix-map=" + prefix, "-fdebug-prefix-map=" + prefix]
    env["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(flags)
    env["CARGO_PROFILE_RELEASE_DEBUG"] = "0"
    # cc-rs otherwise splits the quoted remap arguments at whitespace,
    # including inside the default "Fable TLC Recompiler/Source" folder.
    env["CC_SHELL_ESCAPED_FLAGS"] = "1"
    for key in ("CFLAGS", "CXXFLAGS"):
        env[key] = (env.get(key, "") + " " + shlex.join(native)).strip()
    if not shutil.which("rustc", path=env["PATH"]):
        raise ValueError(f"Building the installer requires the Rust {RUST_VERSION} toolchain.")
    version = subprocess.check_output(["rustc", "--version"], env=env, text=True).split()
    if version[1] != RUST_VERSION:
        raise ValueError(f"Expected rustc {RUST_VERSION}, found {version[1]}")
    return env


def prepare_metal_hal(source, env):
    """Apply the Metal patch to the exact wgpu-hal crate recorded in Cargo.lock."""
    lock = source / "Cargo.lock"
    lock_text = lock.read_text()
    packages = tomllib.loads(lock_text)["package"]
    crate, = (p for p in packages if p["name"] == "wgpu-hal")
    if crate["version"] != "30.0.1" or crate["source"] != "registry+https://github.com/rust-lang/crates.io-index":
        raise ValueError(f"Unexpected wgpu-hal in the graphics lockfile: {crate['version']}")
    basename = f"wgpu-hal-{crate['version']}"
    registry = Path(env.get("CARGO_HOME", Path.home() / ".cargo")) / "registry/cache"
    def cached_archive():
        for path in registry.glob("*/" + basename + ".crate"):
            if hashlib.sha256(path.read_bytes()).hexdigest() == crate["checksum"]:
                return path
        return None

    archive = cached_archive()
    if archive is None:
        subprocess.run(["cargo", "fetch", "--locked", "--target", "aarch64-apple-darwin",
                        "--manifest-path", source / "d3d8-wgpu/Cargo.toml"], env=env, check=True)
        archive = cached_archive()
    if archive is None:
        raise ValueError(f"The checksum-pinned {basename}.crate is missing from {registry}")
    with tempfile.TemporaryDirectory(dir=source.parent) as temp:
        subprocess.run(["/usr/bin/tar", "-xzf", archive, "-C", temp], check=True)
        extracted = Path(temp) / basename
        subprocess.run(["/usr/bin/patch", "-p1", "-i", source / "wgpu-hal-metal.patch"],
                       cwd=extracted, check=True)
        # Cargo's crate IDs include absolute paths for dependencies outside
        # the workspace. Stage the patched crate under the workspace root.
        vendor = source / "wgpu-hal"
        vendor.mkdir(exist_ok=True)
        subprocess.run(["/usr/bin/rsync", "-rclp", "--delete", str(extracted) + "/", str(vendor) + "/"],
                       check=True)
    with (source / "Cargo.toml").open("a") as manifest:
        manifest.write('\n[patch.crates-io]\nwgpu-hal = { path = "wgpu-hal" }\n')
    # Cargo omits the registry origin and checksum for a path dependency.
    original = f'name = "wgpu-hal"\nversion = "{crate["version"]}"\n'
    origin = f'source = "{crate["source"]}"\nchecksum = "{crate["checksum"]}"\n'
    if lock_text.count(original + origin) != 1:
        raise ValueError("Cannot locate the unique wgpu-hal registry entry in Cargo.lock")
    lock.write_text(lock_text.replace(original + origin, original))


def verify_upstream(source):
    """Reject path overrides and changed versions in the standalone comparison build."""
    manifest = tomllib.loads((source / "Cargo.toml").read_text())
    if manifest.get("patch") or manifest.get("replace"):
        raise ValueError("Unexpected patch or replacement in the wgpu comparison workspace")
    packages = tomllib.loads((source / "Cargo.lock").read_text())["package"]
    expected = {
        "wgpu": "527ccdf43dd5b2e8676eed9984ce00e2bbb0a1b85b70c1969dcb6cd2eb55ab9e",
        "wgpu-core": "14c018fce9b6270aa203c2fdd56f3cce996713534bd757e4ea58c8560b121f14",
        "wgpu-hal": "b6b7fb58561a792bc237628ba0792e332de418fefe145f13b5ed8201e6d52f58",
    }
    for name, checksum in expected.items():
        items = [item for item in packages if item["name"] == name]
        if (len(items) != 1 or items[0]["version"] != "30.0.1" or items[0].get("checksum") != checksum
                or items[0].get("source") != "registry+https://github.com/rust-lang/crates.io-index"):
            raise ValueError(f"Expected upstream {name} 30.0.1")


def build_dependencies(kit, original, *, upstream_wgpu=False):
    graphics = kit / "graphics"
    manifest_path = original / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    fingerprint = hashlib.sha256(manifest_path.read_bytes() + RUST_VERSION.encode() + BUILD_POLICY)
    # A new archive key alone still lets cc-rs reuse C++ objects with the old SDK.
    target = graphics_target()
    fingerprint.update(target.name.encode())
    if upstream_wgpu:
        if (graphics / "wgpu-hal-metal.patch").exists():
            raise ValueError("Upstream wgpu must use the unmodified registry source")
        fingerprint.update(b"wgpu-hal:registry")
    sources = {}
    for path in sorted(graphics.rglob("*")):
        if path.is_file() and path.suffix not in (".orig", ".rej"):
            name = path.relative_to(kit).as_posix()
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            sources[name] = digest
            fingerprint.update(name.encode() + b"\0" + digest.encode())
    cache = ROOT / "build/renderer-source"
    cache.mkdir(parents=True, exist_ok=True)
    dependencies = cache / fingerprint.hexdigest()
    with (cache / ".build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if all((dependencies / path).is_file() for path in ("manifest.json", ARCHIVE, COMPOSITOR)):
            return dependencies
        env = rust_environment(manifest["macosMinimum"])
        env["CARGO_TARGET_DIR"] = str(target)
        source = cache / "graphics"
        source.mkdir(exist_ok=True)
        subprocess.run(["/usr/bin/rsync", "-rclp", "--delete", "--exclude=*.orig",
                        str(graphics) + "/", str(source) + "/"], check=True)
        if upstream_wgpu:
            verify_upstream(source)
        else:
            prepare_metal_hal(source, env)
        subprocess.run(["cargo", "build", "--release", "--lib", "--locked", "--jobs", "5",
                        "--manifest-path", source / "d3d8-wgpu/Cargo.toml"], env=env, check=True)
        # d3d8-wgpu enables the compositor's GPU feature with default features
        # disabled. The host links the presenter FFI from a separate staticlib.
        # Build it independently so a change to turn.rs or presenter.h cannot
        # silently leave the host using the prebuilt mailbox implementation.
        subprocess.run(["cargo", "build", "--release", "--lib", "--locked", "--jobs", "5",
                        "--manifest-path", source / "compositor/Cargo.toml"], env=env, check=True)
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            staged = Path(temp) / "dependencies"
            subprocess.run(["/bin/cp", "-cR", original, staged], check=True)
            # Package the interface emitted by cxx-build alongside its static library.
            # The stock toolkit header can be stale when a bridge signature changes.
            cargo = Path(env["CARGO_TARGET_DIR"])
            for path, archive in (
                (ARCHIVE, cargo / "release" / ARCHIVE.name),
                (COMPOSITOR, cargo / "release" / COMPOSITOR.name),
                (BRIDGE, cargo / "cxxbridge/d3d8-wgpu/src/bridge.rs.h"),
            ):
                shutil.copyfile(archive, staged / path)
                digest = hashlib.sha256(archive.read_bytes()).hexdigest()
                for entry in ("files", "graphicsFiles"):
                    manifest[entry][path.as_posix()] = digest
            manifest["sourceFiles"].update(sources)
            (staged / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            staged.rename(dependencies)
    return dependencies
