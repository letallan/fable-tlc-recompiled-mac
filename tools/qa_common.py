"""Shared identity and isolation rules for installed Fable TLC tests."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INSTALL = ROOT / "build/Fable Current/fable-tlc"
GAME = Path("Fable TLC.app/Contents/MacOS/Fable TLC")


def resolve_install(path=DEFAULT_INSTALL, *, app=None):
    """Validate the installation. Use its binary unless explicitly testing a development app."""
    root = Path(path).expanduser().resolve(strict=True)
    data = json.loads((root / ".recomp-toolkit/installation.json").read_text())
    if data.get("gameId") != "fable-tlc" or data.get("launchPaths", {}).get("game") != str(GAME):
        raise ValueError(f"Not a Fable TLC installation: {root}")
    binary = (root / GAME).resolve(strict=True)
    if binary != root / GAME or not binary.is_file():
        raise ValueError(f"Unexpected game executable: {binary}")
    if not (root / "Game Data/Fable.exe").is_file():
        raise ValueError(f"Missing original game in {root}")
    if app is not None:
        binary = (Path(app).expanduser() / "Contents/MacOS/Fable TLC").resolve(strict=True)
        if not binary.is_file():
            raise ValueError(f"Invalid development executable: {binary}")
    return binary


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def clean_env():
    """Keep automatic game runs quiet without touching a profile or the system mixer."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("FABLE_", "RECOMP_"))}
    env["FABLE_QA_QUIET"] = "1"
    return env


def record_build(folder, binary, expected=None, **settings):
    digest = sha256(binary)
    if expected and digest != expected:
        raise ValueError(f"Wrong executable, expected {expected}, found {digest}")
    record = dict(binary=str(binary), sha256=digest, settings=settings,
                  macOS=subprocess.check_output(["/usr/bin/sw_vers", "-productVersion"], text=True).strip())
    (folder / "build.txt").write_text(f"{binary}\n{digest}\n")
    (folder / "build.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def ensure_idle():
    result = subprocess.run(["/usr/bin/pgrep", "-x", "Fable TLC"], capture_output=True)
    if result.returncode == 0:
        raise RuntimeError("Another Fable TLC instance is running. It was left untouched.")
    if result.returncode != 1:
        raise RuntimeError("Cannot check for an active game: " + result.stderr.decode(errors="replace"))
