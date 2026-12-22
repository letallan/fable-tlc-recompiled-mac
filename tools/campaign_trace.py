#!/usr/bin/env python3
"""Read-only diagnostic hooks for the supported Steam Fable.exe.

Use RECOMP_TRACE_CALLS="$(python3 tools/campaign_trace.py --spec)"
and RECOMP_TRACE_CALLS_FULL=65535 when launching a host, or pass --campaign
to check_boot.py. Read its log with python3 tools/campaign_trace.py LOG.
Set FABLE_TRACE_HERO=1 to log world position and facing from the original player
lookup. With input-script logging enabled, --motion LOG reports how far the hero
actually moved during each key hold.
"""
import argparse
import math
from pathlib import Path
import re

# The shipping EXE contains other missions with similar inferred class names.
# These routines reference NOVStartHSP/StartOakVale, the pre/post-attack scripts,
# GuildArrivalHSP or the guild melee cutscene in this specific Steam image.
HOOKS = {
    "00500540": "RegionLoad",
    "00dbde40": "OakvaleChildhood",
    "00db0660": "OakvaleGoodDeed",
    "00daea70": "OakvaleBadDeed",
    "00db0600": "OakvaleReturnedTeddy",
    "00dbe3c0": "OakvaleAttack",
    "00dbeb20": "OakvaleAfterAttack",
    "00d3bc60": "GuildTraining",
    "00d55e90": "GuildMelee",
    "004a0780": "ManualSave",
    "004a00e0": "WriteHeroSidecar",
    "0049f4c0": "WriteSavePayload",
    "004a2d70": "ReadHeroSidecar",
    "004a21f0": "ReadSavePayload",
}
STAGES = {
    "OakvaleChildhood": "Childhood quest started in Oakvale",
    "OakvaleGoodDeed": "Childhood quest recorded a good deed",
    "OakvaleBadDeed": "Childhood quest recorded a bad deed",
    "OakvaleReturnedTeddy": "Childhood quest returned the teddy bear to the girl",
    "OakvaleAttack": "Oakvale childhood attack sequence",
    "OakvaleAfterAttack": "Oakvale after the childhood attack",
    "GuildTraining": "Heroes' Guild training quest started",
    "GuildMelee": "Guild melee lesson started",
}
DEFAULT_WORLD = Path(__file__).resolve().parents[1] / "Fable The Lost Chapters/data/Levels/FinalAlbion.wld"
REGION_NAME = re.compile(r'^NewRegion (\d+);\s+RegionName "([^"]+)";', re.M)
RECORD = re.compile(r'^\[trace-call\] (\w+) 0x([\da-f]+) call#(\d+) (entry|return) (.*)$')
PAYLOADS = {"WriteSavePayload": "write", "ReadSavePayload": "read"}
SIDECARS = {
    "WriteHeroSidecar": "Hero .hs save handler",
    # Fable returns success even when an optional sidecar is absent. Only
    # the nested hero-mode serializer proves the payload was actually read.
    "ReadHeroSidecar": "Optional hero .hs lookup",
}
HERO = re.compile(r'^\[hero\] t=[\d.]+ object=([0-9a-f]+) uid=([0-9a-f]+) '
                  r'physics_vtable=[0-9a-f]+ position=\(([^)]+)\) forward=(\S+)$')
KEY = re.compile(r'^\[input-script\] op=7 .* down=([01]) key=(\S+)$')


def spec():
    # The .hs wrappers use both common serializers with this->hero_only set.
    # Only the entry-side value is meaningful; ECX is volatile on return.
    return ",".join(f"{address}:{label}" + ("{ecx+102.b}" if label in PAYLOADS else "")
                    for address, label in HOOKS.items())


def describe(lines, world=DEFAULT_WORLD):
    regions = {}
    if world.is_file():
        names = REGION_NAME.findall(world.read_text(encoding="latin-1"))
        regions = {int(number): name for number, name in names}
    pending = {}
    for number, line in enumerate(lines, start=1):
        m = RECORD.match(line)
        if not m:
            continue
        label, address, serial, event, details = m.groups()
        if HOOKS.get(address) != label:
            continue
        key = address, serial
        if event == "entry":
            if label == "RegionLoad":
                arg = re.search(r'args=\[0x([\da-f]+)', details)
                if arg:
                    region = int(arg[1], 16)
                    destination = f"region {region}"
                    if region in regions:
                        destination += f" ({regions[region]})"
                    pending[key] = "Load " + destination
                    yield number, "Loading " + destination
            elif label in STAGES:
                yield number, STAGES[label]
            elif label == "ManualSave":
                yield number, "Manual save command"
            elif label in PAYLOADS:
                mode = re.search(r'ecx\+102\.b=0x([\da-f]+)', details)
                if mode:
                    pending[key] = ("Hero" if int(mode[1], 16) else "World") + " save payload " + PAYLOADS[label]
            elif label in SIDECARS:
                pending[key] = SIDECARS[label]
        elif key in pending:
            result = re.search(r'eax=0x([\da-f]+)', details)
            operation = pending.pop(key)
            if result:
                outcome = "succeeded" if int(result[1], 16) & 255 else "failed"
                yield number, f"{operation} {outcome}"


def describe_motion(lines):
    """Bracket each logged key hold by real hero samples from a single entity."""
    previous = None
    held = {}
    released = {}
    for number, line in enumerate(lines, start=1):
        key = KEY.match(line)
        if key and previous:
            down, name = key.groups()
            if down == "1":
                held.setdefault(name, previous)
            elif name in held:
                released[name] = held.pop(name)
            continue
        hero = HERO.match(line)
        if not hero:
            continue
        obj, uid, position, facing = hero.groups()
        position = tuple(map(float, position.split(",")))
        for name, (start_obj, start_uid, start, start_facing) in released.items():
            if (start_obj, start_uid) == (obj, uid):
                dx, dy, dz = (b - a for a, b in zip(start, position))
                turn = ""
                if facing.startswith("(") and start_facing.startswith("("):
                    ax, ay, _ = map(float, start_facing[1:-1].split(","))
                    bx, by, _ = map(float, facing[1:-1].split(","))
                    if (ax or ay) and (bx or by):
                        degrees = math.degrees(math.atan2(ax * by - ay * bx, ax * bx + ay * by))
                        turn = f" hero_turn={degrees:+.1f}°"
                yield number, (f"{name}: Δx={dx:+.3f} Δy={dy:+.3f} Δz={dz:+.3f} "
                               f"horizontal={math.hypot(dx, dy):.3f}{turn}")
        released.clear()
        previous = obj, uid, position, facing


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--spec", action="store_true", help="print the RECOMP_TRACE_CALLS value")
    group.add_argument("log", nargs="?", type=Path, help="decode a recorded trace and print source line numbers")
    parser.add_argument("--motion", action="store_true", help="report world-space displacement over logged key holds")
    parser.add_argument("--world", type=Path, default=DEFAULT_WORLD,
                        help="read region names from the installed data/Levels/FinalAlbion.wld")
    args = parser.parse_args()
    if args.spec:
        print(spec())
    else:
        with args.log.open(errors="replace") as stream:
            events = describe_motion(stream) if args.motion else describe(stream, args.world)
            for number, event in events:
                print(f"{number:7}  {event}")


if __name__ == "__main__":
    main()
