import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import generate_method_facts as hints


class GuardedCalls(unittest.TestCase):
    def setUp(self):
        self.call = dict(k="call", s="00a0590b", m=0, e=0, ev=[1])
        self.method = dict(id=0, argc=4, slot=276, identity="d3d9.dll!IDirect3DDevice9::SetSamplerState")
        self.facts = dict(format="recomp-analysis-facts-v2", executable_sha256=hints.FABLE,
                          methods=[self.method], sites=[self.call, dict(s="00b90001", prefer_guest=True)],
                          effects=[dict(id=0, regs="unknown", x87="unknown")],
                          targets=[], inputs=dict(observations={"abc": "abc"}))

    def test_only_checked_calls_survive(self):
        result = hints.guarded_sites(self.facts, {"abc"})
        self.assertEqual(result["sites"], [self.call])
        self.assertEqual(len(self.facts["sites"]), 2)

    def test_rejects_stronger_or_mixed_facts(self):
        for update in (dict(executable_sha256="other"), dict(targets=[1]), dict(effects=[]),
                       dict(methods=[dict(self.method, argc=0)]), dict(sites=[dict(self.call, m=2)]),
                       dict(sites=[dict(self.call, k="jump")]), dict(sites=[dict(self.call, t=0)]),
                       dict(sites=[self.call] * 2), dict(methods=[dict(self.method, slot=1)])):
            with self.subTest(update=update), self.assertRaises(ValueError):
                hints.guarded_sites(dict(self.facts, **update), {"abc"})
        with self.assertRaises(ValueError):
            hints.guarded_sites(self.facts, {"unrelated"})

    def test_trace_is_bound_to_completed_probe(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            settings = dict(observe_methods=True, interpreter="off", probe_seconds=22)
            (p / "build.json").write_text(json.dumps(dict(settings=settings)))
            (p / "status.txt").write_text("0")
            trace = p / "observe.tsv"
            trace.write_text("00a0590b 0ff04390 shim 1 d3d9.dll!IDirect3DDevice9::SetSamplerState\n")
            (p / "result.json").write_text(json.dumps(dict(observe_sha256=hints.sha256(trace))))
            self.assertEqual(hints.observation(p), trace)
            (p / "status.txt").write_text("1")
            with self.assertRaises(ValueError):
                hints.observation(p)
            (p / "status.txt").write_text("0")
            trace.write_text("")
            with self.assertRaises(ValueError):
                hints.observation(p)
