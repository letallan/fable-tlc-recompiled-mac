from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "native"))
import format_hints as fmt


class StaticFormats(unittest.TestCase):
    def setUp(self):
        slots = {}
        for key in range(1024):
            slots.setdefault(fmt.slot(key), key)
        self.keys = list(slots.values())[:fmt.COUNT]
        self.assertEqual(len(self.keys), fmt.COUNT)
        self.source = b"\n".join(b"void " + name + b"_009e3830(X86 *cpu) {\n" + fmt.INITIALIZE
                                 for name in (b"direct", b"raw"))

    def test_exact_indexes_and_unrecognized_bodies(self):
        indexes = fmt.index_table(self.keys)
        for i, key in enumerate(self.keys):
            self.assertEqual(indexes[fmt.slot(key)], i)
        with self.assertRaises(ValueError):
            fmt.specialize(self.source.replace(b"raw_", b"other_"), self.keys)
        with self.assertRaises(ValueError):
            fmt.specialize(self.source.replace(fmt.INITIALIZE, b"", 1), self.keys)
        after = fmt.specialize(self.source, self.keys)
        self.assertEqual(after.count(b"fable_formats[128]"), 2)
        self.assertEqual(after.replace(fmt.replacement(self.keys), fmt.INITIALIZE), self.source)

    def test_no_collision_or_unpinned_executable(self):
        for bad in (self.keys[:-1], self.keys[:-1]+self.keys[:1]):
            with self.assertRaises(ValueError):
                fmt.index_table(bad)
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work)/"Fable.exe"
            exe.write_bytes(b"not the pinned game")
            with self.assertRaises(ValueError):
                fmt.formats(exe)
