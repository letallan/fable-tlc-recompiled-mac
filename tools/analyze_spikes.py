#!/usr/bin/env python3
"""Attribute frame intervals to producer and presentation phases, with optional Metal timings."""
import argparse
import bisect
import csv
import json
import re
import statistics
import struct
from collections import defaultdict, Counter
from pathlib import Path
from typing import NamedTuple

from analyze_pacing import distribution, generated, present_windows, require_complete_trace

HEADER = b"FSPIKE01"
LAYOUT = struct.Struct("<8Q")
NS = 1_000_000
GUEST, HANDOFF, SEAL, COMMIT, DRAW, SHADER, READ, SELECT, DRAWABLE, COMPOSE, GPU, GRAPH, SLEEP, READY, PREPARE, WAIT = range(1, 17)
GUEST_PHASE = 18
PHASES = {
    0x00418289: "game_update", 0x0041726D: "package_update", 0x0049DFB0: "world_update",
    0x004A5A40: "world_frame", 0x0051FCC0: "update_things", 0x00B25950: "render_frame",
    0x00B2AB80: "render_layer",
}
BUDGET = 1000 / 120
D3D9_ID = 1 << 63
PIPELINE_LOG = re.compile(
    r"^\[d3d9-compile\] pipeline-end frame=(\d+) recipe=([0-9a-f]{1,16}) "
    r".*?\bms=(\d+(?:\.\d+)?) ok=(?:true|false)\b")


class Event(NamedTuple):
    kind: int
    tid: int
    frame: int
    start: int
    end: int
    a: int
    b: int
    c: int

    @property
    def ms(self):
        return (self.end - self.start) / NS


class Timeline:
    """Index events on a single clock and merge overlapping GPU intervals only once."""
    def __init__(self, events=()):
        self.items = sorted(events, key=lambda e: e.start)
        self.starts = [e.start for e in self.items]

    def during(self, first, last):
        return self.items[bisect.bisect_right(self.starts, first):bisect.bisect_right(self.starts, last)]

    def busy(self, first, last):
        lo = max(0, bisect.bisect_right(self.starts, first) - 1)
        total = 0
        for e in self.items[lo:bisect.bisect_left(self.starts, last)]:
            total += max(0, min(e.end, last) - max(e.start, first))
        return total / NS


def merged(events):
    intervals = []
    for e in sorted(events, key=lambda r: r.start):
        if not e.start or e.end <= e.start:
            continue
        if intervals and intervals[-1].end >= e.start:
            intervals[-1] = intervals[-1]._replace(end=max(intervals[-1].end, e.end))
        else:
            intervals.append(e)
    return Timeline(intervals)


def guest_phases(events):
    """Unions per thread and phase. Related parent/child phases are inclusive."""
    groups = defaultdict(list)
    for event in events:
        if event.frame in PHASES:
            groups[(event.tid, PHASES[event.frame])].append(event)
    return {key: merged(group) for key, group in groups.items()}


def read_events(path, start, end):
    grouped = defaultdict(list)
    if not path.exists():
        return grouped
    with path.open("rb") as stream:
        if stream.read(8) != HEADER:
            raise ValueError("invalid timeline header")
        while data := stream.read(LAYOUT.size * 16384):
            if len(data) % LAYOUT.size:
                raise ValueError("incomplete timeline record")
            for r in LAYOUT.iter_unpack(data):
                ts = r[5] if r[0] == GPU else r[3]
                if start - 1e9 < ts < end + 1e9:
                    grouped[r[0]].append(Event(*r))
    if not all(grouped[tag] for tag in (GUEST, HANDOFF, SELECT, GPU, DRAW, SEAL)):
        raise ValueError("missing timeline channels or wrong time domain")
    return grouped


