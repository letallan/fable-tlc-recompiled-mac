#!/usr/bin/env python3
"""Identify expensive guest and host code using in-process samples from a QA probe."""
import argparse
import bisect
import csv
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess

from analyze_spikes import GUEST, HEADER, LAYOUT, presentations
from generate_code_maps import CATALOG_SHA256
from qa_common import sha256

ADDRESS = re.compile(r"(?:raw|body)_([0-9a-fA-F]{8})\b")
SAMPLE = 17


def catalog(path):
    if not path:
        return {}
    if hashlib.sha256(path.read_bytes()).hexdigest() != CATALOG_SHA256:
        raise ValueError("unexpected revision of FableDecomp functions.tsv")
    with path.open(newline="") as stream:
        return {r["address"].lower(): r["name"] for r in csv.DictReader(stream, delimiter="\t")}


def symbols(binary, offsets):
    # There can be millions of cold blocks and branch islands. Keep only
    # those reached by one of the recorded program counters.
    result = {}
    base = None
    pending = iter(sorted(set(offsets) - {0}))
    target = next(pending, None)
    previous = None
    with subprocess.Popen(["/usr/bin/nm", "-n", "-U", binary], text=True, stdout=subprocess.PIPE) as proc:
        for line in proc.stdout:
            m = re.match(r"^([0-9A-Fa-f]+) [tT] (.+)$", line)
            if not m:
                continue
            address, name = int(m[1], 16), m[2].removeprefix("_")
            if name == "_mh_execute_header":
                base = address
            if base is None:
                continue
            offset = address - base
            while target is not None and target < offset:
                if previous:
                    result[previous[0]] = previous[1]
                target = next(pending, None)
            previous = offset, name
    if target is not None and previous:
        result[previous[0]] = previous[1]
    if proc.returncode or not result or base is None:
        raise ValueError("could not locate Mach-O text symbols")
    return {k: re.sub(r"(?:\.cold\.\d+)?\.island\d*$|\.cold\.\d+$", "", v) for k,v in result.items()}


def unpack(record):
    for pair in (record[2], *record[5:]):
        yield pair & 0xffffffff
        yield pair >> 32


def load_samples(path, start, end, *, stalls=None):
    rows = []
    with path.open("rb") as stream:
        if stream.read(8) != HEADER:
            raise ValueError("invalid timeline header")
        while chunk := stream.read(LAYOUT.size * 16384):
            for r in LAYOUT.iter_unpack(chunk):
                if r[0] == SAMPLE and start <= r[3] < end:
                    rows.append((r[3], r[4]-r[3], tuple(unpack(r))))
                if (stalls is not None and r[0] == GUEST and r[3] > 0
                        and r[4] > start and r[3] < end and r[4]-r[3] >= 20_000_000):
                    stalls.append(r)
    if len(rows) < 100:
        raise ValueError("insufficient CPU samples for this measurement")
    return rows


def demangle(names):
    if not names:
        return {}
    data = "\n".join(names) + "\n"
    text = subprocess.run(["/usr/bin/c++filt"], input=data, text=True, capture_output=True, check=True).stdout
    return dict(zip(names, text.splitlines()))


