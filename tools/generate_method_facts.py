#!/usr/bin/env python3
"""Reproduce the guarded D3D9 dispatch hints from isolated Fable QA runs."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from qa_common import sha256

FABLE = "41dc91090ae853715ac06d2e9fc96e5d545381d197ed55d624c642f34509ac10"


def observation(session):
    build = json.loads((session / "build.json").read_text())
    settings = build["settings"]
    result = json.loads((session / "result.json").read_text())
    trace = session / "observe.tsv"
    if (settings.get("observe_methods") is not True or settings.get("interpreter") != "off"
            or not settings.get("probe_seconds") or int((session / "status.txt").read_text()) != 0
            or result.get("observe_sha256") != sha256(trace)):
        raise ValueError(f"Unverified or incomplete call trace in {session}")
    return trace


def guarded_sites(facts, digests):
    """Keep only validated method calls without stronger effects or target bounds."""
    if (facts["format"] != "recomp-analysis-facts-v2" or facts["executable_sha256"] != FABLE
            or facts["targets"] or facts["effects"] != [{"id": 0, "regs": "unknown", "x87": "unknown"}]
            or set(facts["inputs"]["observations"]) != digests):
        raise ValueError("Unexpected executable, evidence, target bounds or assumed effects")
    methods = {m["id"]: m for m in facts["methods"]}
    if len(methods) != len(facts["methods"]) or any(
            not m["identity"].startswith("d3d9.dll!") or not 1 <= m["argc"] <= 64
            or m["slot"] % 4 for m in methods.values()):
        raise ValueError("Unexpected COM method metadata")
    sites = []
    for row in facts["sites"]:
        if set(row) == {"s", "prefer_guest"} and row["prefer_guest"] is True:
            continue
        if (row.get("k") != "call" or row.get("m") not in methods or row.get("e") != 0
                or "t" in row or not row.get("ev") or row.get("prefer_guest")):
            raise ValueError(f"Non-method site {row.get('s')}")
        sites.append(row)
    if not sites or len({site["s"] for site in sites}) != len(sites):
        raise ValueError("Missing or repeated method hints")
    return dict(facts, sites=sites)


def generate(build, producer, sessions, report):
    cfg = json.loads((build / "recomp/translate-input.json").read_text())
    if cfg["sha256"] != FABLE or sha256(Path(cfg["exe"])) != FABLE:
        raise ValueError("Use the pinned Steam Fable.exe")
    catalog = Path(os.path.relpath(build / "toolkit/kit/dx/metadata", cfg["dir"]))
    cfg["translate"].pop("analysis_facts", None)
    # Even audited COM leaf effects are conservatively unknown. A future
    # target at this address is allowed to be a guest method.
    cfg["analysis"] = dict(
        method_catalog=str(catalog / "com-methods.json"),
        effect_catalog=str(catalog / "method-effects.json"),
        families=["d3d9.dll!*::*"], guest_bounds=False, assert_effect_coverage=True,
        overrides=[dict(family="d3d9.dll!*::*", enabled=True, effect="unknown",
                        evidence=["Only verify the call slot. Do not assume any register or memory effect."])])
    observations = [observation(session) for session in sessions]
    with tempfile.TemporaryDirectory() as root:
        request = Path(root) / "input.json"
        request.write_text(json.dumps(cfg))
        out = Path(root) / "facts.json"
        command = [producer, "--input", request, "--out", out]
        if report:
            command.extend(["--report", report])
        for path in observations:
            command.extend(["--observation", path])
        subprocess.run(command, check=True)
        return guarded_sites(json.loads(out.read_text()), {sha256(p) for p in observations})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-root", type=Path, required=True)
    parser.add_argument("--producer", type=Path, required=True, help="rk-analysis from the pinned toolkit")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="new candidate file, review before adoption")
    parser.add_argument("sessions", nargs="+", type=Path)
    args = parser.parse_args()
    facts = generate(args.build_root.resolve(), args.producer.resolve(), args.sessions, args.report)
    with args.out.open("x") as stream:
        json.dump(facts, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(f"{len(facts['sites'])} checked sites, {len(facts['methods'])} guarded methods")


if __name__ == "__main__":
    main()