def presentations(path, start, end):
    require_complete_trace(path.parent)
    frames, ticks = [], []
    with path.open(newline="") as stream:
        for a in csv.DictReader(stream):
            t = float(a["time_s"])
            if a["event"] == "present":
                frames.append(dict(time=t, sealed=round(float(a["sealed_s"]) * 1e9), frame=int(a["frame_id"]),
                                   epoch=a["epoch"], source=a["source"], synthetic=generated(a)))
            if a["event"] == "simulation":
                ticks.append(round(t * 1e9))
    frames.sort(key=lambda f: f["time"])
    unique = []
    longest = 0.0
    synthesized = 0
    for i, a in enumerate(frames):
        if i:
            longest = max(longest, 1000 * (a["time"] - frames[i - 1]["time"]))
        if a["synthetic"]:
            # A midpoint is a physical presentation but has no producer event.
            synthesized += 1
            continue
        key = (a["epoch"], a["frame"], a["source"])
        if not unique or key != unique[-1]["key"]:
            # Keep the largest gap between actual Metal callbacks across the
            # interval, including repeats. A repeat is still a presentation.
            unique.append(dict(a, index=i-synthesized, generated=synthesized,
                               key=key, max_present_gap_ms=longest))
            longest = 0.0
    if not unique or unique[0]["time"] > start or unique[-1]["time"] < end:
        raise ValueError("recording does not cover requested time range")
    return present_windows(unique, start, end), sorted(ticks)


def pipeline_candidates(path):
    """Best-effort matches for plain runs. D3D9 numbers frames locally.

    Unlike the binary trace a log has neither an epoch nor host timestamps.
    A frame match alone is insufficient to attribute a stall. The normal log
    also omits fast compiles, so an absent entry is not a zero duration.
    """
    found = defaultdict(list)
    if path.exists():
        last = -1
        with path.open(errors="replace") as stream:
            for line in stream:
                match = PIPELINE_LOG.match(line)
                if match:
                    frame = int(match[1])
                    if frame < last:  # restarted device or interleaved runs
                        return {}
                    last = frame
                    found[D3D9_ID | frame].append((match[2], float(match[3])))
    return found


def producer_samples(path):
    """Measure the game thread at Present return, independent of Metal callbacks."""
    if not path.exists():
        return None
    expected = ["frame_id", "time_ns", "cpu_ns", "draw_total", "minor_faults",
                "major_faults", "voluntary", "involuntary"]
    samples = {}
    with path.open(newline="") as stream:
        rows = csv.DictReader(stream)
        if rows.fieldnames != expected:
            raise ValueError("unexpected producer header")
        for row in rows:
            if None in row or None in row.values():
                raise ValueError("incomplete producer row")
            sample = {k: int(v) for k, v in row.items()}
            uid = sample["frame_id"]
            if (not D3D9_ID <= uid < 2**64 or uid in samples or sample["time_ns"] <= 0
                    or sample["cpu_ns"] < 0 or not 0 <= sample["draw_total"] < 2**32):
                raise ValueError(f"invalid or repeated producer id {uid}")
            samples[uid] = sample
    if not samples:
        raise ValueError("empty producer trace")
    return samples


def producer_cost(samples, uid, sealed=None):
    """Only compare consecutive produced frames, even if a drawable was skipped."""
    if uid not in samples or uid - 1 not in samples:
        raise ValueError(f"missing production record for {uid} or its predecessor")
    before, after = samples[uid - 1], samples[uid]
    duration = after["time_ns"] - before["time_ns"]
    cpu = after["cpu_ns"] - before["cpu_ns"]
    if (duration <= 0 or cpu < 0 or cpu > duration + NS or
            (sealed is not None and not -NS <= after["time_ns"] - sealed < 1_000 * NS)):
        raise ValueError(f"inconsistent producer times at {uid}")
    result = dict(producer_ms=duration / NS, producer_cpu_ms=cpu / NS,
                  producer_off_cpu_ms=max(0, duration - cpu) / NS,
                  producer_draws=(after["draw_total"] - before["draw_total"]) % (1 << 32))
    for counter in ("minor_faults", "major_faults", "voluntary", "involuntary"):
        if 0 <= before[counter] <= after[counter]:
            result["process_" + counter] = after[counter] - before[counter]
    return result


