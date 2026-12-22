import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_installer as install


class UpgradeIsolation(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        tmp = Path(area.name).resolve()
        self.source = tmp / "first"
        self.work = tmp / "rebuild"
        self.storage = self.work / "library"
        self.root = self.work / "installed"
        self.home = self.work / "clean-home"
        self.storage.mkdir(parents=True)
        self.home.mkdir()
        (self.source / "clean-home").mkdir(parents=True)
        self.registry = self.source / "library/fable-tlc/registry.json"
        self.registry.parent.mkdir(parents=True)
        self.record = dict(gameId="fable-tlc", activeJobs=[], destination=str(self.source / "installed"))
        self.registry.write_text(json.dumps(self.record))
        meta = self.source / "installed/.recomp-toolkit"
        meta.mkdir(parents=True)
        (meta / "installation.json").write_text('{"jobId":"test"}')

    def test_require_inactive_qa_fixture(self):
        for override in (dict(activeJobs=["compiling"]), dict(gameId="other"),
                         dict(destination=str(self.work))):
            self.registry.write_text(json.dumps({**self.record, **override}))
            with self.assertRaises(ValueError):
                install.prepare_upgrade(self.source, self.storage, self.root, self.home, None)
            self.assertFalse(self.root.exists())

    @unittest.skipUnless(sys.platform == "darwin", "requires APFS cp -c")
    def test_only_the_clone_and_its_own_home_are_seeded(self):
        job, markers = install.prepare_upgrade(self.source, self.storage, self.root, self.home, None)
        self.assertEqual(job, "test")
        self.assertEqual(len(markers), 3)
        self.assertTrue(all(path.is_relative_to(self.work) for path in markers))
        self.assertEqual(json.loads(self.registry.read_text()), self.record)
        self.assertEqual(json.loads((self.storage / "fable-tlc/registry.json").read_text())["destination"],
                         str(self.root))
        self.assertFalse((self.source / "installed/qa-unmanaged-file.txt").exists())


if __name__ == "__main__":
    unittest.main()
