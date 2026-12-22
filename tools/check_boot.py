#!/usr/bin/env python3
"""Trace native Fable startup in an isolated profile, using a headless host or an installed app."""
import argparse
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

import campaign_trace
from qa_common import resolve_install, clean_env, record_build, sha256

ROOT = Path(__file__).resolve().parents[1]
ROUTINES = {
    "00401067": "CRT", "00403480": "WinMain", "00402510": "GFMain",
    "00401fe0": "EULA", "004017b0": "GFConfigDetection",
}
DIAGNOSTIC = re.compile(r"unsupported import|fatal:|no block entry|unknown target|unimplemented|MessageBoxA:|ExitProcess\(")


def finalize_capture(path):
    """Make PCM flushed before a guest abort readable by standard WAV players."""
    with path.open("r+b") as f:
        header = f.read(44)
        if (len(header) != 44 or header[:4] != b"RIFF" or header[8:16] != b"WAVEfmt "
                or header[16:36] != struct.pack("<IHHIIHH", 16, 1, 2, 48000, 192000, 4, 16)
                or header[36:40] != b"data"):
            return
        data_size = os.fstat(f.fileno()).st_size - 44
        if data_size <= 0 or data_size > 0xffffffff - 36 or data_size % 4:
            return
        if struct.unpack_from("<I", header, 4)[0] == 36 and header[40:44] == bytes(4):
            f.seek(4)
            f.write(struct.pack("<I", data_size + 36))
            f.seek(40)
            f.write(struct.pack("<I", data_size))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--host", type=Path, help="path to a headless host built for Fable")
    mode.add_argument("--installed", type=Path, help="launch the native game from the installation manifest")
    parser.add_argument("--app", type=Path, help="test a development app with --installed game data")
    parser.add_argument("--expected-sha", help="refuse to run a different native binary")
    parser.add_argument("--install", type=Path, default=ROOT / "Fable The Lost Chapters")
    parser.add_argument("--output", type=Path, default=ROOT / "build/boot-check")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--registry", type=Path, help="Registry of an existing test profile")
    parser.add_argument("--profile-from", type=Path, help="copy an existing profile into a new test output directory")
    parser.add_argument("--capture-every", type=int, default=0,
                        help="Save every Nth guest frame as a PPM (0 disables capture)")
    parser.add_argument("--1080p", dest="measure_1080p", action="store_true",
                        help="request a 1920x1080 guest surface for coordinate-based input scripts")
    parser.add_argument("--audio", action="store_true", help="Save the stereo mix to mix.wav")
    parser.add_argument("--shadow-view", choices=["mask", "unshadowed", "pcf"],
                        help="Opt-in PALSKIN receiver diagnostic or four-tap shadow filtering")
    parser.add_argument("--shadow-size", type=int, choices=[2048])
    parser.add_argument("--trace-shadow-detail", action="store_true",
                        help="log ShadowDetail and bound D3D9 render-target sampler states")
    parser.add_argument("--campaign", action="store_true", help="trace campaign, Hero/World saves and loads")
    parser.add_argument("--input-script", type=Path, help="Timed keyboard or mouse events")
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error("--seconds must be positive")
    if args.capture_every < 0:
        parser.error("--capture-every must be nonnegative")
    if args.app and not args.installed:
        parser.error("--app requires --installed")
    if args.installed:
        host = resolve_install(args.installed, app=args.app)
    else:
        host = (args.host or ROOT / "build/recomp/recomp_headless").resolve(strict=True)
    arch = subprocess.check_output(["/usr/bin/lipo", "-archs", host], text=True).split()
    if "arm64" not in arch:
        parser.error("The native executable must include arm64")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    profile = out / "profile"
    frames = out / "frames"
    record_build(out, host, args.expected_sha, seconds=args.seconds, installed=bool(args.installed and not args.app),
                 campaign=args.campaign, shadow_detail=args.trace_shadow_detail, force_1080p=args.measure_1080p, audio=args.audio,
                 input_sha256=sha256(args.input_script) if args.input_script else None,
                 capture_every=args.capture_every, shadow_view=args.shadow_view, shadow_size=args.shadow_size,
                 interpreter="off")
    if args.profile_from:
        if profile.exists():
            parser.error("Use a new --output directory when copying a test profile")
        shutil.copytree(args.profile_from.resolve(strict=True), profile,
                        ignore=shutil.ignore_patterns("session.lock", "game-path.txt"))
    for folder in (profile, frames):
        folder.mkdir(exist_ok=True)
    registry = args.registry.resolve(strict=True) if args.registry else profile / "registry.json"
    env = dict(os.environ)
    if args.installed:
        env = clean_env()
    env.update(RECOMP_PROFILE_DIR=str(profile),
               RECOMP_REGISTRY=str(registry), RECOMP_INTERP="off", RECOMP_LOG="1",
               RECOMP_MAX_SECONDS=str(args.seconds), RECOMP_FRAMES=str(frames),
               RECOMP_MAX_FRAMES="0", RECOMP_FRAME_EVERY=str(args.capture_every), RECOMP_TRACE_CALLS_FULL="1",
               RECOMP_TRACE_CALLS=",".join(f"{r}:{label}" for r, label in ROUTINES.items()))
    if args.installed:
        env["RECOMP_TRACE_FILES"] = "1"
        if args.capture_every:
            env.update(RECOMP_HOST_DUMP_DIR=str(frames), RECOMP_HOST_DUMP_EVERY=str(args.capture_every))
    else:
        env["RECOMP_EXE"] = str((args.install / "Fable.exe").resolve(strict=True))
    if args.measure_1080p:
        env["FABLE_MEASURE_1080P"] = "1"
    if args.campaign:
        env["RECOMP_TRACE_CALLS"] += "," + campaign_trace.spec()
        env["RECOMP_TRACE_CALLS_FULL"] = "65535"
        env["FABLE_TRACE_HERO"] = "1"
    if args.shadow_view:
        env["FABLE_SHADOW_MODE"] = args.shadow_view
    if args.shadow_size:
        env["FABLE_SHADOW_SIZE"] = str(args.shadow_size)
    if args.trace_shadow_detail:
        # ShadowDetail string 0x0122e398; the original config object passes
        # its field at +0x40 as the second argument at both call sites.
        env["RECOMP_TRACE_CALLS"] += ",00410620:GraphicsField{arg0,arg1,arg2}"
        env["FABLE_TRACE_SHADOWS"] = "1"
        if not args.campaign:
            env["RECOMP_TRACE_CALLS_FULL"] = "512"
    if args.input_script is not None:
        env["RECOMP_INPUT_SCRIPT"] = str(args.input_script.resolve(strict=True))
    if args.audio:
        env["RECOMP_HOST_AUDIO_CAPTURE"] = str(out / "mix.wav")
    log = out / "boot.log"
    command = ["/usr/bin/arch", "-arm64", host]
    if args.app:
        exe = (args.installed / "Game Data/Fable.exe").resolve(strict=True)
        env.update(RECOMP_EXE=str(exe), RECOMP_GAME_DIR=str(exe.parent))
        command.extend(["--exe", exe])
    with log.open("wb") as stream:
        try:
            status = subprocess.run(command, env=env, cwd="/" if args.installed else out, stdout=stream,
                                    stderr=subprocess.STDOUT, timeout=args.seconds + 20).returncode
        except subprocess.TimeoutExpired:
            status = 124
    print(f"ARM64 host exit {status}. Full log: {log}")
    lines = log.read_text(errors="replace").splitlines()
    if args.audio and any(str(out / "mix.wav") in line and "audio capture:" in line for line in lines):
        finalize_capture(out / "mix.wav")
    for line in lines:
        if "call#1 entry" in line or DIAGNOSTIC.search(line) or line.startswith("presented frames:"):
            print(line)
    if args.campaign:
        for number, event in campaign_trace.describe(lines):
            print(f"{number:7}  {event}")
    return status if status >= 0 else 128 - status


if __name__ == "__main__":
    sys.exit(main())
