from pathlib import Path
import hashlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "native"))
import format_hints
import texture_hints


class LevelSizeHints(unittest.TestCase):
    def test_require_exactly_one_pinned_method_and_preserve_its_fallback(self):
        body = texture_hints.START + b"fallback(c);\n}\n"
        unit = b"prefix\n" + body + texture_hints.END + b"suffix\n"
        slots = {}
        for value in range(1024):
            slots.setdefault(format_hints.slot(value), value)
        keys = list(slots.values())[:format_hints.COUNT]
        with self.assertRaises(ValueError):
            texture_hints.specialize(unit, keys)
        with patch.object(texture_hints, "FINGERPRINT", hashlib.sha256(body).hexdigest()):
            for bad in (b"", unit + unit, unit.replace(b"fallback", b"unexpected")):
                with self.assertRaises(ValueError):
                    texture_hints.specialize(bad, keys)
            generated = texture_hints.specialize(unit, keys)
            original = generated.replace(texture_hints.helper(keys), b"").replace(texture_hints.ENTRY, b"")
            self.assertEqual(original, unit)
            with self.assertRaises(ValueError):
                texture_hints.specialize(generated, keys)
