import errno
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import apfs
import build_game


class StagingTest(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve()
        self.source = self.root / "source"
        self.source.mkdir()
        self.file = self.source / "large file"
        self.file.write_bytes(b"a" * 307200)
        self.file.chmod(0o751)
        os.utime(self.file, (1700000000, 1700000000))
        self.target = self.root / "copy"

    def check_tree(self):
        (self.source / "link").symlink_to(self.file.name)
        shutil.copytree(self.source, self.target, symlinks=True, copy_function=apfs.copy2_fresh)
        self.assertEqual((self.target / "link").readlink(), Path(self.file.name))
        copy = self.target / self.file.name
        self.assertFalse(copy.samefile(self.file))
        self.assertEqual(copy.read_bytes(), self.file.read_bytes())
        self.assertEqual(copy.stat().st_mode, self.file.stat().st_mode)
        self.assertEqual(copy.stat().st_mtime_ns, self.file.stat().st_mtime_ns)
        copy.write_bytes(b"edited")
        self.assertEqual(self.file.read_bytes(), b"a" * 307200)
        with self.assertRaises(FileExistsError):
            apfs.copy2_fresh(self.file, copy)
        self.assertEqual(copy.read_bytes(), b"edited")

    @unittest.skipUnless(sys.platform == "darwin", "requires APFS")
    def test_clone(self):
        with patch.object(shutil, "copyfileobj", side_effect=AssertionError("expected an APFS clone")):
            self.check_tree()

    def test_cross_device_fallback(self):
        api = Mock()
        api.flistxattr.return_value = 0
        api.fclonefileat.return_value = -1
        with patch.object(apfs, "_darwin", return_value=api), patch("ctypes.get_errno", return_value=errno.EXDEV):
            self.check_tree()
        api.fclonefileat.assert_called()

    def test_private_attributes_skip_clone(self):
        api = Mock()
        api.flistxattr.return_value = -1  # e.g. list too long for the provenance-only buffer
        with patch.object(apfs, "_darwin", return_value=api):
            self.check_tree()
        api.fclonefileat.assert_not_called()

    def test_new_toolkit_staging(self):
        resources = self.root / "Contents/Resources"
        (resources / "dependencies").mkdir(parents=True)
        manifest = {"source": build_game.TOOLKIT_REVISION, "sourceDirty": False}
        (resources / "dependencies/manifest.json").write_text(json.dumps(manifest))
        self.source.rename(resources / "kit")
        with patch.object(build_game, "ROOT", self.root), \
                patch.object(build_game, "build_dependencies", return_value=resources / "dependencies"), \
                patch.object(build_game.subprocess, "run") as run:
            kit, _ = build_game.prepare_toolkit(self.root, self.target)
            run.assert_not_called()
        staged = kit / self.file.name
        self.assertEqual(staged.stat().st_mode, (resources / "kit" / self.file.name).stat().st_mode)
        self.assertEqual(staged.read_bytes(), b"a" * 307200)


if __name__ == "__main__":
    unittest.main()