def analyze(path, *, offset=None, duration=None):
    if offset is None:
        marker = json.loads((path / "window.json").read_text())
        start, duration = marker["start"], marker["duration"]
    else:
        start = offset
    end = start + duration
    frames, ticks = presentations(path / "present.csv", start, end)
    producer = producer_samples(path / "producer.csv")
    events = read_events(path / "spikes.bin", start * 1e9, end * 1e9)
    logged = pipeline_candidates(path / "run.log")
    by_id = {tag: {e.frame: e for e in rows} for tag, rows in events.items() if tag in (GUEST, HANDOFF, SEAL, COMMIT)}
    first = {}
    for tag in (SELECT, PREPARE, DRAWABLE, COMPOSE):
        first[tag] = {}
        for e in events.get(tag, ()):
            first[tag].setdefault(e.frame, e)
    table = {k: Timeline(events.get(k, ())) for k in (DRAW, SHADER, READ, WAIT, SLEEP)}
    commands = [e for e in events.get(GPU, ()) if e.c == 4 and e.start and e.end >= e.start]
    busy = merged(commands)
    phases = guest_phases(events.get(GUEST_PHASE, ()))
    draws = merged(e for e in commands if e.frame == 0)
    # Work belongs to several asynchronous queues. The intervals below are
    # busy time *during* a producer interval, never billed to a specific frame.
    result = []
    for prev, cur in zip(frames, frames[1:]):
        p, q = prev["sealed"], cur["sealed"]
        if not 0 < p < q or prev["epoch"] != cur["epoch"] or cur["source"] != "fable-tlc":
            raise ValueError("unordered or unrelated guest frames in measurement window")
        uid = cur["frame"]
        interval = 1000 * (cur["time"] - prev["time"])
        gap = (q - p) / NS
        row = dict(time_s=cur["time"] - start, frame_id=uid, interval_ms=interval, seal_gap_ms=gap,
                   skipped=uid-prev["frame"]-1, repeats=cur["index"]-prev["index"]-1,
                   generated=cur["generated"]-prev["generated"],
                   max_present_gap_ms=cur["max_present_gap_ms"],
                   sealed_before_prior_present_ms=(prev["time"] * 1e9 - q) / NS,
                   age_ms=(cur["time"] * 1e9 - q) / NS, age_change_ms=interval-gap,
                   ticks=bisect.bisect_right(ticks, q) - bisect.bisect_right(ticks, p))
        result.append(row)
        if producer is not None:
            row.update(producer_cost(producer, uid, q))
        if uid in logged:
            row.update(pipeline_candidate_ms=sum(ms for _, ms in logged[uid]),
                       pipeline_candidate_recipes=",".join(recipe for recipe, _ in logged[uid]))
        if not events:
            continue
        guest, handoff, seal, commit = (by_id[tag].get(uid) for tag in (GUEST, HANDOFF, SEAL, COMMIT))
        if not all((guest, handoff, seal, commit)) or abs(seal.start - q) > NS:
            raise ValueError(f"unmatched producer for frame {uid}")
        for (thread, name), timeline in phases.items():
            if thread == guest.tid:
                row[name + "_ms"] = timeline.busy(p, q)
        row.update(guest_ms=guest.ms, cpu_ms=guest.a / NS, off_cpu_ms=max(0.0, guest.ms-guest.a/NS),
                   vsync_interval=guest.b, refresh=guest.c, handoff_ms=handoff.ms,
                   finish_ms=(handoff.a-handoff.start)/NS, transfer_ms=(handoff.end-handoff.a)/NS,
                   after_seal_ms=commit.ms, device_sleep_ms=(commit.end-commit.a)/NS,
                   gpu_busy_ms=busy.busy(p, q), other_queue_gpu_ms=draws.busy(p, q))
        for tag, key in [(READ, "read_ms"), (SLEEP, "sleep_ms"), (WAIT, "wait_ms")]:
            row[key] = sum(e.ms for e in table[tag].during(p, q) if e.tid == guest.tid)
        for tag in (DRAW, SHADER):
            found = [e for e in table[tag].during(handoff.start, handoff.a) if e.tid == guest.tid]
            if len(found) != 1:
                raise ValueError(f"expected a single D3D9 batch for frame {uid}, channel {tag}")
            e, = found
            if tag == DRAW:
                row.update(draws=e.a, draw_ms=e.b / NS, geometry_ms=e.c / NS)
            else:
                row.update(module_ms=e.a / NS, pipeline_ms=e.b / NS, flush_ms=e.c / NS)
        select, drawable, compose = (first[tag].get(uid) for tag in (SELECT, DRAWABLE, COMPOSE))
        if select and drawable and compose:
            row.update(selection_ms=(select.end-q)/NS, acquire_ms=(drawable.start-select.end)/NS,
                       encode_ms=(compose.start-drawable.start)/NS, submit_ms=compose.ms,
                       display_ms=(cur["time"]*1e9-compose.end)/NS)
    return summarize(result, events, start, end), result


