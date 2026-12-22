// Optional observers for the pinned Steam translation. Calling fn_* runs the
// original body without re-entering our own stable entry or a second dispatch.
#include "x86.h"

extern "C" {
using Body = void (*)(X86 *);
void fable_qa_package(X86 *, Body);
void fable_qa_player(X86 *, Body);
void fable_qa_action(X86 *, Body, uint32_t);

void fn_00416670(X86 *);
void fn_00487dc0(X86 *);
void fn_00487dd0(X86 *);
void fn_008c7f00(X86 *);
void fn_008c8380(X86 *);
void fn_008c87a0(X86 *);

void fable_observe_package(X86 *cpu) { fable_qa_package(cpu, fn_00416670); }
void fable_observe_player_a(X86 *cpu) { fable_qa_player(cpu, fn_00487dc0); }
void fable_observe_player_b(X86 *cpu) { fable_qa_player(cpu, fn_00487dd0); }
void fable_observe_attack_a(X86 *cpu) { fable_qa_action(cpu, fn_008c7f00, 0x008c7f00u); }
void fable_observe_attack_b(X86 *cpu) { fable_qa_action(cpu, fn_008c8380, 0x008c8380u); }
void fable_observe_attack_c(X86 *cpu) { fable_qa_action(cpu, fn_008c87a0, 0x008c87a0u); }
}
