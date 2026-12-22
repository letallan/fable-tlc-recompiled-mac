"""Copy regular files into a fresh staging tree, sharing APFS blocks when possible."""
import ctypes
import errno
from functools import cache
import os
from pathlib import Path
import shutil
import stat
import sys


@cache
def _darwin():
    if sys.platform != "darwin":
        return None
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        libc.fclonefileat.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        libc.flistxattr.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int]
        libc.flistxattr.restype = ctypes.c_ssize_t
    except AttributeError:
        return None
    return libc


def _clone(fd, dst):
    libc = _darwin()
    if libc is None:
        return False
    # A clone also carries extended attributes. Keep the ordinary data-only
    # copy path for files with Finder tags, download URLs or any other extras.
    provenance = b"com.apple.provenance\0"
    names = ctypes.create_string_buffer(len(provenance))
    size = libc.flistxattr(fd, names, ctypes.sizeof(names), 0)
    if size < 0 or names.raw[:size] not in (b"", provenance):
        return False
    parent = os.open(dst.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        # CLONE_NOOWNERCOPY. The kernel creates a distinct file exclusively.
        if libc.fclonefileat(fd, parent, os.fsencode(dst.name), 0x0002) == 0:
            return True
        error = ctypes.get_errno()
        if error in (errno.EXDEV, errno.ENOTSUP, errno.ENOSYS, errno.EINVAL,
                     errno.EPERM, errno.EACCES, errno.ENOTTY):
            return False
        raise OSError(error, os.strerror(error), str(dst))
    finally:
        os.close(parent)


def copy2_fresh(src, dst):
    """copytree callback for new files. Never follow a link or replace a target."""
    path = Path(dst)
    with os.fdopen(os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise shutil.SpecialFileError(f"Expected a regular staging input: {src}")
        if not _clone(source.fileno(), path):
            with path.open("xb") as target:
                shutil.copyfileobj(source, target, 1024 * 1024)
    shutil.copystat(src, dst, follow_symlinks=False)
    return dst
