// Build with clang++ -std=c++20 -I <prepared-toolkit>/kit metal_display_clock.cpp.
#include "host/metal_display_clock.h"
#include <cassert>
#include <cmath>

int main() {
    MetalDisplayClock clock;
    constexpr double start = 4000.0;
    constexpr double refresh = 1.0 / 120.0;
    constexpr double frame_period = 1.0 / 60.0;
    assert(!clock.current(start));
    assert(clock.minimum_duration(start) == 0.0);

    double previous = 0.0;
    for (unsigned frame = 0; frame < 1000; ++frame) {
        const double now = start + frame * frame_period;
        clock.link.store(now + refresh);
        assert(clock.current(now));
        const double duration = clock.minimum_duration(now);
        assert(duration > refresh && duration <= frame_period);
        const double slot = clock.last_slot;
        assert(slot > now && slot < now + 0.055);
        assert(std::abs(std::remainder(slot - start, refresh)) < 1e-8);
        if (frame) assert(std::abs(slot - previous - frame_period) < 1e-8);
        previous = slot;
    }

    clock.reset();
    assert(!clock.full(start) && !clock.current(start));
    clock.link.store(start + refresh);
    assert(clock.minimum_duration(start) > refresh);
    assert(clock.last_slot > start);
    assert(clock.minimum_duration(start + 50.0) == 0.0);
}
