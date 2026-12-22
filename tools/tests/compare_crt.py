"""Compare the specialized VC7.1 paths with the local original translation."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "native"))
import crt_hints as crt


def compare(root):
    source = (root / "recomp/gen/aux-msvcr71" / crt.CHUNK).read_bytes()
    for original, updated in crt.entries():
        source = source.replace(updated, original)
    crt.specialize(source)
    parts = [crt.routine(source, key) for key in crt.FINGERPRINTS]
    helpers = source[source.index(b"RECOMP_HOT_INLINE uint32_t recomp_rd32_"):
                     source.index(b"RECOMP_HOT_INLINE uint64_t recomp_rd64_")]
    harness = r"""
#include "x86.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
uint8_t *g_mem;
uint8_t recomp_slow_routes, recomp_hooks_ever, recomp_observe_on;
uint32_t recomp_frame_watch, g_store_hook;
const int recomp_profile_enabled = 0;
const RecompDispatchTable recomp_dispatch = {0};

typedef struct State {
    X86 cpu;
    uint8_t stack[120];
    uint32_t chain;
} State;
static uint32_t start, result, target, calls, allow = 1;
static State at_import;
static void capture(State *dst, X86 *c) {
    dst->cpu = *c;
    x86_cc_settle(&dst->cpu);
    x86_cc_canonicalize(&dst->cpu);
    memcpy(dst->stack, g_mem + start - 96, sizeof dst->stack);
    dst->chain = rd32(GUEST_TEB_BASE);
}
int fable_plain_heap_import(X86 *c, uint32_t address, int release) {
    return allow && address == GUEST_SHIM_BASE + 16 * (1 + release);
}
bool imports_dispatch(X86 *c, uint32_t address) {
    assert(address == target && ++calls == 1);
    capture(&at_import, c);
    recomp_execution_checkpoint_charge(c, RECOMP_IMPORT_CHECKPOINT_COST);
    c->eip = rd32(c->r[R_ESP]);
    c->r[R_ESP] += 16;
    c->r[R_EAX] = result;
    return true;
}
void recomp_icall_miss(X86 *c, uint32_t dst, uint32_t site) {
    assert(site == c->eip && imports_dispatch(c, dst));
}
void recomp_shim_call(X86 *c, uint32_t dst) { abort(); }
void recomp_icall_slow(X86 *c, uint32_t dst, uint32_t site) { abort(); }
void recomp_execution_checkpoint_due(X86 *c) { abort(); }
static inline void recomp_return_fast_(X86 *c) {}
#define recomp_return_slow_(c) abort()
#define recomp_return_resume(c,site,expected,target) abort()
static inline void recomp_seh_frame_call_(X86 *c, void (*next)(X86 *), int adopt) { next(c); }
static inline uint64_t recomp_seh_frame_mark(X86 *c) { return 0; }
static inline void recomp_seh_frame_orphan(X86 *c, uint64_t mark) {}
static inline void recomp_seh_frame_leave(X86 *c) {}
void raw_7c34230b(X86 *c);
void raw_7c342346(X86 *c);
static inline void dispatch(X86 *c, uint32_t dst) {
    recomp_execution_checkpoint(c);
    switch (dst) {
    case 0x7c34230b: raw_7c34230b(c); break;
    case 0x7c342346: raw_7c342346(c); break;
    default: abort();
    }
}
#define CALL_RAW(addr) dispatch(c, 0x##addr)
HELPERS
BODIES
FAST_HELPER
static uint32_t seq = 0x814586a1;
static uint32_t rnd(void) { seq = seq * 1664525u + 1013904223u; return seq; }
static void identical(State *a, State *b, const char *label) {
    if (memcmp(a, b, sizeof *a) == 0) return;
    fprintf(stderr, "%s diff. CPU %lu bytes, stack 120 bytes, chain 4 bytes\n",
            label, sizeof(X86));
    for (size_t i = 0; i < sizeof *a; ++i) {
        uint8_t x = ((uint8_t *)a)[i], y = ((uint8_t *)b)[i];
        if (x != y) fprintf(stderr, "%zu %02x -> %02x\n", i, x, y);
    }
    abort();
}
static void check(int release, unsigned i) {
    X86 initial = {0};
    for (int j = 0; j < 8; ++j) initial.r[j] = rnd();
    initial.eflags_zf = rnd() & 1;
    initial.eflags_cf = rnd() & 1;
    initial.eflags_df = rnd() & 1;
    initial.cc_op = X86_CC_ADD;
    initial.cc_size = 4;
    initial.cc_mask = 0x3f;
    initial.cc_a = rnd();
    initial.cc_b = rnd();
    initial.cc_res = initial.cc_a + initial.cc_b;
    initial.fs_base = GUEST_TEB_BASE;
    initial.checkpoint_countdown = RECOMP_IMPORT_CHECKPOINT_COST + 2 + i;
    initial.eip = release ? 0x7c342151 : 0x7c341669;
    initial.r[R_ESP] = start = 0x0ef00a00 + (rnd() >> 24);
    target = GUEST_SHIM_BASE + 16 * (1 + release);
    wr32(release ? 0x7c37a080 : 0x7c37a07c, target);
    wr32(0x7c38c944, rnd());
    wr32(0x7c38c948, 1);
    result = i % 3 ? (release ? 1 : rnd()) : 0;
    uint32_t arg = rnd() | 1, chain = rnd(), ret = rnd();
    State ref = {0}, seen = {0}, original = {0};
    for (unsigned mode = 0; mode < 2; ++mode) {
        X86 c = initial;
        memset(g_mem + start - 96, i & 255, 120);
        wr32(start, ret);
        wr32(start + 4, arg);
        wr32(GUEST_TEB_BASE, chain);
        calls = 0;
        if (mode == 0) {
            if (release) raw_7c342151(&c); else raw_7c341669(&c);
            capture(&ref, &c);
            original = at_import;
            assert(calls == 1 && ref.chain == chain && ref.cpu.eip == ret);
        } else {
            assert(fable_crt_heap_call(&c, release) && calls == 1);
            identical(&original, &at_import, "at import");
            capture(&seen, &c);
            identical(&ref, &seen, "on return");
        }
    }
    // A guard must decline the path before changing anything.
    for (int k = 0; k < 13; ++k) {
        X86 c = initial;
        wr32(0x7c38c948, 1); wr32(start + 4, arg);
        allow = 1;
        switch (k) {
        case 0: c.checkpoint_countdown = RECOMP_IMPORT_CHECKPOINT_COST + 1; break;
        case 1: c.fs_base = 0; break;
        case 2: c.r[R_ESP] = 0x0e000047u; break;
        case 3: c.r[R_ESP] = GUEST_STACK_TOP - 7u; break;
        case 4: c.dynamic_return_count = 1; break;
        case 5: wr32(0x7c38c948, 2); break;
        case 6: wr32(start + 4, 0); break;
        case 7: allow = 0; break;
        case 8: recomp_slow_routes = 1; break;
        case 9: recomp_observe_on = 1; break;
        case 10: recomp_hooks_ever = 1; break;
        case 11: recomp_frame_watch = 1; break;
        case 12: g_store_hook = 1; break;
        }
        capture(&ref, &c);
        calls = 0;
        assert(!fable_crt_heap_call(&c, release) && !calls);
        capture(&seen, &c);
        identical(&ref, &seen, "fallback");
        recomp_slow_routes = recomp_observe_on = recomp_hooks_ever = 0;
        recomp_frame_watch = g_store_hook = 0;
    }
}
int main(void) {
    g_mem = calloc(GUEST_SIZE, 1);
    assert(g_mem);
    for (int release = 0; release < 2; ++release)
        for (unsigned i = 0; i < 8192; ++i) check(release, i);
    printf("Matched 16384 CRT calls at entry to the import and on return, 13 guards per call\n");
    free(g_mem);
}
"""
    harness = (harness.replace("HELPERS", helpers.decode()).replace("BODIES", b"\n".join(parts).decode())
               .replace("FAST_HELPER", crt.HELPER.decode()))
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        path = Path(tmp) / "check.c"
        path.write_text(harness)
        binary = Path(tmp) / "check"
        subprocess.run(["clang", "-O2", "-std=c11", "-DRECOMP_STORE_HOOKS=0",
                        "-DGUEST_HEAP_BASE=0x10000000u", "-DGUEST_HEAP_END=0x7c340000u",
                        "-DGUEST_SIZE=0x80000000u", "-I", root / "toolkit/kit/runtime",
                        path, "-o", binary], check=True)
        subprocess.run([binary], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-root", type=Path, required=True)
    compare(parser.parse_args().build_root)
