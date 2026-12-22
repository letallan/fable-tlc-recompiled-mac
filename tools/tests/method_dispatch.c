// Compile with the patched kit/runtime headers and the Fable memory map.
#include "x86.h"
#include <assert.h>
#include <stdio.h>

static unsigned shims, guest_calls, misses;
static uint32_t count;
uint64_t recomp_import_calls;
uint8_t recomp_observe_on;
RecompHostSlot recomp_host_slots[1] = {{GUEST_SHIM_BASE, &count}};
static void method(X86 *cpu) {
    assert(cpu->eip == 0x401004 && cpu->r[R_ESP] == 0x10000);
    ++shims;
}
static void guest(X86 *cpu) {
    assert(cpu->r[R_ESP] == 0x10010);
    ++guest_calls;
}
static const RecompDispatchEntry entries[] = {{0x410000, 0, guest}};
const RecompDispatchTable recomp_dispatch = {entries, 0x410000, 1, 0, 0, 1};
void recomp_execution_checkpoint_due(X86 *cpu) { (void)cpu; assert(0); }
void recomp_icall_miss(X86 *cpu, uint32_t target, uint32_t site) {
    (void)cpu;
    assert(site == 0x401000 && (target == 1 || target == GUEST_SHIM_BASE ||
                              target == GUEST_SHIM_BASE + GUEST_SHIM_STRIDE));
    ++misses;
}
static void call(X86 *cpu, uint32_t target) {
    recomp_icall_method(cpu, target, 0x401000, 0x401004, 0, 16, method);
}
int main(void) {
    X86 cpu = {0};
    cpu.r[R_ESP] = 0x10000;
    cpu.checkpoint_countdown = 100;
    call(&cpu, GUEST_SHIM_BASE);
    assert(cpu.r[R_ESP] == 0x10010 && cpu.eip == 0x401004);
    call(&cpu, 0x410000);
    call(&cpu, GUEST_SHIM_BASE + GUEST_SHIM_STRIDE);
    recomp_host_slots[0].tramp = 1;
    call(&cpu, GUEST_SHIM_BASE);
    call(&cpu, 1);
    assert(count == 1 && shims == 1 && recomp_import_calls == 1);
    assert(cpu.checkpoint_countdown == 100 - RECOMP_IMPORT_CHECKPOINT_COST);
    assert(guest_calls == 1 && misses == 3 && cpu.r[R_ESP] == 0x10010);
    puts("D3D9 guarded dispatch and fallback passed");
    return 0;
}
