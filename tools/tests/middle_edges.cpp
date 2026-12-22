#include "dx/host_api.h"
#include "dx/middle_button.h"
#include "host/input.h"

#include <cassert>
#include <cstdio>
#include <vector>

static uint32_t clock_ms;
uint32_t host_millis() { return clock_ms; }
void host_set_key_state(int, bool) {}

struct Mouse {
    uint64_t cursor = 0;
    uint8_t level = 0;
    bool overflow = false;
    std::vector<std::pair<bool, uint32_t>> edges;

    void acquire() { host_middle_button_history().acquire(cursor, level); }
    void poll(uint32_t capacity = 32) {
        edges.clear();
        host_middle_button_history().poll(cursor, level, capacity, overflow, [&](bool down, uint32_t time) {
            edges.emplace_back(down, time);
        });
    }
};

static void button(bool down, uint32_t time) {
    clock_ms = time;
    host_input_button(2, down);
}

int main() {
    host_input_set_notify(+[] {});
    host_input_reset();
    Mouse first, second;
    first.acquire();
    second.acquire();

    button(true, 10);
    button(true, 11); // duplicate SDL down
    host_input_button(0, true);
    host_input_wheel(120);
    button(false, 19);
    HostInputState snapshot{};
    host_input_state(&snapshot); // keyboard can read the entire snapshot first
    assert(snapshot.mouse_dz == 120 && snapshot.mouse_buttons[0] == 0x80 && !snapshot.mouse_buttons[2]);
    host_input_state(&snapshot);
    assert(snapshot.mouse_dz == 0);
    using Edges = decltype(first.edges);
    const Edges tap{{true, 10}, {false, 19}};
    second.poll();
    first.poll();
    assert(first.edges == tap && second.edges == tap && !first.level);
    first.poll();
    assert(first.edges.empty());

    button(true, 250);
    first.poll();
    assert(first.edges == Edges({{true, 250}}) && first.level == 0x80);
    first.poll();
    assert(first.edges.empty() && first.level == 0x80);
    second.acquire(); // discard taps recorded before acquisition, retain the immediate level
    second.poll();
    assert(second.edges.empty() && second.level == 0x80);
    clock_ms = 2700;
    host_input_release_all();
    first.poll();
    assert(first.edges == Edges({{false, 2700}}) && !first.level);

    button(true, 2810);
    button(false, 2820);
    clock_ms = 2830;
    host_input_reset();
    button(true, 2840);
    first.poll();
    assert(first.edges == Edges({{true, 2840}}));

    button(false, 2850);
    button(true, 2860);
    button(false, 2870);
    first.poll(2);
    assert(first.overflow && first.edges == Edges({{true, 2860}, {false, 2870}}));
    std::puts("Passed middle-button taps, holds, keyboard/wheel independence, focus, acquire, reset and overflow.");
}
