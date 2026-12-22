#!/usr/bin/env python3
"""Check the pinned translator's actual C call sites against the guarded D3D9 hints."""
import argparse
import json
from pathlib import Path
import re

from generate_method_facts import guarded_sites

TABLE = re.compile(r'const RecompHostMethod recomp_host_methods\[\] = \{\n(.*?)\n\};\n'
                   r'const uint32_t recomp_host_method_count = (\d+);', re.S)
ROW = re.compile(r'\s*\{"([^"]+)", (\d+)u, (rk_host_d3d9_\w+)\},')
CALL = re.compile(rb'recomp_icall_method\(c, .+?, 0x([0-9a-f]{8})u, 0x[0-9a-f]{8}u, '
                  rb'(\d+)u, (\d+)u, (rk_host_d3d9_\w+)\);')


def check(facts, gen):
    validated = guarded_sites(facts, set(facts["inputs"]["observations"]))
    if validated["sites"] != facts["sites"]:
        raise ValueError("Unverified hints in profile")
    methods = {}
    for method in validated["methods"]:
        name = method["interface"] + "::" + method["method"]
        identity = "d3d9.dll!" + name
        if identity != method["identity"]:
            raise ValueError(f"Inconsistent D3D9 name {identity}")
        methods[method["id"]] = (identity, 4 * (method["argc"] + 1), "rk_host_d3d9_" + name.replace("::", "_"))
    sites = {site["s"]: methods[site["m"]] for site in facts["sites"]}
    table = TABLE.search((gen / "call_facts.c").read_text())
    if not table:
        raise ValueError("Missing or unreadable generated method table")
    slots = []
    for line in table[1].splitlines():
        row = ROW.fullmatch(line)
        if not row:
            raise ValueError(f"Unknown method table entry {line}")
        slots.append((row[1], int(row[2]), row[3]))
    if (len(slots) != int(table[2]) or len(set(slots)) != len(slots)
            or set(slots) != set(sites.values())):
        raise ValueError("Generated host methods differ from the D3D9 profile")
    # Several bodies can emit the same call site. Verify every copy.
    seen = set()
    count = 0
    for path in gen.glob("chunk_*.c"):
        chunk = path.read_bytes()
        if b"recomp_icall_method" not in chunk:
            continue
        rows = CALL.findall(chunk)
        if len(rows) != chunk.count(b"recomp_icall_method"):
            raise ValueError(f"Unrecognized dispatch in {path}")
        for address, index, pop, symbol in rows:
            site, slot = address.decode(), int(index)
            if slot >= len(slots) or slots[slot] != sites.get(site) or slots[slot][1:] != (int(pop), symbol.decode()):
                raise ValueError(f"Unexpected slot, stack cleanup or function at {site} in {path}")
            count += 1
            seen.add(site)
    if sites.keys() - seen:
        raise ValueError(f"Missing generated calls at {sorted(sites.keys() - seen)[:10]}")
    return len(slots), len(seen), count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-root", type=Path, required=True)
    parser.add_argument("--facts", type=Path, default=Path(__file__).resolve().parents[1] / "native/d3d9-methods.json")
    args = parser.parse_args()
    slots, sites, calls = check(json.loads(args.facts.read_text()), args.build_root / "recomp/gen")
    print(f"Checked {slots} D3D9 methods, {sites} sites and {calls} emitted calls")
