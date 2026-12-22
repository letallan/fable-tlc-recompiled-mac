#!/usr/bin/env python3
"""Measure a named scene from FABLE_PACING_TRACE using Metal presentation timestamps."""
import argparse
import bisect
import csv
import json
import math
import statistics
from pathlib import Path
from campaign_trace import HERO


def distribution(values):
    if not values:
        return None
    samples = sorted(values)
    count = len(samples)
    return {
        "intervals": count,
        "median_ms": round(statistics.median(samples), 3),
        "p95_ms": round(samples[math.ceil(0.95 * count) - 1], 3),
        "p99_ms": round(samples[math.ceil(0.99 * count) - 1], 3),
        "max_ms": round(samples[-1], 3),
    }


def interval_ms(events):
    return [(b["time"] - a["time"]) * 1000 for a, b in zip(events, events[1:])]


def cadence(intervals):
    """Keep one-refresh timing, acceptance and both graph budgets separate."""
    if not intervals:
        return None
    counts = [0] * 4
    other = longest = streak = 0
    for ms in intervals:
        refreshes = round(ms * .12)
        if 1 <= refreshes <= 4 and abs(ms - refreshes * 1000 / 120) <= .5:
            counts[refreshes - 1] += 1
        else:
            other += 1
        # 0.5 ms is only a histogram tolerance. Use the actual, unrounded
        # duration for both graph thresholds and acceptance.
        streak = streak + 1 if ms > 20 else 0
        longest = max(longest, streak)
    return {
        "near_120hz_periods": dict(zip(("one", "two", "three", "four"), counts)),
        "other_intervals": other,
        "intervals_over_10ms": sum(ms > 10 for ms in intervals),
        "intervals_over_18ms": sum(ms > 18 for ms in intervals),
        "intervals_over_20ms": sum(ms > 20 for ms in intervals),
        "consecutive_over_20ms_max": longest,
        "intervals_over_50ms": sum(ms > 50 for ms in intervals),
        "near_8_33ms_percent": round(100 * counts[0] / len(intervals), 4),
    }


def generated(row):
    """Bit 62 is set only for an intermediate attached to a D3D window ID."""
    try:
        return int(row["frame_id"]) >> 62 == 3 and row["source"] == "fable-tlc"
    except (TypeError, ValueError):
        return False


def display_mix(frames, start, end):
    """Use presented times. A midpoint and its real successor share the low bits."""
    inside = [r for r in frames if start <= r["time"] < end]
    duration = end - start
    synthetic = sum(generated(r) for r in inside)
    paired = 0
    for r, successor in zip(frames, frames[1:]):
        if start <= r["time"] < end and generated(r) and not generated(successor):
            paired += (r["epoch"] == successor["epoch"] and
                       str(int(r["frame_id"]) ^ (1 << 62)) == successor["frame_id"])
    return {
        "real_fps": round((len(inside) - synthetic) / duration, 3),
        "generated_fps": round(synthetic / duration, 3),
        "combined_fps": round(len(inside) / duration, 3),
        "generated": synthetic,
        "followed_by_real_partner": paired,
        "combined_cadence": cadence(interval_ms(frames)),
    }


def producer_flow(changes, start, end):
    """Estimate handoffs from the D3D9 sequence, never count them as presentations."""
    # host_present_window_frame increments a distinct high-bit sequence on
    # every seal. Some IDs therefore exist between the frames Metal showed.
    rows = [r for r in changes if start <= r["time"] < end]
    if len(rows) < 2 or not rows[0]["epoch"] or any(
            r["epoch"] != rows[0]["epoch"] or r["source"] != "fable-tlc" for r in rows):
        return None
    try:
        ids = [int(r["frame_id"]) for r in rows]
        times = [float(r.get("sealed_s", "")) for r in rows]
    except (ValueError, TypeError):
        return None
    if (ids[0] < 1 << 63 or ids[-1] >= 1 << 64
            or any(not 0 < t <= r["time"] for r, t in zip(rows, times))
            or any(b <= a for values in (ids, times) for a, b in zip(values, values[1:]))):
        return None
    # A one-second estimate is valid only where both endpoints of the
    # interval are bracketed by observed handoffs. Label it separately.
    seconds = []
    for i in range(math.floor(times[-1] - times[0])):
        a = bisect.bisect_right(times, times[0] + i) - 1
        b = bisect.bisect_right(times, times[0] + i + 1) - 1
        seconds.append(ids[b] - ids[a])
    total = ids[-1] - ids[0]
    return dict(handoff_span_s=round(times[-1]-times[0], 6),
                estimated_handoffs_per_second=round(total/(times[-1]-times[0]), 3),
                unshown_ids=total + 1 - len(ids),
                estimated_handoffs_by_second=seconds)


