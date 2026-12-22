"""Guard the common GetLevelByteLength(0) path in the pinned AOT translation."""
import hashlib
import format_hints as fmt

FINGERPRINT = "d4424b7ee1c682cf083e961215d2bf0b324581fb60ad5eac86e0b87800080366"
START = b"void raw_009f9e80(X86 *c) {\n"
END = b"void fn_009f9e80("
ENTRY = b"""#if !RECOMP_STORE_HOOKS && !defined(RECOMP_CHECK_CALL_FACTS)
    if (fable_texture_bytes0(c)) {
        recomp_return_fast_(c);
        return;
    }
#endif
"""
HELPER = b"""#if !RECOMP_STORE_HOOKS && !defined(RECOMP_CHECK_CALL_FACTS)
extern const uint32_t *fable_cached_surface0(uint32_t, uint32_t);
RECOMP_HOT_INLINE int fable_texture_bytes0(X86 *c) {
    // The pinned routine queries level n and level 0. Fuse only n == 0,
    // a cached D3D9 descriptor and two direct, unobserved format lookups.
    // Fall through before the first side effect on a checkpoint or miss.
    const uint32_t charge = RECOMP_IMPORT_CHECKPOINT_COST * 2u + 2u;
    if (recomp_slow_routes || recomp_hooks_ever || recomp_observe_on ||
        recomp_frame_watch || g_store_hook || !call_ready_009e3830 ||
        !call_ready_009e3820 || c->checkpoint_countdown < charge)
        return 0;
    const uint32_t sp = c->r[R_ESP], self = c->r[R_ECX];
    // Require a guest thread stack disjoint from the PE and all objects.
    if (sp < 0x0e000000u + 84u || sp > GUEST_STACK_TOP - 8u ||
        self < GUEST_HEAP_BASE || self > GUEST_HEAP_END - 4u)
        return 0;
    uint8_t *mem = g_mem;
    if (recomp_rd32_(mem, sp + 4u) != 0)
        return 0;
    RecompHostSlot *slot = &recomp_host_slots[41];
    if (slot->tramp - GUEST_SHIM_BASE >= GUEST_SHIM_END - GUEST_SHIM_BASE)
        return 0;
    const uint32_t texture = recomp_rd32_(mem, self);
    const uint32_t *desc = fable_cached_surface0(texture, slot->tramp);
    if (!desc)
        return 0;
    static const uint8_t slots[128] = {SLOT_TABLE};
    const uint32_t index = slots[(desc[0] * MULTIPLIER) >> 25];
    const uint32_t record = TABLE_START + index * RECORD_SIZE;
    if (recomp_rd32_(mem, record) != desc[0])
        return 0;
    const uint32_t bits = recomp_rd32_(mem, record + 8u);

    // Keep both descriptor copies and all guest stack spills, including
    // the two helper return addresses, saved registers and reused argument.
    const uint32_t spills[] = {c->r[R_EDI], texture, 0x009f9eb5u, 0x009f9ebeu, c->r[R_ESI]};
    RECOMP_BITCOPY(mem + sp - 84u, spills, sizeof spills);
    RECOMP_BITCOPY(mem + sp - 64u, desc, 32);
    RECOMP_BITCOPY(mem + sp - 32u, desc, 32);
    recomp_wr32_(mem, sp + 4u, index);
    c->checkpoint_countdown -= charge;
    *slot->calls += 2u;
    recomp_import_calls += 2u;
    // x86 IMUL keeps the low 32 bits. ADD ESP,64 supplies the final flags.
    c->r[R_EAX] = (bits * desc[7] * desc[6]) >> 3;
    c->r[R_ECX] = sp + 4u;
    c->r[R_EDX] = index;
    c->r[R_ESP] = sp + 8u;
    c->eip = recomp_rd32_(mem, sp);
    c->cc_op = X86_CC_ADD;
    c->cc_size = 4;
    c->cc_mask = 0x3f;
    c->cc_carry = 0;
    c->cc_a = sp - 64u;
    c->cc_b = 64u;
    c->cc_res = sp;
    return 1;
}
#endif
"""


def helper(values):
    return (HELPER.replace(b"SLOT_TABLE", ",".join(map(str, fmt.index_table(values))).encode())
            .replace(b"MULTIPLIER", f"0x{fmt.MULTIPLIER:08x}u".encode())
            .replace(b"TABLE_START", f"0x{fmt.TABLE:08x}u".encode())
            .replace(b"RECORD_SIZE", f"{fmt.STRIDE}u".encode()))


def specialize(source, values):
    if source.count(START) != 1 or source.count(END) != 1:
        raise ValueError("Expected one level size calculation")
    original = source[source.index(START):source.index(END)]
    if hashlib.sha256(original).hexdigest() != FINGERPRINT:
        raise ValueError("Unrecognized Steam level size calculation")
    return source.replace(START, helper(values) + START + ENTRY)


def apply(directory, exe):
    chunk = directory / "chunk_009f8000_15.c"
    chunk.write_bytes(specialize(chunk.read_bytes(), fmt.formats(exe)))
