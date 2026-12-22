from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analyze_producer as producer


def samples():
    return {i: dict(time_ns=i*10_000_000, cpu_ns=i*8_000_000, draw_total=i*2100,
                    minor_faults=0, major_faults=0, voluntary=0, involuntary=0)
            for i in range(1, 7)}


class ProductionIntervals(unittest.TestCase):
    def test_compare_matches_load_instead_of_favouring_the_lighter_route(self):
        def row(draws, ticks, cost):
            return dict(producer_draws=draws, ticks=ticks, producer_cpu_ms=cost, producer_ms=cost+1)
        a = [row(2100, 0, 10)] * 32 + [row(2030, 1, 15)] * 16
        b = [row(2110, 0, 9)] * 16 + [row(2030, 1, 13.5)] * 32 + [row(100, 0, 1)] * 500
        report = producer.matched(a, b)
        self.assertEqual(report["overall"]["common_frames"], 32)
        self.assertAlmostEqual(report["overall"]["producer_cpu_ms"]["change_percent"], -10)
        self.assertEqual(report["tick"]["producer_cpu_ms"]["before"], 15)
        self.assertEqual(report["no_tick"]["producer_cpu_ms"]["after"], 9)
        self.assertEqual(report["heavy"], report["overall"])
        with self.assertRaisesRegex(ValueError, "No matching"):
            producer.matched(a, [row(2100, 1, 20)] * 20)
        with self.assertRaisesRegex(ValueError, "No matching"):
            producer.matched(a, b[:11])

    def test_includes_unshown_and_counts_each_tick_once(self):
        rows = producer.intervals(samples(), [20_000_000, 30_000_000, 31_000_000],
                                  {4: 39_999_999}, 11_000_000, 55_000_000)
        self.assertEqual([(r["frame"], r["ticks"]) for r in rows], [(3, 1), (4, 1), (5, 0)])
        report = producer.grouped(rows, 120)
        self.assertEqual(report["heavy_no_tick"]["cpu"]["median_ms"], 8)
        self.assertEqual(report["heavy_tick"]["frames"], 2)
        self.assertEqual(report["all"]["off_cpu"]["median_ms"], 2)
        self.assertEqual(report["all"]["cpu_over_budget"], 0)
        self.assertEqual(report["all"]["wall_over_budget"], 3)

    def test_rejects_gaps_and_unrelated_clocks(self):
        incomplete = samples()
        del incomplete[4]
        for records, seals, start, end in [
                (incomplete, {}, 10, 60), (samples(), {3: 40_000_000}, 10, 60),
                (samples(), {}, 9, 60), (samples(), {}, 10, 61), (samples(), {}, 15, 25)]:
            with self.assertRaises(ValueError):
                producer.intervals(records, [], seals, start*1_000_000, end*1_000_000)
