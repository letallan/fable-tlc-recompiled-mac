"""Apply the Steam profile's checked transformations to the local C output.

The translator spills guest state before an unmodelled instruction and emits
the following instructions and register reloads immediately after its trap.
PREFETCHh can be ignored without touching guest memory, registers or flags.
"""
import argparse
import json
from pathlib import Path
import re

HINT = re.compile(rb'^recomp_unmodelled_named\(c, 0x[0-9a-f]{8}u, "(PREFETCH(?:T[012]|NTA))"\); return;$', re.M)

# Clang can otherwise treat every store into the guest arena as a store
# into the host register file as well. In this build g_mem lives in the
# independent mapping from reserve_arena(), whereas the CPU is g_ctx or
# host stack storage (also for guest threads and callbacks). This says
# nothing about aliasing between guest addresses or across host calls.
ARENA = b"uint8_t *arena_ = g_mem;\n"
SEPARATE = b"""#if defined(__clang__) && !RECOMP_STORE_HOOKS && !defined(RECOMP_CHECK_CALL_FACTS)
#if __has_builtin(__builtin_assume_separate_storage)
__builtin_assume_separate_storage(c, arena_);
#endif
#endif
"""
BUSY = frozenset("""
00518000 00988000 009f8000 00a00000 00a20000 00a48000
00a58000 00a98000 00aa0000 00ad8000 00af8000 00b30000
00b40000 00b48000 00b90000 00b98000 00ba0000 00ba8000
00bb0000 00bb8000 00bc8000 00bd0000 00be8000 00bf0000
""".split())


def arena_hint(source):
    if SEPARATE in source or not source.count(ARENA):
        raise ValueError("Unexpected Fable guest arena prologue")
    return source.replace(ARENA, ARENA + SEPARATE)


def separate_arenas(directory):
    count = 0
    for unit in sorted(BUSY):
        path = directory / f"chunk_{unit}_15.c"
        data = path.read_bytes()
        path.write_bytes(arena_hint(data))
        count += data.count(ARENA)
    return count


def lower(path):
    source = path.read_bytes()
    if b'"PREFETCH' not in source:
        return 0
    result, count = HINT.subn(rb'/* \1 is a cache hint. */', source)
    if count:
        path.write_bytes(result)
    return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--translation', type=Path, help='pinned translation request for format hints')
    args = parser.parse_args()
    print('Lowered', sum(lower(p) for p in args.directory.glob('chunk_*.c')), 'x86 cache hints.')
    if args.translation:
        import format_hints
        import texture_hints
        request = json.loads(args.translation.read_text())
        format_hints.apply(args.directory, request['exe'])
        print('Checked and indexed Fable format lookup in both generated variants.')
        texture_hints.apply(args.directory, request['exe'])
        print('Checked the Steam texture level size calculation.')
        print('Guest arena separation hints:', separate_arenas(args.directory))
