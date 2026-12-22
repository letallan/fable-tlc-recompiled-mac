#!/usr/bin/env python3
"""Measure the game thread between all consecutive Present returns, including frames never displayed."""
import argparse
import bisect
import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path

from analyze_pacing import distribution
from analyze_spikes import producer_samples, producer_cost, presentations


def intervals(samples, ticks, seals, start, end):
    """Use complete intervals only. Start/end, simulation and Present use the same monotonic clock."""
    ids = list(samples)
    times = [samples[k]["time_ns"] for k in ids]
    if (not times or not times[0] <= start < end <= times[-1] or
            any(b <= a for a, b in zip(times, times[1:]))):
        raise ValueError("Producer clock does not cover the window in order")
    first = bisect.bisect_left(times, start)
    last = bisect.bisect_right(times, end)
    if any(ids[i] != ids[i-1] + 1 for i in range(max(first, 1), min(last+1, len(ids)))):
        raise ValueError("Nonconsecutive production records")
    rows = []
    for i in range(first + 1, last):
        key = ids[i]
        count = bisect.bisect_right(ticks, times[i]) - bisect.bisect_right(ticks, times[i-1])
        rows.append(dict(frame=key, ticks=count, **producer_cost(samples, key, seals.get(key))))
    if not rows:
        raise ValueError("No complete producer intervals")
    return rows


def summary(rows, budget):
    if not rows:
        return None
    wall = [r["producer_ms"] for r in rows]
    cpu = [r["producer_cpu_ms"] for r in rows]
    return dict(frames=len(rows), median_draws=statistics.median(r["producer_draws"] for r in rows),
                ticks=sum(r["ticks"] for r in rows), wall=distribution(wall), cpu=distribution(cpu),
                off_cpu=distribution([r["producer_off_cpu_ms"] for r in rows]),
                cpu_over_budget=sum(v > budget for v in cpu),
                wall_over_budget=sum(v > budget for v in wall),
                off_cpu_over_2ms=sum(r["producer_off_cpu_ms"] > 2 for r in rows))


def grouped(rows, hz):
    budget = 1000 / hz
    groups = defaultdict(list)
    for row in rows:
        d = row["producer_draws"]
        load = "light" if d < 1000 else "medium" if d < 1900 else "heavy"
        groups[load + ("_tick" if row["ticks"] else "_no_tick")].append(row)
    result = {k: summary(v, budget) for k, v in sorted(groups.items())}
    result["all"] = summary(rows, budget)
    return result


def matched(left, right, width=50, minimum=12):
    """Weight medians by common frame counts at matching draw load and simulation work."""
    def buckets(rows):
        groups = defaultdict(list)
        for r in rows:
            groups[(r["ticks"], r["producer_draws"] // width)].append(r)
        return groups

    a, b = buckets(left), buckets(right)
    cells = []
    for key in sorted(a.keys() & b.keys()):
        weight = min(len(a[key]), len(b[key]))
        if weight < minimum:
            continue
        medians = {}
        for field in ("producer_cpu_ms", "producer_ms", "producer_draws"):
            medians[field] = [statistics.median(r[field] for r in group) for group in (a[key], b[key])]
        cells.append(dict(ticks=key[0], draw_min=key[1]*width, count=weight, **medians))
    if not cells:
        raise ValueError("No matching frame groups with sufficient samples")

    def aggregate(group):
        count = sum(x["count"] for x in group)
        if count == 0:
            return None
        result = dict(common_frames=count, cells=len(group))
        for field in ("producer_cpu_ms", "producer_ms", "producer_draws"):
            values = [sum(x["count"] * x[field][i] for x in group) / count for i in range(2)]
            change = 100 * (values[1] / values[0] - 1) if values[0] else None
            result[field] = dict(before=values[0], after=values[1], change_percent=change)
        return result

    return dict(bin_width=width, min_frames=minimum, input_frames=[len(left), len(right)],
                overall=aggregate(cells),
                heavy=aggregate([x for x in cells if x["draw_min"] >= 1900]),
                tick=aggregate([x for x in cells if x["ticks"]]),
                no_tick=aggregate([x for x in cells if not x["ticks"]]), cells=cells)


def recording(folder):
    marker = json.loads((folder / "window.json").read_text())
    report = json.loads((folder / "result.json").read_text())
    samples = producer_samples(folder / "producer.csv")
    if not samples or not report["display"].get("producer") or report["host_status"] != 0:
        raise ValueError("Need a completed diagnostic --producer run")
    clock = marker["start"]
    hz = marker["target_hz"]
    with (folder / "present.csv").open(newline="") as stream:
        first = min(float(r["time_s"]) for r in csv.DictReader(stream) if r["event"] == "present")
    if (hz not in (60, 120) or report["target_hz"] != hz or marker["scene"] != report["scene"]
            or abs(first + report["route_start_s"] - clock) > 1e-6
            or report["requested_s"] != marker["duration"]):
        raise ValueError("Capture and report disagree")
    end = clock + marker["duration"]
    frames, ticks = presentations(folder / "present.csv", clock, end)
    if any(f["source"] != "fable-tlc" or f["epoch"] != frames[0]["epoch"] for f in frames):
        raise ValueError("Unrelated sources or display reset in the window")
    seals = {r["frame"]: r["sealed"] for r in frames if clock <= r["time"] < end}
    rows = intervals(samples, ticks, seals, round(clock * 1e9), round(end * 1e9))
    result = dict(sha256=report["sha256"], scene=marker["scene"], target_hz=hz,
                duration=marker["duration"], diagnostic_issues=report["diagnostic_issues"],
                display=report["display"], spikes=report["spikes"], pcf=report["pcf"],
                observed_in_window=sum(r["frame"] in seals for r in rows),
                produced_per_second=1000 * len(rows) / sum(r["producer_ms"] for r in rows),
                groups=grouped(rows, hz))
    return result, rows


def analyze(folder):
    return recording(folder)[0]


def compare(before, after):
    a, left = recording(before)
    b, right = recording(after)
    for key in ("scene", "target_hz", "duration", "display", "spikes", "pcf"):
        if a[key] != b[key]:
            raise ValueError(f"Different {key} in game-thread comparison")
    return dict(before=a["sha256"], after=b["sha256"], **matched(left, right))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    parser.add_argument("--compare", type=Path, help="another capture with the same route and settings")
    args = parser.parse_args()
    print(json.dumps(compare(args.session, args.compare) if args.compare else analyze(args.session), indent=2))
