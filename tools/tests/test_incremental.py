import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_game


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "recomp"
        self.kit = self.root / "toolkit/kit"
        (self.kit.parent / "dependencies").mkdir(parents=True)
        (self.kit.parent / "dependencies/manifest.json").write_text("{}")
        self.hashes = {"main": "main-digest", "crt": "crt-digest"}
        self.records = dict(self.hashes)
        self.cache.mkdir()
        (self.cache / "translate.stamp").write_text("{}")
        for module in self.hashes:
            gen = self.cache / "gen"
            if module != "main":
                gen = gen / ("aux-" + module)
            gen.mkdir()
            for name in ("table.c", "body.h", "funcs.h", "call_facts.c", "chunk_fn_0010.c", "chunk_entries_0010.c"):
                (gen / name).touch()
            report = "translate-report.json" if module == "main" else f"translate-{module}-report.json"
            (self.cache / report).write_text(json.dumps({"body_chunks": 1, "entry_chunks": 1}))
        toolkit = {"game_config": Mock(), "rust_translation_fingerprints": Mock(return_value=self.hashes),
                   "read_translation_stamp": Mock(return_value=self.records), "image_generated": Mock(return_value=True)}
        self.enterContext(patch.object(build_game.runpy, "run_path", return_value=toolkit))

    def test_existing_cache_and_stale_auxiliary(self):
        build_game.verify_host_cache(self.kit, self.root)
        self.records["crt"] = "previous-digest"
        with self.assertRaisesRegex(ValueError, "crt"):
            build_game.verify_host_cache(self.kit, self.root)

    def test_missing_body_despite_existing_table_and_directory(self):
        (self.cache / "gen/aux-crt/chunk_fn_0010.c").unlink()
        with self.assertRaisesRegex(ValueError, "Incomplete generated sources for crt"):
            build_game.verify_host_cache(self.kit, self.root)

    def test_never_bootstraps_a_missing_translator(self):
        (self.kit.parent / "dependencies/manifest.json").unlink()
        with self.assertRaisesRegex(ValueError, "bundled translator"):
            build_game.verify_host_cache(self.kit, self.root)
        build_game.runpy.run_path.assert_not_called()

    def test_build_command(self):
        base = ["build_game.py", "--build-root", str(self.root)]
        prepare = self.enterContext(patch.object(build_game, "prepare_toolkit", return_value=(self.kit, Path(sys.executable))))
        run = self.enterContext(patch.object(build_game.subprocess, "run"))
        with patch.object(sys, "argv", base + ["--host-only"]):
            build_game.main()
        self.assertNotIn("--regenerate", run.call_args.args[0])
        self.assertIn("--no-pcode", run.call_args.args[0])
        with patch.object(sys, "argv", base):
            build_game.main()
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[cmd.index("--regenerate") + 1], "all")
        prepare.reset_mock()
        with patch.object(sys, "argv", base + ["--host-only", "--regenerate", "main"]), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                build_game.main()
        prepare.assert_not_called()


if __name__ == "__main__":
    unittest.main()