def frame_latency(frames, start, end):
    """Measure seal-to-first-display latency for frames displayed inside [start, end).

    Sealing timestamps the producer's handoff. The measured span includes queueing and
    presentation. The trace has no timestamps for player input or individual GPU draws.
    """
    seen = set()
    latency = []
    late_seal_intervals = []
    late_age_changes = []
    missing = invalid = valid_pairs = 0
    previous = None
    for row in frames:
        identity = (row["epoch"], row["frame_id"], row["source"])
        if row["source"] != "fable-tlc" or not row["frame_id"] or not row["epoch"]:
            previous = None
            continue
        if identity in seen:
            continue
        seen.add(identity)
        stamp = row["time"]
        if stamp >= end:
            break
        # A trace may start while an already displayed frame is being repeated.
        if row["repeat"] == "1":
            previous = None
            continue
        value = row.get("sealed_s", "")
        try:
            sealed = float(value)
        except (ValueError, TypeError):
            sealed = math.nan
        if not math.isfinite(sealed) or not 0 < sealed <= stamp:
            if stamp >= start:
                if value in ("", None):
                    missing += 1
                else:
                    invalid += 1
            previous = None
            continue
        age_ms = (stamp - sealed) * 1000
        if stamp >= start:
            latency.append(age_ms)
            if (previous and previous[0] == row["epoch"]
                    and previous[1] >= start and previous[2] <= sealed):
                valid_pairs += 1
                # Display interval = producer seal interval + change in seal-to-display latency.
                if (stamp - previous[1]) * 1000 > 18:
                    late_seal_intervals.append((sealed - previous[2]) * 1000)
                    late_age_changes.append(age_ms - previous[3])
        previous = (row["epoch"], stamp, sealed, age_ms)
    return {
        "seal_to_first_present_ms": distribution(latency),
        "measured_frames": len(latency), "missing_seal_frames": missing, "invalid_seal_frames": invalid,
        "comparable_intervals": valid_pairs,
        "late_intervals": len(late_seal_intervals),
        "late_seal_intervals_above_18ms": sum(interval > 18 for interval in late_seal_intervals),
        "late_seal_interval_ms": distribution(late_seal_intervals),
        "late_seal_to_display_change_ms": distribution(late_age_changes),
    }


def present_windows(frames, start, end):
    # Include the display intervals crossing each window edge. A long stall must
    # still count when no callbacks fall inside the measurement window.
    times = [r["time"] for r in frames]
    left = max(0, bisect.bisect_right(times, start) - 1)
    right = min(len(times), bisect.bisect_left(times, end) + 1)
    return frames[left:right]


def simulation(rows):
    if not rows:
        return None
    ticks = [int(r["tick"]) for r in rows]
    rates = {int(r["tick_hz"]) for r in rows}
    continuous = len(rates) == 1 and min(rates) > 0 and min(ticks) >= 0
    deltas = [b - a for a, b in zip(ticks, ticks[1:])]
    wall = rows[-1]["time"] - rows[0]["time"]
    return {
        "processed_packages": len(rows),
        "tick_rates_hz": sorted(rates),
        "nonconsecutive_indices": sum(d != 1 for d in deltas),
        "entry_interval": distribution(interval_ms(rows)),
        "package_thread_cpu": distribution([float(r["work_ms"]) for r in rows if float(r["work_ms"]) >= 0]),
        "simulation_seconds_per_wall_second": (
            round((ticks[-1] - ticks[0]) / next(iter(rates)) / wall, 5)
            if wall > 0 and continuous and all(d > 0 for d in deltas) else None
        ),
    }


