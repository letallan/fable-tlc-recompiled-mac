from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_method_dispatch import check
from generate_method_facts import FABLE


class MethodDispatch(unittest.TestCase):
    def setUp(self):
        target = tempfile.TemporaryDirectory()
        self.addCleanup(target.cleanup)
        self.gen = Path(target.name)
        self.table = self.gen / "call_facts.c"
        self.chunk = self.gen / "chunk_00000000_15.c"
        self.table.write_text("""const RecompHostMethod recomp_host_methods[] = {
    {"d3d9.dll!IDirect3DDevice9::SetTexture", 16u, rk_host_d3d9_IDirect3DDevice9_SetTexture},
    {"d3d9.dll!IDirect3DDevice9::SetIndices", 12u, rk_host_d3d9_IDirect3DDevice9_SetIndices},
};
const uint32_t recomp_host_method_count = 2;
""")
        self.first = ("recomp_icall_method(c, (uint32_t)(v1), 0x00410022u, 0x00410026u, "
                      "1u, 12u, rk_host_d3d9_IDirect3DDevice9_SetIndices);\n")
        self.second = ("recomp_icall_method(c, (uint32_t)(v2), 0x004100a1u, 0x004100a5u, "
                       "0u, 16u, rk_host_d3d9_IDirect3DDevice9_SetTexture);\n")
        methods = [dict(id=i, argc=argc, slot=4*i, interface="IDirect3DDevice9", method=name,
                        identity="d3d9.dll!IDirect3DDevice9::" + name)
                   for i, (name, argc) in enumerate([("SetIndices", 2), ("SetTexture", 3)])]
        sites = [dict(k="call", s=site, m=i, e=0, ev=[1]) for i, site in enumerate(["00410022", "004100a1"])]
        self.facts = dict(format="recomp-analysis-facts-v2", executable_sha256=FABLE,
                          methods=methods, sites=sites, effects=[dict(id=0, regs="unknown", x87="unknown")],
                          targets=[], inputs=dict(observations=["abc"]))

    def test_table_order_and_duplicate_bodies(self):
        self.chunk.write_text(self.first + self.first + self.second)
        self.assertEqual(check(self.facts, self.gen), (2, 2, 3))

    def test_rejects_bad_calls_even_in_duplicate_body(self):
        for before, after in (("12u", "8u"), ("1u, 12u", "0u, 12u"), ("1u, 12u", "2u, 12u"),
                              ("SetIndices", "SetTexture"), ("00410022", "00420033"), ("(c,", "(cpu,")):
            self.chunk.write_text(self.first + self.second + self.first.replace(before, after))
            with self.subTest(after=after), self.assertRaises(ValueError):
                check(self.facts, self.gen)

    def test_rejects_omitted_site_and_changed_slot(self):
        self.chunk.write_text(self.first)
        with self.assertRaises(ValueError):
            check(self.facts, self.gen)
        self.chunk.write_text(self.first + self.second)
        self.table.write_text(self.table.read_text().replace("12u", "16u"))
        with self.assertRaises(ValueError):
            check(self.facts, self.gen)
