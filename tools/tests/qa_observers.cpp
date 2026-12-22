// Link only the profile overrides, supplying six different bodies. Each entry
// must preserve the identity, the number of calls and the result of its body.
#include "x86.h"
#include "microthread.h"
#include <cassert>

namespace {
uint32_t expected, observations, bodies;
X86 state{};
void body(X86 *cpu, uint32_t pc) {
    assert(cpu == &state && expected == pc);
    ++bodies;
    cpu->r[R_EAX] = pc;
}
}

extern "C" {
void fn_00416670(X86 *c) { body(c, 0x00416670); }
void fn_00487dc0(X86 *c) { body(c, 0x00487dc0); }
void fn_00487dd0(X86 *c) { body(c, 0x00487dd0); }
void fn_008c7f00(X86 *c) { body(c, 0x008c7f00); }
void fn_008c8380(X86 *c) { body(c, 0x008c8380); }
void fn_008c87a0(X86 *c) { body(c, 0x008c87a0); }
void fable_qa_package(X86 *c, void (*run)(X86 *)) {
    assert(expected == 0x00416670);
    ++observations;
    run(c);
}
void fable_qa_player(X86 *c, void (*run)(X86 *)) {
    assert(expected == 0x00487dc0 || expected == 0x00487dd0);
    ++observations;
    run(c);
}
void fable_qa_action(X86 *c, void (*run)(X86 *), uint32_t pc) {
    assert(pc == expected && pc >= 0x008c7f00);
    ++observations;
    run(c);
}
void FN_00416670(X86 *);
void FN_00487dc0(X86 *);
void FN_00487dd0(X86 *);
void FN_008c7f00(X86 *);
void FN_008c8380(X86 *);
void FN_008c87a0(X86 *);
}

int main() {
    const struct {uint32_t addr; void (*entry)(X86 *);} cases[] = {
        {0x00416670, FN_00416670}, {0x00487dc0, FN_00487dc0},
        {0x00487dd0, FN_00487dd0}, {0x008c7f00, FN_008c7f00},
        {0x008c8380, FN_008c8380}, {0x008c87a0, FN_008c87a0},
    };
    for (auto item : cases) {
        bodies = observations = 0;
        expected = item.addr;
        item.entry(&state);
        assert(bodies == 1 && observations == 1 && state.r[R_EAX] == item.addr);
    }
}