def hero_samples(path):
    with path.open(errors="replace") as stream:
        if path.suffix == ".csv":
            for row in csv.DictReader(stream):
                yield float(row["time_s"]), row["object"], None, float(row["x"]), float(row["y"])
        else:
            for line in stream:
                match = HERO.match(line)
                if match:
                    obj, uid, position, _ = match.groups()
                    x, y, _ = map(float, position.split(","))
                    yield float(line.split(" ", 2)[1][2:]), obj, uid, x, y


def hero_motion(path, start, end):
    previous = None
    travel = covered = largest_step = largest_gap = 0.0
    by_segment = [0.0] * math.ceil((end - start) / 15)
    intervals = 0
    for time, obj, uid, x, y in hero_samples(path):
        if previous:
            old_time, old_obj, old_uid, old_x, old_y = previous
            overlap = min(time, end) - max(old_time, start)
            if overlap > 0 and (obj, uid) == (old_obj, old_uid):
                gap = time - old_time
                step = math.hypot(x - old_x, y - old_y)
                travel += step * overlap / gap
                first = max(0, int((old_time - start) // 15))
                last = min(len(by_segment) - 1, int((time - start) // 15))
                for segment in range(first, last + 1):
                    left = max(old_time, start + segment * 15)
                    right = min(time, end, start + (segment + 1) * 15)
                    by_segment[segment] += step * max(0, right - left) / gap
                covered += overlap
                largest_step = max(largest_step, step)
                largest_gap = max(largest_gap, gap)
                intervals += 1
        previous = time, obj, uid, x, y
    return {"sample_intervals": intervals, "covered_s": round(covered, 3),
            "horizontal_path_units": round(travel, 3), "largest_step_units": round(largest_step, 3),
            "largest_sample_gap_s": round(largest_gap, 3),
            "horizontal_path_per_15s": [round(distance, 3) for distance in by_segment]}


def focus_intervals(rows, changes, start, end):
    """Classify a display interval only when the Quartz samples on both sides agree."""
    groups = {name: {"intervals": 0, "above_18ms": 0}
              for name in ("active_samples", "inactive_samples", "mixed_or_unknown")}
    times = [row["time"] for row in rows]
    for previous, current in zip(changes, changes[1:]):
        left, right = previous["time"], current["time"]
        if not start <= left < right <= end:
            continue
        begin = bisect.bisect_right(times, left) - 1
        stop = bisect.bisect_left(times, right)
        name = "mixed_or_unknown"
        if begin >= 0 and stop < len(rows):
            samples = rows[begin:stop + 1]
            uninterrupted = all(b["time"] - a["time"] <= 3 for a, b in zip(samples, samples[1:]))
            if uninterrupted:
                active = {r["active"] for r in samples}
                if active == {"1"}:
                    name = "active_samples"
                elif active == {"0"}:
                    name = "inactive_samples"
        groups[name]["intervals"] += 1
        if (right - left) * 1000 > 18:
            groups[name]["above_18ms"] += 1
    return groups


def window_visibility(path, start, end, changes=()):
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        observed_occlusion = "unobscured" in (reader.fieldnames or [])
        rows = [dict(row, time=float(row["time_s"])) for row in reader]
    if any(not math.isfinite(row["time"]) for row in rows) or any(
        b["time"] <= a["time"] for a, b in zip(rows, rows[1:])
    ):
        raise ValueError("window observations must have increasing finite timestamps")
    samples = present_windows(rows, start, end)
    if not samples:
        return {"samples": 0, "foreground_samples": 0, "fullsize_visible_samples": 0, "covers_window": False,
                "focus": "unknown", "occlusion_observed": observed_occlusion,
                "distinct_intervals_by_sampled_focus": focus_intervals(rows, changes, start, end)}
    foreground = visible = 0
    inactive_offsets = []
    for row in samples:
        full = (row["hidden"] == "0" and int(row["window_id"]) > 0
                and float(row["width_pt"]) * float(row["scale"]) >= 1920
                and float(row["height_pt"]) * float(row["scale"]) >= 1080)
        foreground += full and row["active"] == "1"
        visible += full and row.get("unobscured", row["active"]) == "1"
        if row["active"] != "1":
            inactive_offsets.append(round(row["time"] - start, 3))
    max_gap = max((b["time"] - a["time"] for a, b in zip(samples, samples[1:])), default=0)
    covers = samples[0]["time"] <= start and samples[-1]["time"] >= end and max_gap <= 3
    return {"samples": len(samples), "foreground_samples": foreground, "fullsize_visible_samples": visible,
            "max_sample_gap_s": round(max_gap, 3),
            "covers_window": covers, "occlusion_observed": observed_occlusion,
            "focus": "inactive_observed" if inactive_offsets else ("active_at_all_samples" if covers else "unknown"),
            "inactive_samples": len(inactive_offsets),
            "first_inactive_sample_offset_s": inactive_offsets[0] if inactive_offsets else None,
            "distinct_intervals_by_sampled_focus": focus_intervals(rows, changes, start, end)}


def require_complete_trace(folder):
    log = folder / "run.log"
    if log.is_file():
        with log.open("rb") as stream:
            for line in stream:
                if b"[fable-qa] invalid trace " in line:
                    raise ValueError(f"Trace queue overflow or I/O error in {log}")


def analyze(path, offset, duration, scene, phase, hero_log=None, window_log=None, *, mode="strict",
            target_hz=60, native_mode=False):
    """Report both pacing verdicts; mode selects the primary verdict and CLI exit status."""
    if mode not in {"strict", "diagnostic"}:
        raise ValueError("mode must be strict or diagnostic")
    if target_hz not in (60, 120):
        raise ValueError("target must be 60 or 120 Hz")
    if not math.isfinite(offset) or offset < 0 or not math.isfinite(duration) or duration <= 0:
        raise ValueError("start must be nonnegative and duration must be positive and finite")
    require_complete_trace(path.parent)
    events = []
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        required = set("event time_s frame_id epoch repeat width height vsync gpu "
                       "work_ms tick tick_hz render_w render_h source".split())
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("CSV does not contain the Fable Metal timing fields")
        for r in reader:
            if None in r or None in r.values():
                raise ValueError(f"incomplete record at line {reader.line_num}")
            if r["event"] not in {"present", "undisplayed", "simulation"}:
                raise ValueError(f"unknown timing event at line {reader.line_num}")
            r["time"] = float(r["time_s"])
            if not math.isfinite(r["time"]) or r["time"] <= 0:
                raise ValueError(f"invalid event timestamp at line {reader.line_num}")
            events.append(r)
    events.sort(key=lambda r: r["time"])  # callback delivery can be reordered
    frames = [r for r in events if r["event"] == "present"]
    if len(frames) < 2:
        raise ValueError("fewer than two displayed drawables")
    start = frames[0]["time"] + offset
    end = start + duration
    window = present_windows(frames, start, end)
    inside = [r for r in events if start <= r["time"] <= end]
    updates = [r for r in inside if r["event"] == "simulation"]
    # Also include last unique frame before the requested interval, even if its
    # content was repeatedly displayed all the way through that interval.
    unique = []
    for r in frames:
        if not unique or (r["epoch"], r["frame_id"], r["source"]) != (
            unique[-1]["epoch"], unique[-1]["frame_id"], unique[-1]["source"]
        ):
            unique.append(r)
    combined = present_windows(unique, start, end)
    mix = display_mix(combined, start, end)
    real_frames = [r for r in frames if not generated(r)]
    changes = present_windows([r for r in unique if not generated(r)], start, end)
    raw = interval_ms(window)
    fresh = interval_ms(changes)
    issues = []
    if mix["generated"]:
        issues.append("MetalFX interpolation enabled, synthetic frames excluded from real game FPS")
    if hero_log is None:
        hero_log = next((path.with_name(name) for name in ("motion.csv", "game.log")
                         if path.with_name(name).is_file()), None)
    motion = hero_motion(hero_log, start, end) if hero_log else None
    if not motion and phase == "warm" and scene in {"oakvale", "town", "quay"}:
        issues.append("no hero position trace for the selected walking route")
    if motion and scene in {"oakvale", "town", "quay"}:
        if motion["covered_s"] < duration - 1 or any(not moved for moved in motion["horizontal_path_per_15s"]):
            issues.append("hero motion is missing during part of the selected walking route")
    if window_log is None and path.with_name("window.csv").is_file():
        window_log = path.with_name("window.csv")
    visibility = window_visibility(window_log, start, end, changes) if window_log else None
    if not visibility and phase == "warm":
        issues.append("no physical window visibility trace for the selected interval")
    if visibility and (not visibility["covers_window"] or visibility["fullsize_visible_samples"] != visibility["samples"]):
        issues.append("full-size visible game window not observed throughout the selected interval")
    if duration < 120 or frames[-1]["time"] < end or not changes or changes[-1]["time"] < end:
        issues.append("capture must cover the selected 120 s movement window including its final interval")
    if phase != "warm" or scene == "probe":
        issues.append("capture is a probe, loading, or first-use shader run")
    if not window or any(r["source"] != "fable-tlc" for r in window):
        issues.append("window contains frames without a Fable game frame identity")
    if any(r["gpu"] != "Apple M1 Max" or r["vsync"] != "1" for r in window):
        issues.append("M1 Max and a display-synced Metal layer must be observed throughout the window")
    sizes = {tuple(int(r[key]) for key in ("width", "height", "render_w", "render_h")) for r in window}
    if native_mode:
        if (len(sizes) != 1 or any(w < 1920 or h < 1200 or (rw, rh) != (1920, 1200)
                                  for w, h, rw, rh in sizes)):
            issues.append("expected 1920x1200 gameplay and a fixed, full-size Metal drawable")
    elif sizes != {(1920, 1080, 1920, 1080)}:
        issues.append("drawable and guest resolution must both be 1920x1080")
    if len({r["epoch"] for r in window}) > 1:
        issues.append("display mode or presenter epoch changed")
    if any(i <= 0 for i in raw) or not fresh:
        issues.append("ambiguous physical presentation timestamps or insufficient distinct frames")
    if not updates:
        issues.append("no original simulation packages in the selected window")
    else:
        edge_gap = max(updates[0]["time"] - start, end - updates[-1]["time"])
        # A capture shorter than the interval between ticks at either edge can
        # give a plausible ratio while the game was paused for most of the run.
        rates = [int(r["tick_hz"]) for r in updates]
        if min(rates) <= 0 or edge_gap > 2.0 / max(1, min(rates)):
            issues.append("simulation packages do not span the measurement window")
    within = sum(i <= 18.0 for i in fresh)
    raw_within = sum(i <= 18.0 for i in raw)
    # Check integer counts before formatting. Both clocks must meet the criterion:
    # repainting one unchanged guest image every vblank cannot establish 60 fps.
    legacy = bool(fresh and raw and 100 * within >= 99 * len(fresh) and 100 * raw_within >= 99 * len(raw))
    fps = sum(start <= r["time"] < end for r in changes) / duration
    physical = cadence(raw)
    distinct = cadence(fresh)
    # A two-refresh cadence at 120 Hz passes the historical 18 ms test.
    # Measure one-vblank delivery on both clocks before rounding results.
    smooth_120 = bool(distinct and physical and fps >= 119 and
                      100 * distinct["near_120hz_periods"]["one"] >= 99 * len(fresh) and
                      100 * physical["near_120hz_periods"]["one"] >= 99 * len(raw))
    passed = legacy if target_hz == 60 else smooth_120
    strict_issues = issues.copy()
    if visibility and visibility["focus"] != "active_at_all_samples":
        strict_issues.append("active game window not observed at every sample bracketing the interval")
    if visibility and not visibility["occlusion_observed"]:
        strict_issues.append("window occlusion was not recorded independently of activation")
    threshold = "pass" if passed else "fail"
    diagnostic_pacing = "inconclusive" if issues else threshold
    strict_pacing = "inconclusive" if strict_issues else threshold
    return {
        "scene": scene, "phase": phase, "offset_s": offset, "requested_s": duration,
        "display_trace_duration_s": round(frames[-1]["time"] - frames[0]["time"], 3),
        "mode": mode, "pacing": strict_pacing if mode == "strict" else diagnostic_pacing,
        "issues": strict_issues if mode == "strict" else issues,
        "strict_pacing": strict_pacing, "diagnostic_pacing": diagnostic_pacing,
        "strict_issues": strict_issues, "diagnostic_issues": issues,
        "frame_latency": frame_latency(real_frames, start, end),
        "display_mix": mix,
        "producer_flow": producer_flow(changes, start, end),
        "metal_present_intervals": distribution(raw),
        "distinct_game_frame_intervals": distribution(fresh),
        "target_hz": target_hz, "drawable_and_render_sizes": sorted(sizes),
        "legacy_interval_threshold_met": legacy, "one_refresh_threshold_met": smooth_120,
        "metal_cadence": physical, "distinct_cadence": distinct,
        "distinct_frames_per_second": round(fps, 3),
        "metal_intervals_at_most_18ms_percent": round(100 * raw_within / len(raw), 4) if raw else None,
        "distinct_intervals_at_most_18ms_percent": round(100 * within / len(fresh), 4) if fresh else None,
        "undisplayed_drawables": sum(r["event"] == "undisplayed" for r in inside),
        "presenter_marked_repeats": sum(r["repeat"] == "1" for r in window),
        "simulation": simulation(updates),
        "window_visibility": visibility,
        **({"hero_motion": motion} if motion else {}),
        "behavior": "compare combat, animation and script durations with the original game",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--scene", choices=["oakvale", "town", "quay", "combat", "probe"], required=True)
    parser.add_argument("--phase", choices=["warm", "load", "shader-first-use"], required=True)
    parser.add_argument("--start", type=float, default=0, help="seconds from the first displayed drawable")
    parser.add_argument("--duration", type=float, default=120, help="measurement window in seconds")
    parser.add_argument("--hero-log", type=Path, help="game log recorded with --track-movement")
    parser.add_argument("--window-log", type=Path, help="Quartz observations (defaults to adjacent window.csv)")
    parser.add_argument("--target-hz", type=int, choices=[60, 120], default=120,
                        help="use 60 only to re-evaluate historical captures")
    parser.add_argument("--native-mode", action="store_true", help="1920x1200 guest, fullscreen Metal drawable")
    parser.add_argument("--mode", choices=["strict", "diagnostic"], default="strict",
                        help="strict requires an active and unobscured window; diagnostic reproduces earlier pacing criteria")
    args = parser.parse_args()
    if not math.isfinite(args.start) or args.start < 0 or not math.isfinite(args.duration) or args.duration <= 0:
        parser.error("start must be nonnegative and duration must be positive and finite")
    try:
        report = analyze(args.trace, args.start, args.duration, args.scene, args.phase, args.hero_log, args.window_log,
                         mode=args.mode, target_hz=args.target_hz, native_mode=args.native_mode)
    except (OSError, ValueError, OverflowError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(report, indent=2))
    raise SystemExit({"pass": 0, "fail": 1, "inconclusive": 2}[report["pacing"]])
