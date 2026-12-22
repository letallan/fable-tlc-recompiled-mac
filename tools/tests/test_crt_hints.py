from pathlib import Path
import hashlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "native"))
import crt_hints


class CrtHints(unittest.TestCase):
    def setUp(self):
        parts = [f"/* FUN_{k} test */\nvoid raw_{k}(X86 *c) {{ body_{k}(c, 0u); }}\n"
                 for k in crt_hints.FINGERPRINTS]
        self.base = ("\n".join(parts) + "\n/* end */\n").encode()
        self.valid = {k: hashlib.sha256(crt_hints.routine(self.base, k)).hexdigest()
                      for k in crt_hints.FINGERPRINTS}

    def test_require_exact_version_of_both_wrappers_and_both_handlers(self):
        with self.assertRaises(ValueError):
            crt_hints.specialize(self.base)
        with patch.object(crt_hints, "FINGERPRINTS", self.valid):
            for key in self.valid:
                for mutation in (self.base.replace(f"body_{key}".encode(), b"changed"),
                                 self.base.replace(f"FUN_{key}".encode(), b"missing"),
                                 self.base + crt_hints.routine(self.base, key)):
                    with self.subTest(key=key), self.assertRaises(ValueError):
                        crt_hints.specialize(mutation)

    def test_only_wrap_primary_entries_and_keep_all_translated_fallbacks(self):
        with patch.object(crt_hints, "FINGERPRINTS", self.valid):
            output = crt_hints.specialize(self.base)
            self.assertEqual(output.count(crt_hints.HELPER), 1)
            self.assertEqual(output.count(b"if (fable_crt_heap_call(c,"), 2)
            with self.assertRaises(ValueError):
                crt_hints.specialize(output)
            for original, updated in crt_hints.entries():
                output = output.replace(updated, original)
            self.assertEqual(output, self.base)


if __name__ == "__main__":
    unittest.main()
