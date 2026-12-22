from __future__ import annotations

from contextlib import chdir
import gzip
import hashlib
import io
import os
from pathlib import Path
import plistlib
import shlex
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_renderer
import package_installer
import release as pack
from release_audit import (Audit, AuditError, PUBLIC_LICENSE, ROOT, checked_name, check_link,
                           pinned_exceptions)


class PrivacyTest(unittest.TestCase):
    def setUp(self):
        self.marker = "do-not-export-this-account"
        self.data = self.marker.encode()
        self.audit = Audit([self.marker])

    def test_exact_license_only(self):
        content = (ROOT / "LICENSE").read_bytes()
        self.assertEqual(hashlib.sha256(content).hexdigest(), PUBLIC_LICENSE)
        handle = content.splitlines()[2].decode().split(" ")[3]
        self.assertGreater(len(handle), 2)
        inspector = Audit([handle])
        inspector.file("LICENSE", content)
        inspector.file("Contents/Resources/LICENSE", content, relative_app_path="Contents/Resources/LICENSE")
        for path, data in (("LICENSE", content + b" "), ("note.txt", content),
                           ("program", handle.upper().encode()), ("LICENSE", b"\n"+content)):
            with self.assertRaises(AuditError) as error:
                inspector.file(path, data)
            self.assertNotIn(handle, str(error.exception))

    def test_exact_repository_links_only(self):
        owner = (ROOT / "LICENSE").read_bytes().splitlines()[2].split()[3]
        audit = Audit.for_publication(ROOT)
        url = b"https://github.com/" + owner + b"/fable-tlc-recompiled-mac"
        link = b"[Download](" + url + b"/releases/latest)"
        audit.file("README.md", b'<a href="' + url + b'/releases">Preview</a>')
        for doc in ("README.md", "README.ru.md", "RELEASE_NOTES.md"):
            audit.file(doc, link)
        for path, data in [("README.md", link + owner), ("README.md", link + b"/" + owner),
                           ("README.md", link.replace(b"mac/", b"mac-extra/")),
                           ("other.md", link), ("README.md", url)]:
            with self.assertRaisesRegex(AuditError, "local identity"):
                audit.file(path, data)
        with self.assertRaisesRegex(AuditError, "local identity"):
            audit.file("README.md", link, depth=1)

    def test_markers_are_never_reported(self):
        for encoding in ("utf-16le", "utf-16be", "utf-8"):
            with self.assertRaises(AuditError) as error:
                self.audit.file("program", b"MZ\x00" + self.marker.upper().encode(encoding))
            self.assertNotIn(self.marker, str(error.exception))
        with self.assertRaises(AuditError):
            self.audit.name("folder/" + self.marker)
        with self.assertRaises(AuditError):
            Audit(["пример-строка"]).content("ПРИМЕР-СТРОКА".encode(), False)

    def test_game_and_private_data(self):
        game = b"synthetic executable"
        audit = Audit([], {"fable.exe"}, {hashlib.sha256(game).hexdigest()})
        for key in ["game/FABLE.EXE", "App/.git/config", "folder/.DS_Store",
                    "FOO/._note", "build/chunk_entries_12.c", "Saves/Default/Autosave",
                    "cache/Fable-graphics-v1.bin", "cache/fable-graphics-v1.951-1.tmp",
                    "folder/mod-settings.json", "hero.big", "video.WMV", "keys.pfx", ".env.prod"]:
            with self.assertRaises(AuditError):
                audit.name(key)
        with self.assertRaises(AuditError):
            audit.file("renamed.inc", game)
        with self.assertRaises(AuditError):
            audit.file("renamed.hints", b"TLCHINT1" + bytes(160))
        with self.assertRaises(AuditError):
            audit.file("secrets.bin", b"ghp_" + b"A" * 36)
        with self.assertRaises(AuditError):
            audit.file("key.txt", b"-----BEGIN " + b"PRIVATE KEY-----")
        audit.file("binary", b"passthrough_" + b"R" * 60)

    def test_path_exemption_requires_exact_vendor_bytes_and_location(self):
        path = "Contents/Resources/example"
        raw = b"/" + b"Users/" + b"upstream-ci/fixture"
        pin = {path: hashlib.sha256(raw).hexdigest()}
        audit = Audit([], exceptions=pin)
        audit.file(path, raw, relative_app_path=path)
        with self.assertRaises(AuditError):
            audit.file("file", raw, relative_app_path="other")
        with self.assertRaises(AuditError):
            audit.file(path, raw+b"x", relative_app_path=path)
        with self.assertRaises(AuditError):
            Audit(["upstream-ci"], exceptions=pin).file(path, raw, relative_app_path=path)
        self.assertIn("Contents/Resources/dependencies/bin/recomp-translate", pinned_exceptions(ROOT))

    def test_archive_in_an_archive_and_wide_paths(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("lib.bin.gz", gzip.compress(self.marker.encode("utf-16le")))
        t = io.BytesIO()
        with tarfile.open(fileobj=t, mode="w:xz") as tar:
            info = tarfile.TarInfo("test.whl")
            info.size = len(data.getvalue())
            tar.addfile(info, io.BytesIO(data.getvalue()))
        with self.assertRaisesRegex(AuditError, "local identity"):
            self.audit.file("archive.tar.xz", t.getvalue())
        with self.assertRaises(AuditError):
            self.audit.file("app", ("/var/" + "folders/unexpected").encode("utf-16be"))

    def test_link_and_name_safety(self):
        for name in ("", "absolute/../file", "/root", "empty//part", "a\\b", "foo:bar", "a/\n"):
            with self.assertRaises(AuditError):
                checked_name(name)
        check_link("folder/alias", b"target", {"folder/target": "file"})
        for link in (b"/target", b"../target", b"link", b"missing"):
            with self.assertRaises(AuditError):
                check_link("dir/alias", link, {"dir/link": "link", "dir/target": "file"})

    def test_nested_traversal_is_read_only(self):
        blob = io.BytesIO()
        with zipfile.ZipFile(blob, "w") as archive:
            archive.writestr("../outside", b"x")
        with self.assertRaises(AuditError):
            self.audit.file("archive.jar", blob.getvalue())


class PackagingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()

    def test_renderer_target_tracks_sdk_build_and_clang_but_not_install_paths(self):
        def target(version="27.3", build="26C57", compiler="Apple clang version A", prefix="/tools"):
            versions = {("--show-sdk-version",): version, ("--show-sdk-build-version",): build,
                        ("clang", "--version"): compiler + "\nInstalledDir: " + prefix}

            def output(cmd, *, text):
                self.assertTrue(text)
                self.assertEqual(cmd[:3], ["/usr/bin/xcrun", "--sdk", "macosx"])
                return versions[tuple(cmd[3:])] + "\n"

            with patch.object(build_renderer, "ROOT", self.base), \
                    patch("build_renderer.subprocess.check_output", side_effect=output):
                return build_renderer.graphics_target()

        stable = target()
        self.assertEqual(stable.parent, self.base / "build/rust-graphics")
        self.assertEqual(stable, target(prefix="/other directory"))
        self.assertEqual(len({stable, target(version="27.2"), target(build="26C58"),
                              target(compiler="Apple clang version B")}), 4)

    def test_packaged_licenses_match_zip_permissions_without_following_links(self):
        licenses = self.base / "licenses"
        nested = licenses / "crate"
        nested.mkdir(parents=True)
        for name, old in [("NOTICE", 0o600), ("LICENSE", 0o640), ("script", 0o750)]:
            path = nested / name
            path.write_bytes(b"license")
            path.chmod(old)
        outside = self.base / "unrelated"
        outside.write_bytes(b"unchanged")
        outside.chmod(0o600)
        (nested / "link").symlink_to(outside)
        (licenses / "parent").symlink_to(self.base, target_is_directory=True)
        package_installer.prepare_license_permissions(licenses)
        for name, mode in [("NOTICE", 0o644), ("LICENSE", 0o644), ("script", 0o755)]:
            self.assertEqual((nested / name).stat().st_mode & 0o777, mode)
            self.assertEqual((nested / name).read_bytes(), b"license")
        self.assertEqual(outside.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError):
            package_installer.prepare_license_permissions(licenses / "parent")

    def test_preview_must_match_installer_build_number(self):
        self.assertEqual(pack.TAG, f"v{pack.VERSION}-preview.{pack.BUILD_NUMBER}")
        app = self.base / pack.NAME
        contents = app / "Contents"
        contents.mkdir(parents=True)
        info = dict(CFBundleIdentifier=pack.BUNDLE_ID, CFBundleShortVersionString=pack.VERSION,
                    CFBundleVersion=str(int(pack.BUILD_NUMBER) - 1), CFBundleExecutable=pack.EXECUTABLE,
                    CFBundleLocalizations=["en", "ru"], FableInstallerSource=pack.interface_hash(ROOT))
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        with self.assertRaisesRegex(AuditError, "incorrect installer identity"):
            pack.verify_application(app, ROOT)

    def test_mode_link_and_timestamp_roundtrip(self):
        folder = self.base / "data"
        folder.mkdir()
        (folder / "test").write_text("ok")
        (folder / "test").chmod(0o755)
        (folder / "alias").symlink_to("test")
        (folder / "empty").mkdir()
        items = pack.inventory(folder)
        for tag in ("a", "b"):
            path = self.base / (tag + ".zip")
            pack.write_archive(path, items)
            pack.check_archive(path, items, Audit([]), "data")
            os.utime(folder / "test", (0, 0))
        self.assertEqual((self.base / "a.zip").read_bytes(), (self.base / "b.zip").read_bytes())
        with zipfile.ZipFile(self.base / "a.zip", "a") as out:
            out.comment = b"unexpected"
        with self.assertRaises(AuditError):
            pack.check_archive(self.base / "a.zip", items, Audit([]))

    def test_external_link_cannot_be_packaged(self):
        folder = self.base / "bundle"
        folder.mkdir()
        (folder / "link").symlink_to("../secret")
        items = pack.inventory(folder)
        output = self.base / "archive.zip"
        pack.write_archive(output, items)
        with self.assertRaises(AuditError):
            pack.check_archive(output, items, Audit([]))

    def test_source_has_no_unlisted_material_or_symlinks(self):
        folder = self.base / "repository"
        pack.copy_snapshot(ROOT, folder)
        pack.verify_snapshot(ROOT, folder)
        (folder / "unlisted").write_text("private")
        with self.assertRaises(AuditError):
            pack.verify_snapshot(ROOT, folder)
        dest = folder / "README.md"
        dest.rename(self.base / "readme")
        dest.symlink_to(self.base / "readme")
        with self.assertRaises(AuditError):
            list(pack.files_for_export(folder))

    def test_rejects_replaced_ui_preview(self):
        folder = self.base / "snapshot"
        pack.copy_snapshot(ROOT, folder)
        image = folder / "docs/images/installer-en.png"
        image.write_bytes((folder / "docs/images/installer-ru.png").read_bytes())
        with self.assertRaisesRegex(AuditError, "artwork"):
            pack.inspect_source(folder, Audit([]))

    def test_ui_and_patch_fingerprint_tracks_sources_without_paths(self):
        folder = self.base / "Path with spaces"
        pack.copy_snapshot(ROOT, folder)
        before = pack.interface_hash(ROOT)
        self.assertEqual(pack.interface_hash(folder), before)
        swift = folder / "installer/Swift/InstallerView.swift"
        swift.write_bytes(swift.read_bytes() + b"\n")
        after = pack.interface_hash(folder)
        self.assertNotEqual(before, after)
        (folder / "patches/new.patch").write_bytes(b"test")
        self.assertNotEqual(after, pack.interface_hash(folder))

    def test_verify_relative_release_path_and_reject_linked_tree(self):
        with chdir(self.base):
            release = Path("dist/github/preview")
            expected = pack.build(release, None, None)
            self.assertEqual(pack.make_report(release, None, None, (), building=False), expected)
            alias = Path("shortcut")
            alias.symlink_to(release, target_is_directory=True)
            with self.assertRaises(AuditError):
                pack.make_report(alias, None, None, (), building=False)

    def test_an_existing_directory_cannot_be_replaced(self):
        with self.assertRaises(AuditError):
            pack.build(self.base, None, None)

    def test_local_and_external_cargo_caches_have_identical_public_paths(self):
        for root in (self.base, self.base / "export with spaces"):
            cache = self.base / "build/rust/cargo"
            with patch.object(build_renderer, "ROOT", root), patch.dict(os.environ, {"CARGO_HOME": str(cache)}), \
                    patch("build_renderer.shutil.which", return_value="rustc"), \
                    patch("build_renderer.subprocess.check_output", return_value="rustc " + build_renderer.RUST_VERSION):
                env = build_renderer.rust_environment("14.0")
            flags = env["CARGO_ENCODED_RUSTFLAGS"].split("\x1f")
            prefix = next(f for f in reversed(flags)
                          if cache.is_relative_to(f.removeprefix("--remap-path-prefix=").split("=", 1)[0]))
            self.assertEqual(prefix, f"--remap-path-prefix={cache}=/build/cargo")

    def test_native_flags_survive_spaces_in_the_distribution_path(self):
        source = self.base / "Fable TLC Recompiler" / "Source"
        with patch.object(build_renderer, "ROOT", source), \
                patch("build_renderer.shutil.which", return_value="rustc"), \
                patch("build_renderer.subprocess.check_output", return_value="rustc " + build_renderer.RUST_VERSION):
            env = build_renderer.rust_environment("14.0")
        self.assertEqual(env["CC_SHELL_ESCAPED_FLAGS"], "1")
        for key in ("CFLAGS", "CXXFLAGS"):
            self.assertIn(f"-ffile-prefix-map={source}=/build/fable", shlex.split(env[key]))
        self.assertIn(f"--remap-path-prefix={source}=/build/fable",
                      env["CARGO_ENCODED_RUSTFLAGS"].split("\x1f"))


if __name__ == "__main__":
    unittest.main()
