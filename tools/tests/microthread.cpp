// xcrun clang++ -std=c++17 -arch arm64 -DRECOMP_STORE_HOOKS=0 -Ibuild/toolkit/kit/runtime \
//   native/microthread.cpp tools/tests/microthread.cpp -o build/test-microthread
// Exercise the guest stack exchange and the lifetime of the paired native stacks.
#include "fiber_runtime.h"
#include <array>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <sys/mman.h>

extern "C" void fable_switch_microthread(X86 *);
extern "C" void fable_create_microthread(X86 *);
extern "C" void fable_delete_microthread(X86 *);
uint8_t *g_mem;

namespace {
constexpr uint32_t task_address = 0x013ca894;
constexpr uint32_t stack_address = 0x013ca898;
constexpr uint32_t job_entry = 0x00400050;
constexpr uint32_t scheduler_return = 0x009d882b;
constexpr uint32_t job_complete = 0x009d86a5;
constexpr uint32_t job_yield = 0x00a44698;
constexpr uint32_t scheduler_stack = 0x01000000;
constexpr uint32_t task_base = 0x2000;
constexpr uint32_t job_vtable = 0x0129b938;
constexpr std::array<unsigned, 4> nonvolatile{R_EBX, R_EBP, R_ESI, R_EDI};
int scheduler_state;
int *active_state = &scheduler_state;
unsigned allocated = 0;
unsigned disposed = 0;
std::array<unsigned, 3> visits{};
unsigned guest_creates = 0, guest_deletes = 0;
bool delete_during_entry = false;

void push_return(X86 *cpu, uint32_t address) {
    cpu->r[R_ESP] -= 4;
    wr32(cpu->r[R_ESP], address);
}
}

// Stand-ins for the original x86 constructor and scalar deleting destructor.
extern "C" void raw_009d8710(X86 *cpu) {
    ++guest_creates;
    cpu->r[R_EAX] = task_base + 32;
    cpu->eip = rd32(cpu->r[R_ESP]);
    cpu->r[R_ESP] += 4;
}
extern "C" void raw_009d88b0(X86 *cpu) {
    ++guest_deletes;
    cpu->eip = rd32(cpu->r[R_ESP]);
    cpu->r[R_ESP] += 8;
}

void delete_guest(X86 &cpu, uint32_t id) {
    cpu.r[R_ECX] = id;
    push_return(&cpu, 1);
    push_return(&cpu, 0x1234);
    fable_delete_microthread(&cpu);
    assert(cpu.eip == 0x1234);
}

extern "C" void *recomp_fiber_runtime_swap(X86 *, void *next) {
    int *old = active_state;
    active_state = static_cast<int *>(next);
    if (!active_state) {
        active_state = new int{};
        ++allocated;
    }
    return old;
}

extern "C" void recomp_fiber_runtime_dispose(void *saved) {
    if (saved && saved != &scheduler_state) {
        assert(saved != active_state);
        delete static_cast<int *>(saved);
        ++disposed;
    }
}

extern "C" void recomp_run(X86 *cpu, uint32_t address) {
    assert(address == job_entry && active_state != &scheduler_state);
    const uint32_t id = (rd32(task_address) - task_base) / 32;
    *active_state = static_cast<int>(id);
    if (delete_during_entry) delete_guest(*cpu, rd32(task_address));
    for (unsigned step = 0; step < 3; ++step) {
        const uint32_t pattern = (id << 16) | (step << 8);
        for (auto reg : nonvolatile) cpu->r[reg] = pattern + reg;
        wr32(cpu->fs_base, pattern);
        ++visits.at(id);
        push_return(cpu, step == 2 ? job_complete : job_yield);
        fable_switch_microthread(cpu);
        assert(step != 2);
        assert(*active_state == static_cast<int>(id) && rd32(cpu->fs_base) == pattern);
        for (auto reg : nonvolatile) assert(cpu->r[reg] == pattern + reg);
    }
    std::abort();
}

int main() {
    constexpr size_t memory_size = 32 * 1024 * 1024;
    g_mem = static_cast<uint8_t *>(mmap(nullptr, memory_size, PROT_READ | PROT_WRITE,
                                        MAP_PRIVATE | MAP_ANON, -1, 0));
    assert(g_mem != MAP_FAILED);
    X86 cpu{};
    cpu.fs_base = 0x1000;
    cpu.r[R_ESP] = scheduler_stack;
    // Repeat with the same IDs to catch a completed native context being reused.
    for (unsigned round = 0; round < 2; ++round) {
        std::array<uint32_t, 3> stacks{0, 0x011ac000, 0x011cc000};
        for (unsigned id = 1; id <= 2; ++id) wr32(stacks[id] + 20, job_entry);
        for (unsigned step = 0; step < 3; ++step) {
            for (unsigned id = 1; id <= 2; ++id) {
                wr32(stack_address, stacks[id]);
                wr32(task_address, task_base + 32 * id);
                for (auto reg : nonvolatile) cpu.r[reg] = 0xf0000000 + reg;
                wr32(cpu.fs_base, 0xffff0000);
                push_return(&cpu, scheduler_return);
                fable_switch_microthread(&cpu);
                stacks[id] = rd32(stack_address);
                assert(cpu.eip == scheduler_return && cpu.r[R_ESP] == scheduler_stack);
                assert(visits[id] == 3 * round + step + 1);
                assert(active_state == &scheduler_state && rd32(cpu.fs_base) == 0xffff0000);
                for (auto reg : nonvolatile) assert(cpu.r[reg] == 0xf0000000 + reg);
            }
        }
        assert(disposed == allocated && allocated == 2 * (round + 1));
    }
    // Real Restart destroys a still-suspended job, then reuses exactly its ID
    // for a freshly initialized guest stack.
    const uint32_t receiver = task_base + 32;
    const auto start_job = [&]() {
        const uint32_t sp = 0x011ac000;
        wr32(sp + 20, job_entry);
        wr32(stack_address, sp);
        wr32(task_address, receiver);
        push_return(&cpu, scheduler_return);
        fable_switch_microthread(&cpu);
        assert(cpu.eip == scheduler_return && cpu.r[R_ESP] == scheduler_stack);
    };
    start_job();
    wr32(receiver, 0x12345678);
    delete_guest(cpu, receiver);
    assert(disposed == 4); // unrelated type with a shared guest destructor
    wr32(receiver, job_vtable);
    delete_guest(cpu, receiver);
    assert(disposed == 5 && guest_deletes == 2);
    start_job();
    push_return(&cpu, 0x4321);
    fable_create_microthread(&cpu);
    assert(guest_creates == 1 && cpu.eip == 0x4321 && disposed == 6);
    delete_during_entry = true;
    start_job();
    assert(disposed == 7 && allocated == 7 && guest_deletes == 3);
    munmap(g_mem, memory_size);
    puts("Fable MicroThread passed interleaving, cancellation, active deletion, and task ID reuse");
}
