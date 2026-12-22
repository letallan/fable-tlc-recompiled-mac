#pragma once
#define FN_009d8650 fable_switch_microthread
#define FN_009d8710 fable_create_microthread
#define FN_009d88b0 fable_delete_microthread

// Preserve each original call, including its return value. The opt-in
// benchmark observes these entries without changing global dispatch.
#define FN_00416670 fable_observe_package
#define FN_00487dc0 fable_observe_player_a
#define FN_00487dd0 fable_observe_player_b
#define FN_008c7f00 fable_observe_attack_a
#define FN_008c8380 fable_observe_attack_b
#define FN_008c87a0 fable_observe_attack_c
