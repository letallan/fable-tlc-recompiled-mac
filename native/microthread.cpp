// The Steam EXE copies suspended x86 stacks itself. Pair each of them with
// a native stack so an AOT C caller resumes the matching C invocation.
#define _DARWIN_C_SOURCE
#define _XOPEN_SOURCE 600
#include <sys/mman.h>
#include <ucontext.h>
#include <unistd.h>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <unordered_map>
#include "x86.h"

#include "fiber_runtime.h"

namespace {
constexpr uint32_t current_microthread = 0x013ca894;
constexpr uint32_t saved_esp = 0x013ca898;
constexpr uint32_t resume_from_scheduler = 0x009d882b;
constexpr uint32_t finished_trampoline = 0x009d86a5;
constexpr uint32_t microthread_info_vtable = 0x0129b938;

[[noreturn]] void fail(const char *msg) {
    std::fprintf(stderr, "Fable MicroThread: %s\n", msg);
    std::abort();
}
struct Context {
    ucontext_t machine{};
    void *runtime = nullptr;
    void *mapping = MAP_FAILED;
    size_t mapping_size = 0;
    X86 *cpu = nullptr;
    Context *parent = nullptr;
    bool finished = false;

    ~Context() {
        recomp_fiber_runtime_dispose(runtime);
        if (mapping != MAP_FAILED) munmap(mapping, mapping_size);
    }
};
thread_local Context main_context;
thread_local Context *running = &main_context;
thread_local std::unordered_map<uint32_t, std::shared_ptr<Context>> fibers;

// Preserve FS:[0] and the four nonvolatile x86 registers in exactly the
// order of MicroThreadSleep. Its RET selects the destination continuation.
void exchange_guest_stacks(X86 *cpu) {
    uint32_t sp = cpu->r[R_ESP];
    for (unsigned reg : {R_EBX, R_EBP, R_ESI, R_EDI}) {
        sp -= 4;
        wr32(sp, cpu->r[reg]);
    }
    sp -= 4;
    wr32(sp, rd32(cpu->fs_base));
    uint32_t next = rd32(saved_esp);
    wr32(saved_esp, sp);
    cpu->r[R_EAX] = rd32(next);
    wr32(cpu->fs_base, cpu->r[R_EAX]);
    for (unsigned reg : {R_EDI, R_ESI, R_EBP, R_EBX}) {
        next += 4;
        cpu->r[reg] = rd32(next);
    }
    cpu->eip = rd32(next + 4);
    cpu->r[R_ESP] = next + 8;
}

void transfer(X86 *cpu, Context &to) {
    Context &from = *running;
    if (&from == &to) fail("recursive context switch");
    from.runtime = recomp_fiber_runtime_swap(cpu, to.runtime);
    to.runtime = nullptr;
    running = &to;
    if (swapcontext(&from.machine, &to.machine) == -1) fail("swapcontext failed");
}
void start() {
    X86 *cpu = running->cpu;
    // The guest entry returns to the completion trampoline prepared by
    // CreateMicroThread. That trampoline releases the guest job and yields.
    for (;;) recomp_run(cpu, cpu->eip);
}
void initialize(Context &context, X86 *cpu) {
    constexpr size_t stack_size = 8 * 1024 * 1024;
    const long page_size = sysconf(_SC_PAGESIZE);
    if (page_size <= 0) fail("could not determine the VM page size");
    const size_t page = static_cast<size_t>(page_size);
    context.mapping_size = stack_size + 2 * page;
    context.mapping = mmap(nullptr, context.mapping_size, PROT_NONE,
                           MAP_ANON | MAP_PRIVATE, -1, 0);
    if (context.mapping == MAP_FAILED) fail("could not reserve a native stack");
    auto *stack = static_cast<char *>(context.mapping) + page;
    if (mprotect(stack, stack_size, PROT_READ | PROT_WRITE) != 0 ||
        getcontext(&context.machine) == -1) fail("could not initialize a native stack");
    context.machine.uc_stack.ss_sp = stack;
    context.machine.uc_stack.ss_size = stack_size;
    context.machine.uc_stack.ss_flags = 0;
    context.machine.uc_link = nullptr;
    context.cpu = cpu;
    makecontext(&context.machine, start, 0);
}
} // namespace

extern "C" void fable_switch_microthread(X86 *cpu) {
    const uint32_t origin = rd32(cpu->r[R_ESP]);
    const uint32_t id = rd32(current_microthread);
    exchange_guest_stacks(cpu);
    if (origin == resume_from_scheduler) {
        auto &slot = fibers[id];
        if (!slot) {
            slot = std::make_shared<Context>();
            initialize(*slot, cpu);
        }
        // Keep the live stack mapped even if the guest deletes the job while
        // its native frames are executing.
        const auto child = slot;
        child->parent = running;
        transfer(cpu, *child);
        if (child->finished) {
            const auto current = fibers.find(id);
            if (current != fibers.end() && current->second == child) fibers.erase(current);
        }
    } else {
        if (!running->parent) fail("yield outside an active guest MicroThread");
        running->finished = origin == finished_trampoline;
        transfer(cpu, *running->parent);
    }
    if (cpu->eip != origin) fail("guest and native continuations disagree after resume");
}

// The original Restart implementation deletes a suspended job and constructs
// a new guest stack. The allocator can immediately reuse its address.
extern "C" void raw_009d8710(X86 *cpu);
extern "C" void raw_009d88b0(X86 *cpu);

extern "C" void fable_create_microthread(X86 *cpu) {
    const uint32_t return_address = rd32(cpu->r[R_ESP]);
    raw_009d8710(cpu);
    if (cpu->eip == return_address && cpu->r[R_EAX])
        fibers.erase(cpu->r[R_EAX]);
}

extern "C" void fable_delete_microthread(X86 *cpu) {
    const uint32_t receiver = cpu->r[R_ECX];
    // MSVC shares this scalar deleting destructor with several unrelated types.
    if (rd32(receiver) == microthread_info_vtable) fibers.erase(receiver);
    raw_009d88b0(cpu);
}