def group(rows):
    if not rows:
        return {"count": 0}
    columns = sorted({k for row in rows for k in row if k.endswith("_ms")})
    data = {k: distribution([row[k] for row in rows if k in row]) for k in columns}
    return dict(count=len(rows), over_20ms=sum(r["interval_ms"] > 20 for r in rows),
                with_repeats=sum(r["repeats"] > 0 for r in rows),
                with_present_gap=sum(r["max_present_gap_ms"] > BUDGET + .5 for r in rows),
                over_20ms_at_present=sum(r["max_present_gap_ms"] > 20 for r in rows),
                sealed_by_previous_present=sum(r["sealed_before_prior_present_ms"] >= 0 for r in rows),
                over_two_refreshes_at_seal=sum(r["seal_gap_ms"] > 2*BUDGET for r in rows),
                adjacent_id=sum(r["skipped"] == 0 for r in rows),
                tick_overlap=sum(r["ticks"] > 0 for r in rows),
                with_pipeline_candidates=sum("pipeline_candidate_ms" in r for r in rows),
                with_shaders=sum(r.get("module_ms", 0) + r.get("pipeline_ms", 0) > 0 for r in rows)
                if "module_ms" in data else None, durations=data)


def summarize(rows, events, start, end):
    adjacent = [r for r in rows if r["skipped"] == 0]
    groups = dict(all=rows, long=[r for r in rows if r["interval_ms"] > 20],
                  missed_refresh=[r for r in rows if r["interval_ms"] > BUDGET + .5],
                  tick=[r for r in adjacent if r["ticks"]], no_tick=[r for r in adjacent if not r["ticks"]])
    diag = {}
    if any("producer_ms" in row for row in rows):
        diag["producer"] = dict(
            measured=len(rows),
            over_budget=sum(r["producer_ms"] > BUDGET for r in rows),
            over_budget_cpu=sum(r["producer_cpu_ms"] > BUDGET for r in rows),
            off_cpu_over_2ms=sum(r["producer_off_cpu_ms"] > 2 for r in rows),
            frames_with_process_pageins=sum(r.get("process_major_faults", 0) > 0 for r in rows),
            resource_counters_known=sum("process_major_faults" in r for r in rows))
    if events:
        graph = [e for e in events.get(GRAPH, ()) if start*1e9 <= e.start < end*1e9]
        gpu = [e for e in events.get(GPU, ()) if start*1e9 <= e.a < end*1e9]
        diag.update(gpu_commands=len(gpu), metal_status=dict(Counter(e.c for e in gpu)),
                    valid_gpu_times=sum(0 < e.start <= e.end for e in gpu),
                    game_refresh=sorted({r["refresh"] for r in rows}),
                    game_interval=sorted({r["vsync_interval"] for r in rows}))
        if graph:
            diag.update(graph_samples=len(graph), graph_new_median=statistics.median(r.a/1000 for r in graph),
                        graph_display_median=statistics.median(r.b/1000 for r in graph),
                        graph_samples_with_red=sum(r.c > 0 for r in graph))
        if events.get(GUEST_PHASE):
            diag["inclusive_guest_calls"] = {}
            for addr, name in PHASES.items():
                complete = [e for e in events[GUEST_PHASE] if e.frame == addr
                            and start*1e9 <= e.start < e.end <= end*1e9]
                if complete:
                    diag["inclusive_guest_calls"][name] = dict(
                        count=len(complete), median_ms=statistics.median(e.ms for e in complete),
                        cpu_median_ms=statistics.median(e.a / NS for e in complete))
    return dict(start=start, duration=end-start, diagnostics=diag,
                groups={k: group(v) for k,v in groups.items()},
                worst=[{k: round(v, 4) if type(v) is float else v for k,v in row.items()}
                       for row in sorted(rows, key=lambda a: -a["interval_ms"])[:12]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    parser.add_argument("--csv", type=Path, help="write all joined frame timings")
    parser.add_argument("--start", type=float, help="absolute monotonic start, default reads window.json")
    parser.add_argument("--duration", type=float, default=120)
    args = parser.parse_args()
    summary, rows = analyze(args.session, offset=args.start, duration=args.duration)
    if args.csv:
        with args.csv.open("w", newline="") as out:
            writer = csv.DictWriter(out, list(dict.fromkeys(k for row in rows for k in row)))
            writer.writeheader()
            writer.writerows(rows)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
