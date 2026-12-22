from pathlib import Path
import tempfile
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analyze_spikes as sp


class TimelineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.trace = self.root / "spikes.bin"

    def test_overlapping_gpu_commands_count_once(self):
        ns = sp.NS
        timeline = sp.merged(sp.Event(sp.GPU, 2, 0, ns*a, ns*b, 1, 0, 4)
                             for a,b in [(4,10), (6,8), (1,5), (11,14), (2,2)])
        self.assertEqual(timeline.busy(3*ns, 12*ns), 8)
        self.assertEqual(timeline.busy(10*ns, 11*ns), 0)

    def test_present_return_cpu_time_and_uint32_wrap(self):
        path = self.root / "producer.csv"
        uid = sp.D3D9_ID + 42
        header = "frame_id,time_ns,cpu_ns,draw_total,minor_faults,major_faults,voluntary,involuntary\n"
        a = f"{uid-1},1000000000,15000000,4294967294,1,1,-1,50\n"
        b = f"{uid},1025000000,23000000,2,14,3,-1,51\n"
        path.write_text(header + a + b)
        samples = sp.producer_samples(path)
        self.assertEqual(sp.producer_cost(samples, uid, 1024999000), dict(
            producer_ms=25, producer_cpu_ms=8, producer_off_cpu_ms=17, producer_draws=4,
            process_minor_faults=13, process_major_faults=2, process_involuntary=1))
        with self.assertRaises(ValueError):
            sp.producer_cost(samples, uid - 1, 1000000000)
        with self.assertRaises(ValueError):
            sp.producer_cost(samples, uid, 1045000000)
        for invalid in [header, header + a + a, header + b[:-5], "frame_id,time_ns\n1,2\n"]:
            path.write_text(invalid)
            with self.assertRaises(ValueError):
                sp.producer_samples(path)

    def test_rejects_reversed_game_thread_clock(self):
        t = 10 * sp.NS
        samples = {1: dict(time_ns=t, cpu_ns=1000), 2: dict(time_ns=t + sp.NS, cpu_ns=900)}
        with self.assertRaises(ValueError):
            sp.producer_cost(samples, 2, t + sp.NS)

    def test_corrupt_file(self):
        for blob in (b"", sp.HEADER + b"bad", sp.HEADER + bytes(64)):
            self.trace.write_bytes(blob)
            with self.assertRaises(ValueError):
                sp.read_events(self.trace, 1, 2)

    def test_guest_calls_are_inclusive_clipped_and_per_thread(self):
        events = [sp.Event(sp.GUEST_PHASE, thread, addr, a*sp.NS, b*sp.NS, 0, 0, 0)
                  for thread, addr, a, b in [(1, 0x49dfb0, 1, 10), (1, 0x49dfb0, 4, 9),
                                             (1, 0x51fcc0, 5, 6), (2, 0x49dfb0, 2, 4)]]
        phases = sp.guest_phases(events)
        self.assertEqual(phases[1, "world_update"].busy(3*sp.NS, 12*sp.NS), 7)
        self.assertEqual(phases[1, "update_things"].busy(3*sp.NS, 12*sp.NS), 1)
        self.assertEqual(phases[2, "world_update"].busy(3*sp.NS, 12*sp.NS), 1)

    def capture(self):
        (self.root / "window.json").write_text('{"start":10.001,"duration":0.023}')
        (self.root / "present.csv").write_text(
            "event,time_s,frame_id,epoch,sealed_s,source\n"
            "present,10.000,8,1,9.980,fable-tlc\n"
            "present,10.025,9,1,10.001,fable-tlc\n"
            "simulation,9.981,,,,fable-tlc\n"
            "present,10.016,8,1,9.980,fable-tlc\n"
            "present,10.008,8,1,9.980,fable-tlc\n")

    def test_baseline_with_out_of_order_repeats(self):
        self.capture()
        summary, rows = sp.analyze(self.root)
        self.assertEqual(summary["groups"]["long"]["tick_overlap"], 1)
        self.assertEqual(rows[0]["repeats"], 2)
        self.assertEqual(rows[0]["skipped"], 0)
        self.assertAlmostEqual(rows[0]["seal_gap_ms"], 21)
        self.assertAlmostEqual(rows[0]["age_change_ms"], 4)
        self.assertAlmostEqual(rows[0]["max_present_gap_ms"], 9)
        self.assertAlmostEqual(rows[0]["sealed_before_prior_present_ms"], -1)
        self.assertEqual(summary["groups"]["long"]["with_repeats"], 1)
        self.assertEqual(summary["groups"]["long"]["over_20ms_at_present"], 0)

    def test_damaged_binary_trace_rejected_before_attribution(self):
        self.capture()
        (self.root/"run.log").write_text("[fable-qa] invalid trace spikes.bin lost=0 io_error=1\n")
        with self.assertRaisesRegex(ValueError, "I/O error"):
            sp.analyze(self.root)

    def test_generated_frame_has_no_producer_and_is_not_a_repeat(self):
        self.capture()
        (self.root / "present.csv").write_text(
            "event,time_s,frame_id,epoch,sealed_s,source\n"
            "present,10.000,8,1,9.960,fable-tlc\n"
            f"present,10.008,{(3<<62)+9},1,9.968,fable-tlc\n"
            "present,10.016,9,1,9.972,fable-tlc\n"
            "present,10.050,11,1,10.000,fable-tlc\n")
        _, rows = sp.analyze(self.root)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["generated"], 1)
        self.assertEqual(rows[0]["repeats"], 0)
        self.assertAlmostEqual(rows[0]["interval_ms"], 16)
        self.assertAlmostEqual(rows[0]["max_present_gap_ms"], 8)

    def test_presentation_pause_is_distinct_from_repeats_and_seal_time(self):
        self.capture()
        (self.root / "present.csv").write_text(
            "event,time_s,frame_id,epoch,sealed_s,source\n"
            "present,10.000,8,1,9.960,fable-tlc\n"
            "present,10.042,10,1,9.972,fable-tlc\n"
            "present,10.050,11,1,10.000,fable-tlc\n")
        summary, rows = sp.analyze(self.root)
        self.assertEqual(rows[0]["skipped"], 1)
        self.assertEqual(rows[0]["repeats"], 0)
        self.assertAlmostEqual(rows[0]["max_present_gap_ms"], 42)
        self.assertAlmostEqual(rows[0]["sealed_before_prior_present_ms"], 28)
        self.assertEqual(summary["groups"]["long"]["over_20ms_at_present"], 1)
        self.assertEqual(summary["groups"]["long"]["sealed_by_previous_present"], 1)
        frames, _ = sp.presentations(self.root/"present.csv", 10.001, 10.049)
        self.assertAlmostEqual(frames[2]["max_present_gap_ms"], 8)

    def test_normal_run_matches_logged_pipelines_without_inventing_trace(self):
        self.capture()
        line = "[d3d9-compile] pipeline-end frame=9 recipe=abcdef sources=[] ms=51.250 ok=true\n"
        log = self.root / "run.log"
        log.write_text(line + line.replace("abcdef", "feed").replace("51.250", "2.125"))
        csv = self.root / "present.csv"
        self.assertNotIn("pipeline_candidate_ms", sp.analyze(self.root)[1][0])
        csv.write_text(csv.read_text().replace(",8,1,", f",{sp.D3D9_ID+8},1,")
                       .replace(",9,1,", f",{sp.D3D9_ID+9},1,"))
        summary, rows = sp.analyze(self.root)
        self.assertEqual(rows[0]["pipeline_candidate_recipes"], "abcdef,feed")
        self.assertEqual(rows[0]["pipeline_candidate_ms"], 53.375)
        self.assertEqual(summary["groups"]["long"]["with_pipeline_candidates"], 1)
        self.assertIsNone(summary["groups"]["long"]["with_shaders"])
        log.write_text(line + line.replace("frame=9", "frame=1"))
        self.assertNotIn("pipeline_candidate_ms", sp.analyze(self.root)[1][0])

    def test_join_by_timestamp_excludes_other_thread(self):
        self.capture()
        def record(kind, a=0, b=0, c=0, x=10001, y=10001, tid=1, uid=9):
            return sp.LAYOUT.pack(kind, tid, uid, x*sp.NS, y*sp.NS, a, b, c)
        self.trace.write_bytes(sp.HEADER + record(sp.GUEST, 17*sp.NS, 0x80000000, 120, 9980, 10000)
                               + record(sp.HANDOFF, 10001*sp.NS, x=10000)
                               + record(sp.COMMIT, 10001*sp.NS)
                               + record(sp.SEAL) + record(sp.SELECT)
                               + record(sp.DRAW, 400, sp.NS, 0, uid=3) + record(sp.SHADER, uid=3)
                               + record(sp.SLEEP, 2, x=9997, y=9999, tid=4)
                               + record(sp.GPU, 9992*sp.NS, 0, 4, 9993, 9999, tid=2, uid=0))
        summary, rows = sp.analyze(self.root)
        self.assertEqual(summary["diagnostics"]["game_refresh"], [120])
        self.assertEqual(rows[0]["draws"], 400)
        self.assertEqual(rows[0]["sleep_ms"], 0)
        self.assertEqual(rows[0]["gpu_busy_ms"], 6)
        self.assertEqual(rows[0]["cpu_ms"], 17)
        self.assertEqual(rows[0]["off_cpu_ms"], 3)
        self.assertEqual(rows[0]["finish_ms"], 1)
