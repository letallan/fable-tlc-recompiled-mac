from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "native"))
import cache_hints as hints


class GuestArenaHints(unittest.TestCase):
    def test_only_guest_storage_is_distinguished(self):
        head = b"void raw_00000000(X86 *c) {\n"
        tail = b"c->r[4] = v;\nrecomp_wr32_(arena_, v, x);\n}\n\n"
        unit = 3 * (head + hints.ARENA + tail)
        result = hints.arena_hint(unit)
        self.assertEqual(result.count(hints.SEPARATE), 3)
        self.assertEqual(result.replace(hints.SEPARATE, b""), unit)
        self.assertIn(b"__has_builtin(__builtin_assume_separate_storage)", hints.SEPARATE)
        with self.assertRaises(ValueError):
            hints.arena_hint(result)
        with self.assertRaises(ValueError):
            hints.arena_hint(head + tail)

    def test_aligned_units(self):
        self.assertEqual(len(hints.BUSY), 24)
        for unit in hints.BUSY:
            self.assertRegex(unit, "^[0-9a-f]{8}$")
            self.assertEqual(int(unit, 16) % 32768, 0)
