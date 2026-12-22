import csv
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analyze_pacing import analyze, cadence, focus_intervals, frame_latency, producer_flow, window_visibility


TRACE_FIELDS = ("event time_s frame_id epoch repeat sealed_s width height vsync gpu "
                "work_ms tick tick_hz render_w render_h source").split()
WINDOW_FIELDS = "time_s window_id active hidden width_pt height_pt scale unobscured".split()


def frame(stamp, uid, sealed, epoch="1", repeat="0", source="fable-tlc"):
    return {"time": stamp, "frame_id": str(uid), "epoch": epoch, "repeat": repeat,
            "sealed_s": sealed, "source": source}


class LatencyTests(unittest.TestCase):
    def test_estimated_producer_flow_includes_unshown_ids(self):
        first = 1 << 63
        rows = [frame(t+.04, first+i, t) for t, i in [(5, 0), (5.5, 1), (6, 3), (6.25, 4), (7, 5)]]
        result = producer_flow(rows, 5, 8)
        self.assertEqual(result["unshown_ids"], 1)
        self.assertEqual(result["estimated_handoffs_per_second"], 2.5)
        self.assertEqual(result["estimated_handoffs_by_second"], [3, 2])
        self.assertEqual(producer_flow(rows, 6, 8)["unshown_ids"], 0)
        for update in (dict(frame_id="4"), dict(frame_id=str(first+3)), dict(epoch="2"),
                       dict(source="unknown"), dict(sealed_s="nan"), dict(sealed_s="5"),
                       dict(sealed_s=None), dict(sealed_s="5.6")):
            with self.subTest(update=update):
                self.assertIsNone(producer_flow([rows[0], dict(rows[1], **update), *rows[2:]], 5, 8))

    def test_graph_threshold_and_refresh_periods(self):
        self.assertIsNone(cadence([]))
        report = cadence([8.33333, 16.7, 18, 19, 20, 20.001, 25.1, 33.333, 8.3, 54])
        self.assertEqual(list(report["near_120hz_periods"].values()), [2, 1, 1, 1])
        self.assertEqual(report["other_intervals"], 5)
        self.assertEqual(report["intervals_over_10ms"], 8)
        self.assertEqual(cadence([10, 10.001])["intervals_over_10ms"], 1)
        self.assertEqual(report["intervals_over_18ms"], 6)
        self.assertEqual(report["intervals_over_20ms"], 4)
        self.assertEqual(report["consecutive_over_20ms_max"], 3)
        self.assertEqual(report["near_8_33ms_percent"], 20)
        self.assertEqual(report["intervals_over_50ms"], 1)

    def test_first_physical_display_and_producer_gap(self):
        frames = [frame(1, 1, .99), frame(1.012, 1, .99, repeat="1"),
                  frame(1.030, 2, 1.015), frame(1.035, 1, .99, repeat="1"),
                  frame(1.055, 3, 1.025), frame(1.062, 1, 1.055, epoch="2")]
        report = frame_latency(frames, .99, 1.1)
        self.assertEqual(report["measured_frames"], 4)
        self.assertEqual(report["comparable_intervals"], 2)
        self.assertEqual(report["late_intervals"], 2)
        self.assertEqual(report["late_seal_intervals_above_18ms"], 1)
        self.assertEqual(report["late_seal_interval_ms"]["max_ms"], 25)
        self.assertEqual(report["late_seal_to_display_change_ms"]["max_ms"], 15)
        self.assertEqual(report["seal_to_first_present_ms"]["median_ms"], 12.5)

    def test_boundaries_repeats_and_bad_timestamps(self):
        frames = [frame(.99, 1, .98), frame(1.005, 1, .98, repeat="1"),
                  frame(1.01, 2, 1.0, repeat="1"), frame(1.02, 3, 1.0),
                  frame(1.03, 4, ""), frame(1.04, 5, "nan"), frame(1.05, 6, 1.06),
                  frame(1.06, 7, .99, source="unattributed"), frame(1.10, 8, 1.09)]
        result = frame_latency(frames, 1, 1.10)
        self.assertEqual(result["measured_frames"], 1)
        self.assertEqual(result["seal_to_first_present_ms"]["median_ms"], 20)
        self.assertEqual(result["missing_seal_frames"], 1)
        self.assertEqual(result["invalid_seal_frames"], 2)
        self.assertEqual(result["comparable_intervals"], 0)


class WindowAndModeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.trace = self.root / "present.csv"
        self.window = self.root / "window.csv"

    def write_trace(self, *, have_seal=True, hz=60, native=False, repeat=False, skip=0, pairs=False):
        fields = [key for key in TRACE_FIELDS if have_seal or key != "sealed_s"]
        with self.trace.open("w", newline="") as output:
            writer = csv.DictWriter(output, fields, extrasaction="ignore")
            writer.writeheader()
            for idx in range(hz * 120 + 1):
                time = 10 + idx / hz
                if not skip or idx % skip != 1:
                    uid = (idx // 2 if repeat else idx)
                    if pairs:
                        uid = (1 << 63) | ((idx % 2) << 62) | ((idx+1) // 2)
                    writer.writerow(dict(event="present", time_s=time, frame_id=uid,
                                         epoch=1, repeat=idx % 2 if repeat else 0, sealed_s=time-.012,
                                         width=4112 if native else 1920, height=2580 if native else 1080,
                                         render_w=1920, render_h=1200 if native else 1080, vsync=1,
                                         gpu="Apple M1 Max", source="fable-tlc"))
                if idx % (hz//15) == 0:
                    writer.writerow(dict(event="simulation", time_s=time, work_ms=.2, tick=idx//(hz//15), tick_hz=15))

    def write_window(self, *, inactive=(), covered=range(9, 132), have_occlusion=True, obscured=()):
        fields = [key for key in WINDOW_FIELDS if have_occlusion or key != "unobscured"]
        with self.window.open("w", newline="") as output:
            writer = csv.DictWriter(output, fields, extrasaction="ignore")
            writer.writeheader()
            for time in covered:
                writer.writerow(dict(time_s=time, window_id="5", active=int(time not in inactive), hidden=0,
                                     width_pt=960, height_pt=540, scale=2, unobscured=int(time not in obscured)))

    def test_trace_io_failure_invalidates_otherwise_complete_measurement(self):
        self.write_trace()
        (self.root / "run.log").write_bytes(b"\xff[fable-qa] invalid trace present.csv lost=7 io_error=0\n")
        with self.assertRaisesRegex(ValueError, "overflow"):
            analyze(self.trace, 0, 120, "combat", "warm")

    def test_generated_frames_never_count_towards_real_120(self):
        self.write_window()
        self.write_trace(hz=120, native=True, pairs=True)
        result = analyze(self.trace, 0, 120, "combat", "warm", target_hz=120, native_mode=True)
        self.assertEqual(result["distinct_frames_per_second"], 60)
        self.assertEqual(result["pacing"], "inconclusive")
        self.assertFalse(result["one_refresh_threshold_met"])
        self.assertEqual(result["display_mix"]["generated_fps"], 60)
        self.assertEqual(result["display_mix"]["combined_fps"], 120)
        self.assertEqual(result["display_mix"]["followed_by_real_partner"], 7200)
        self.assertIsNotNone(result["producer_flow"])

    def test_target_120_requires_fresh_frames_and_one_refresh(self):
        self.write_window()
        for hz, repeat, skip, status in [(60, False, 0, "fail"), (120, True, 0, "fail"),
                                         (120, False, 50, "fail"), (120, False, 0, "pass")]:
            with self.subTest(hz=hz, repeat=repeat, skip=skip):
                self.write_trace(hz=hz, native=True, repeat=repeat, skip=skip)
                result = analyze(self.trace, 0, 120, "combat", "warm", target_hz=120, native_mode=True)
                self.assertEqual(result["pacing"], status, result["issues"])
                self.assertTrue(result["legacy_interval_threshold_met"])
        self.assertEqual(analyze(self.trace, 0, 120, "combat", "warm", target_hz=120)["pacing"], "inconclusive")

    def test_focus_changes_do_not_relabel_a_diagnostic_pass(self):
        self.write_trace()
        self.write_window(inactive={9, 50, 131})
        strict = analyze(self.trace, 0, 120, "combat", "warm")
        diagnostic = analyze(self.trace, 0, 120, "combat", "warm", mode="diagnostic")
        self.assertEqual(strict["pacing"], "inconclusive")
        self.assertEqual(diagnostic["pacing"], "pass")
        self.assertEqual(diagnostic["strict_pacing"], "inconclusive")
        self.assertEqual(strict["diagnostic_pacing"], "pass")
        self.assertEqual(strict["window_visibility"]["inactive_samples"], 1)
        self.assertEqual(strict["window_visibility"]["first_inactive_sample_offset_s"], 40)
        self.assertEqual(strict["window_visibility"]["fullsize_visible_samples"], 121)
        self.assertEqual(strict["frame_latency"]["measured_frames"], 7200)
        self.assertEqual(strict["frame_latency"]["seal_to_first_present_ms"]["median_ms"], 12)

    def test_legacy_columns_and_missing_latency(self):
        self.write_trace(have_seal=False)
        self.write_window(have_occlusion=False)
        report = analyze(self.trace, 0, 120, "combat", "warm", mode="diagnostic")
        self.assertEqual(report["pacing"], "pass")
        self.assertEqual(report["strict_pacing"], "inconclusive")
        self.assertIsNone(report["frame_latency"]["seal_to_first_present_ms"])
        self.assertEqual(report["frame_latency"]["missing_seal_frames"], 7200)
        self.assertFalse(report["window_visibility"]["occlusion_observed"])

    def test_active_visible_and_active_obscured(self):
        self.write_trace()
        self.write_window()
        self.assertEqual(analyze(self.trace, 0, 120, "combat", "warm")["strict_pacing"], "pass")
        self.write_window(obscured={45})
        bad = analyze(self.trace, 0, 120, "combat", "warm")
        self.assertEqual(bad["strict_pacing"], "inconclusive")
        self.assertEqual(bad["window_visibility"]["focus"], "active_at_all_samples")

    def test_focus_requires_bracketing_and_no_large_sampling_gaps(self):
        self.write_window(covered=[11, 12, 16, 130])
        report = window_visibility(self.window, 10, 130)
        self.assertFalse(report["covers_window"])
        self.assertEqual(report["focus"], "unknown")
        self.write_window(covered=[10, 10, 130])
        with self.assertRaisesRegex(ValueError, "increasing finite"):
            window_visibility(self.window, 10, 130)

    def test_slow_intervals_around_focus_transition_stay_unattributed(self):
        windows = [{"time": t, "active": active} for t, active in
                   [(10, "1"), (11, "1"), (12, "0"), (13, "0"), (17, "0")]]
        changes = [{"time": t} for t in (10, 10.02, 11.5, 12.5, 12.51, 15, 17)]
        groups = focus_intervals(windows, changes, 10, 17)
        self.assertEqual(groups["active_samples"], {"intervals": 1, "above_18ms": 1})
        self.assertEqual(groups["inactive_samples"], {"intervals": 1, "above_18ms": 0})
        self.assertEqual(groups["mixed_or_unknown"], {"intervals": 4, "above_18ms": 4})


if __name__ == "__main__":
    unittest.main()
