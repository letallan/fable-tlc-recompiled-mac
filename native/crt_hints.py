"""Specialize the two single-import paths of the pinned VC7.1 heap."""
from pathlib import Path
import hashlib
import sys

CHUNK = "chunk_7c340000_15.c"
FINGERPRINTS = {
    "7c341669": "5faf46c522747a56abfc40a651791db00e96156c40095b7093a36e626913134a",
    "7c342151": "2048cc4180425c8382cbafdb4f078d3b3d7c08a46eb8fc156cd95af1dde310c9",
    "7c34230b": "6a303da75fd10bdba5547eea8c1637030311f9bc14ec8d7701e15c91d1dba140",
    "7c342346": "e75f957099fcb04158286df349a21960569aa50314e9ba74097e432bb53ee10b",
}
ENABLED = b"#if !RECOMP_STORE_HOOKS && !defined(RECOMP_CHECK_CALL_FACTS) && !defined(RECOMP_OVERRIDE_HEADER)\n"
HELPER = ENABLED + b"""extern int fable_plain_heap_import(X86 *, uint32_t, int);
RECOMP_HOT_INLINE int fable_crt_heap_call(X86 *c, int release) {
    // Every possible fallback precedes the first store. Keep the two
    // normal guest calls on any scheduler, hook or exception boundary.
    const uint32_t sp = c->r[R_ESP], fs = c->fs_base;
    if (recomp_slow_routes || recomp_profile_enabled || recomp_hooks_ever ||
        recomp_frame_watch || recomp_observe_on || g_store_hook ||
        c->dynamic_return_count || c->checkpoint_countdown < RECOMP_IMPORT_CHECKPOINT_COST + 2u ||
        sp < 0x0e000000u + 72u || sp > GUEST_STACK_TOP - 8u ||
        fs != GUEST_TEB_BASE)
        return 0;
    uint8_t *mem = g_mem;
    const uint32_t arg = recomp_rd32_(mem, sp + 4u);
    if (!arg || recomp_rd32_(mem, 0x7c38c948u) != 1u)
        return 0;
    const uint32_t import = recomp_rd32_(mem, release ? 0x7c37a080u : 0x7c37a07cu);
    if (!fable_plain_heap_import(c, import, release))
        return 0;

    // Retain the guest exception record, the saved registers, all stack
    // spills and the real import. The two verified shims cannot call
    // guest code or unwind, so they need no new host setjmp checkpoint.
    const uint32_t prev = recomp_rd32_(mem, fs);
    const uint32_t regs = sp - (release ? 56u : 48u);
    const uint32_t next = release ? 0x7c34218au : 0x7c3416b3u;
    const uint32_t saved[] = {
        prev, 0x7c34240du, release ? 0x7c37a3a8u : 0x7c37a2a8u,
        0xffffffffu, c->r[R_EBP]
    };
    const uint32_t call[] = {
        next, recomp_rd32_(mem, 0x7c38c944u), 0, arg,
        c->r[R_EDI], c->r[R_ESI], c->r[R_EBX]
    };
    RECOMP_BITCOPY(mem + sp - 20u, saved, sizeof saved);
    recomp_wr32_(mem, sp - 28u, regs);
    RECOMP_BITCOPY(mem + regs - 16u, call, sizeof call);
    recomp_wr32_(mem, fs, sp - 20u);
    c->r[R_EAX] = 1u;
    c->r[R_EBP] = sp - 4u;
    c->r[R_ESI] = arg;
    c->r[R_ESP] = regs - 16u;
    c->eip = release ? 0x7c342184u : 0x7c3416adu;
    // The final comparison is 1 - 2 for free and 1 - 1 for allocation.
    x86_cc_drop(c);
    c->eflags_cf = c->eflags_af = c->eflags_sf = release;
    c->eflags_zf = !release;
    c->eflags_pf = 1;
    c->eflags_of = 0;
    --c->checkpoint_countdown;
    recomp_icall_host(c, import, c->eip);
    --c->checkpoint_countdown;
    recomp_wr32_(mem, fs, prev);
    const uint32_t resume = next + 5u;
    recomp_wr32_(mem, regs - 4u, resume);
    recomp_wr32_(mem, sp - 4u, resume);
    c->r[R_EBP] = saved[4];
    c->r[R_ESI] = call[5];
    c->r[R_ECX] = resume;
    c->r[R_ESP] = sp + 4u;
    c->eip = recomp_rd32_(mem, sp);
    return 1;
}
#endif
"""


def routine(source, key):
    marker = b"/* FUN_" + key.encode() + b" "
    if source.count(marker) != 1:
        raise ValueError(f"Expected a single CRT routine at {key}")
    start = source.index(marker)
    return source[start:source.index(b"\n/* ", start + 1)]


def entries():
    for index, key in enumerate(("7c341669", "7c342151")):
        signature = f"void raw_{key}(X86 *c) {{".encode()
        entry = (b"\n" + ENABLED +
                 f"    if (fable_crt_heap_call(c, {index})) {{ recomp_return_fast_(c); return; }}\n".encode() +
                 b"#endif\n   ")
        yield signature, (HELPER if not index else b"") + signature + entry


def specialize(source):
    for key, expected in FINGERPRINTS.items():
        if hashlib.sha256(routine(source, key)).hexdigest() != expected:
            raise ValueError(f"Unexpected VC7.1 translation at {key}")
    for original, updated in entries():
        if source.count(original) != 1:
            raise ValueError(f"Missing CRT entry {original!r}")
        source = source.replace(original, updated)
    return source


def apply(directory):
    path = directory / CHUNK
    path.write_bytes(specialize(path.read_bytes()))


if __name__ == "__main__":
    apply(Path(sys.argv[1]))
