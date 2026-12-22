#include "fable_hud.h"
#include <cassert>
#include <cstdio>

using namespace fable_hud;
static bool near(double a, double b) { return std::abs(a-b) < .001; }
static constexpr uint64_t base = uint64_t(1) << 63;
static constexpr uint64_t synth = uint64_t(1) << 62;

int main(int argc, char **argv) {
    assert(argc == 2);
    assert(target() == std::atoi(argv[1]));
    assert(!late(8.334) && late(25));
    assert(late(16.667) == (target() == 120));

    Timeline t;
    assert(!t.read(42).physical);
    for (int i = 120; i >= 0; --i) {
        double stamp = 42 + i / 120.;
        t.display({(base + (i+1)/2) | (i%2 ? synth : 0), 2, stamp, stamp - .025});
    }
    t.display({0, 3, 43.1, 0});
    t.display({3, 3, 0, 0});
    t.command(41, 42.2);
    t.command(42.15, 42.3);
    t.command(42.9, 43.1);
    t.command(43, 42);
    auto pairs = t.read(43.01);
    assert(pairs.physical && near(pairs.fresh, 60) && near(pairs.presented, 120));
    assert(near(pairs.generated, 60) && near(pairs.age, 25) && near(pairs.repeat, 0));
    assert(near(pairs.gpu, 40) && near(pairs.p95, 1000./120.));
    assert(pairs.midpoints.size() == 120 && pairs.midpoints[0] && !pairs.midpoints.back());
    assert(!t.read(43.5).physical);
    t.reset();
    for (int i = 0; i <= 1200; ++i) {
        double stamp = 20 + i / 120.;
        t.display({base + i/2, 1, stamp, stamp - .036});
    }
    auto repeat = t.read(30.01);
    assert(repeat.physical && near(repeat.fresh, 60) && near(repeat.presented, 120));
    assert(near(repeat.generated, 0) && near(repeat.repeat, 50) && repeat.gpu < 0);
    assert(near(repeat.median, 1000./60.) && near(repeat.age, 36));
    t.display({base, 2, 30.1, 30});
    assert(!t.read(30.2).physical);
    for (int i = 1; i <= 120; ++i) {
        if (i % 10 == 8) continue;
        t.display({base + i, 2, 30.1+i/120., 0});
    }
    auto missing = t.read(31.11);
    assert(missing.physical && near(missing.fresh, 108) && near(missing.presented, 108));
    assert(near(missing.p95, 1000./60.));
    t.display({base+125, 2, 31.1, 0});
    assert(!t.read(31.11).physical);
    printf("Physical HUD passed at %d Hz\n", target());
}
