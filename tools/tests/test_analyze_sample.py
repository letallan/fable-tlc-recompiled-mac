from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analyze_sample as sample


class TestSample(unittest.TestCase):
    def test_offsets(self):
        record = [17, 100, 1 + (2 << 32), 0, 0, 3 + (4 << 32), 5 + (6 << 32), 7 + (8 << 32)]
        self.assertEqual(list(sample.unpack(record)), list(range(1,9)))

    def test_scopes_and_callers(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder/"build.json").write_text('{"binary":"qa","sha256":"abc"}')
            (folder/"window.json").write_text('{"start":1.01, "duration":0.08}')
            frames = [dict(time=1+t, sealed=round(1e9*(1+t))) for t in (0, .016, .05, .1)]
            frames[-1]["sealed"] = 1060000000
            with (folder/"spikes.bin").open("wb") as stream:
                stream.write(sample.HEADER)
                for i in range(120):
                    t = 1000000000 + i*500000
                    pcs = (4 if i<32 else 7) + (13<<32)
                    if i == 2:
                        pcs = 13 << 32
                    if i == 3:
                        pcs = 0
                    stream.write(sample.LAYOUT.pack(17, 1, pcs, t, t+10, 0, 0, 0))
                # The guest stalls after handing off the final visible frame.
                stream.write(sample.LAYOUT.pack(1, 1, 77, 1060000000, 1120000000, 3000000, 0, 0))
                stream.write(sample.LAYOUT.pack(17, 1, 4 << 32, 1070000000, 1070000020, 0, 0, 0))
            with patch.object(sample, "presentations", return_value=(frames, [1020000000])), \
                    patch.object(sample, "sha256", return_value="abc"), \
                    patch.object(sample, "symbols", return_value={4:"a", 6:"b", 12:"raw_00410000"}):
                result = sample.analyze(folder, {"00410000":"Guest"}, focus=("b", "absent"))
            self.assertEqual(result["callers"]["b"], [
                {"function": "raw_00410000 Guest", "samples": 88, "percent": 100.0}])
            self.assertFalse(result["callers"]["absent"])
            self.assertEqual(result["groups"]["tick"]["samples"], 68)
            self.assertEqual(result["groups"]["tick"]["guest"][0]["function"], "raw_00410000 Guest")
            self.assertEqual(result["groups"]["all"]["frames"], 3)
            self.assertEqual(result["excess"]["leaf"][0]["function"], "b")
            callers = result["groups"]["all"]["external_caller"]
            self.assertEqual({row["function"]: row["samples"] for row in callers},
                             {"raw_00410000 Guest": 1, "[no caller in sample]": 1})
            self.assertFalse(result["groups"]["tick"]["external_caller"])
            self.assertEqual(result["samples"], 120)
            pause, = result["slow_guest_intervals"]
            self.assertEqual(pause["frame_id"], 77)
            self.assertAlmostEqual(pause["guest_ms"], 60)
            self.assertAlmostEqual(pause["cpu_ms"], 3)
            self.assertAlmostEqual(pause["sampled_window_ms"], 30)
            self.assertEqual(pause["frequent_stacks"], [{"calls":["a"], "samples":1}])
