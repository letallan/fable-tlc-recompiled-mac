#include "fable_ui.h"

#include <cassert>
#include <cstdio>
#include <initializer_list>

int main() {
    using namespace fable_ui;
    assert(!preference(nullptr));
    assert(!preference("") && !preference("100") && !preference("99"));
    assert(!preference("101px") && !preference("-150") && !preference("301"));
    assert(preference("101") == 101 && preference("300") == 300);
    assert(!calculate(42, 4096, 4096, 200).owner);
    assert(!calculate(0, 2560, 1440, 133).owner);

    unsigned w, h, p, lw, lh, count = 0;
    while (std::scanf("%u %u %u %u %u", &w, &h, &p, &lw, &lh) == 5) {
        ++count;
        const auto scale = calculate(42, w, h, p);
        if (!scale.owner) {
            assert(w == lw && h == lh);
            continue;
        }
        assert(lw == scale.logical_w && lh == scale.logical_h && lw >= 960 && lh >= 720);
        struct View { uint32_t x, y, width, height; };
        View full{0, 0, lw, lh};
        scale.viewport(full);
        assert(full.width == w && full.height == h);
        View left{0, 0, lw / 3, lh}, right{lw / 3, 0, lw - lw / 3, lh};
        scale.viewport(left);
        scale.viewport(right);
        assert(left.width == right.x && right.x + right.width == w);
        assert(!scale.fits(UINT32_MAX, 0, 1, 1));
        assert(!scale.fits(1, 0, UINT32_MAX, 1));
        for (auto x : {0u, lw / 2, lw - 1, lw}) {
            assert(scale.convert(scale.convert(x, lw, w), w, lw) == x);
        }
    }
    assert(count >= 26 * 201);
    std::printf("PASS %u launcher and runtime UI scale combinations and viewport boundaries\n", count);
}