def analyze(folder, names, binary=None, limit=50, focus=()):
    identity = json.loads((folder/"build.json").read_text())
    marker = json.loads((folder/"window.json").read_text())
    binary = binary or Path(identity["binary"])
    if identity["sha256"] != sha256(binary):
        raise ValueError("sampled binary changed, pass the matching --binary")
    start = marker["start"]
    end = start + marker["duration"]
    frames, ticks = presentations(folder/"present.csv", start, end)
    sealed = [f["sealed"] for f in frames]
    if any(b <= a for a,b in zip(sealed, sealed[1:])):
        raise ValueError("out-of-order guest frames")
    # A slow guest can miss the window's last display entirely. Include the
    # boundary samples in stall reports without charging them to earlier frames.
    stalls = []
    begin_ns, end_ns = round(start * 1e9), round(end * 1e9)
    standalone = identity.get("settings", {}).get("display", {}).get("sample_cpu_only", False)
    samples = load_samples(folder/("samples.bin" if standalone else "spikes.bin"),
                           min(sealed[0], begin_ns), max(sealed[-1], end_ns),
                           stalls=stalls)
    offsets = {pc for t,d,row in samples for pc in row}
    table = symbols(binary, offsets)
    keys = sorted(table)
    def symbol(offset):
        i = bisect.bisect_right(keys, offset)-1
        return table[keys[i]] if i >= 0 and offset else "[outside game executable]"
    mapped = {pc: symbol(pc) for pc in offsets}
    display = demangle(sorted({name for name in mapped.values() if name.startswith("_Z")}))
    def label(s):
        m = ADDRESS.search(s)
        if m and m[1] in names:
            return s + " " + names[m[1]]
        return display.get(s, s)[:175]
    pauses = []
    for r in sorted(stalls, key=lambda a: a[3] - a[4]):
        _, _, frame, t0, t1, cpu, _, _ = r
        low, high = max(t0, begin_ns), min(t1, end_ns)
        if low >= high:
            continue
        stacks = Counter(tuple(mapped[pc] for pc in row if pc)
                         for t, _, row in samples if low <= t < high)
        pauses.append(dict(frame_id=frame, start_s=(t0-begin_ns)*1e-9, guest_ms=(t1-t0)*1e-6,
                           cpu_ms=cpu*1e-6, sampled_window_ms=(high-low)*1e-6, samples=sum(stacks.values()),
                           frequent_stacks=[dict(calls=[label(name) for name in stack], samples=n)
                                            for stack, n in stacks.most_common(5)]))
        if len(pauses) == 12:
            break
    samples = [row for row in samples if sealed[0] <= row[0] < sealed[-1]]
    if len(samples) < 100:
        raise ValueError("insufficient CPU samples between measured frames")
    metrics = ("leaf", "stack", "guest", "external_caller")
    stats = {k: {"samples": 0, "frames": 0, **{m: Counter() for m in metrics}}
             for k in ("all", "tick", "no_tick", "long", "short")}
    groups = []
    for a,b in zip(frames, frames[1:]):
        tick = bisect.bisect_right(ticks,b["sealed"]) != bisect.bisect_right(ticks,a["sealed"])
        keys_for_frame = ["all", "tick" if tick else "no_tick", "long" if b["time"]-a["time"] > .02 else "short"]
        for k in keys_for_frame:
            stats[k]["frames"] += 1
        groups.append(keys_for_frame)
    callers = {needle: Counter() for needle in focus}
    for t, _, row in samples:
        stack = [mapped[pc] for pc in row if pc]
        leaf = mapped[row[0]]
        for needle, counter in callers.items():
            for i, symbol_name in enumerate(stack):
                if needle in symbol_name:
                    parent = next((name for name in stack[i+1:] if name != symbol_name),
                                  "[no caller in sample]")
                    counter[parent] += 1
                    break
        guest = next((s for s in stack if ADDRESS.search(s)), "[no guest in sample]")
        for name in groups[bisect.bisect_right(sealed, t)-1]:
            record = stats[name]
            record["samples"] += 1
            record["leaf"][leaf] += 1
            # Only executable offsets are collected. Attribute an external PC
            # to its nearest *observed* caller, keeping missing frames separate.
            if not row[0]:
                record["external_caller"][stack[0] if stack else "[no caller in sample]"] += 1
            record["stack"].update(set(stack))
            record["guest"][guest] += 1
    def top(table, n):
        return [{"function": label(s), "samples": hits, "percent": round(100*hits/n, 2)}
                for s,hits in table.most_common(limit)]
    def excess(metric):
        def rate(which, key):
            return stats[which][metric][key]/max(1,stats[which]["frames"])
        delta = Counter({s: rate("tick",s)-rate("no_tick",s) for s in stats["tick"][metric]})
        return [{"function":label(k), "extra_samples_per_tick":round(v,3)}
                for k,v in delta.most_common(limit) if v > 0]
    extra = {metric: excess(metric) for metric in metrics}
    for g in stats.values():
        for metric in metrics:
            g[metric] = top(g[metric], g["samples"])
    return dict(groups=stats, excess=extra, samples=len(samples), slow_guest_intervals=pauses,
                callers={k: top(v, sum(v.values())) for k, v in callers.items()},
                sample_us_mean=round(sum(d for _,d,_ in samples)/len(samples)/1000,3),
                sample_hz=round(len(samples)/marker["duration"], 2), sha256=identity["sha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--callers", action="append", default=[], metavar="SYMBOL",
                        help="report the next observed frame for raw symbol matches")
    args = parser.parse_args()
    print(json.dumps(analyze(args.session, catalog(args.catalog), args.binary, args.limit,
                             args.callers), indent=2))
