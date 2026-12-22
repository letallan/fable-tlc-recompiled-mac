#!/usr/bin/env python3
"""Exercise the staged install_jobs.py on one volume with disposable inputs."""
import errno
import importlib.util
from pathlib import Path
import sys
import tempfile
from unittest import mock

sys.dont_write_bytecode = True


def check(module, root):
    source = root / "source"
    source.mkdir()
    original = source / "large file.bin"
    size = 2 * module.HASH_CHUNK + 37
    data = b"x" * size
    original.write_bytes(data)
    other = source / "small"
    other.write_bytes(b"small")
    (source / "exclude").write_bytes(data)
    total = size + 5

    def stage(name):
        events = []
        folder = root / name
        stats = module.copy_payload(source, folder, expected_bytes=total, exclude_paths=["exclude"],
                                    progress=lambda amount, path: events.append((amount, path)))
        assert stats == {"files": 2, "bytes": total}
        assert events[-1][0] == total and events == sorted(events)
        assert not (folder / "exclude").exists()
        copy = folder / original.name
        assert not copy.samefile(original) and not copy.is_symlink()
        assert copy.read_bytes() == data and (folder / other.name).read_bytes() == b"small"
        assert copy.stat().st_mtime_ns == original.stat().st_mtime_ns
        with copy.open("r+b") as output:
            output.write(b"y")
        assert original.read_bytes() == data
        return sum(path == original.name for _, path in events)

    assert stage("same volume") == 1, "Run this check on an APFS volume"
    with mock.patch("ctypes.CDLL") as api, mock.patch("ctypes.get_errno", return_value=errno.EXDEV):
        api.return_value.fclonefileat.return_value = -1
        assert stage("different volumes") == 3
    with original.open("rb") as stream:
        try:
            module._clone_payload_file(stream.fileno(), other, size)
        except FileExistsError:
            pass
        else:
            raise AssertionError("clone did not protect the existing destination")
    assert other.read_bytes() == b"small"

    class Stopped(Exception):
        pass

    def cancel():
        if (root / "interrupted" / original.name).exists():
            raise Stopped

    try:
        module.copy_payload(source, root / "interrupted", cancel=cancel, exclude_paths=["exclude"])
    except Stopped:
        pass
    else:
        raise AssertionError("cancellation after clone was not observed")

    (source / "link").symlink_to(original)
    try:
        module.copy_payload(source, root / "link test")
    except module.JobError as exc:
        assert exc.code == "source_symlink"
    else:
        raise AssertionError("source symlink was followed")
    print("APFS clone, independent writes, buffered fallback, collision, cancellation and symlink checks passed")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not __debug__:
        raise SystemExit("Run python3 tools/tests/installer_copy.py <patched kit>/tools/install_jobs.py")
    spec = importlib.util.spec_from_file_location("install_jobs", Path(sys.argv[1]).resolve(strict=True))
    jobs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(jobs)
    with tempfile.TemporaryDirectory() as tmp:
        check(jobs, Path(tmp))
