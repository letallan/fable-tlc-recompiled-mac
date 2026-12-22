#include "fable_ui.h"

#include <array>
#include <cassert>
#include <cstdio>
#include <initializer_list>

static void check_modal_motion() {
    // Circular list of observers in the guest's temporary notification copy.
    // The cursor is registered after both buttons in a confirmation dialog.
    std::array<uint32_t, 24> nodes{};
    for (unsigned i = 1; i <= 5; ++i) {
        nodes[i * 4] = i == 5 ? 16 : (i + 1) * 16;
        nodes[i * 4 + 1] = i == 1 ? 80 : (i - 1) * 16;
        nodes[i * 4 + 2] = i * 100;
    }
    const auto original = nodes;
    auto apply = [&](uint32_t observer) {
        fable_ui::cursor_first(16, observer,
            [](uint32_t p) { return p >= 16 && p <= 80 && p % 16 == 0; },
            [&](uint32_t p) { return nodes.at(p / 4); },
            [&](uint32_t p, uint32_t v) { nodes.at(p / 4) = v; });
    };
    apply(200);
    apply(999);
    assert(nodes == original);
    apply(400);
    auto expected = original;
    expected[10] = 400;
    expected[14] = 200;
    expected[18] = 300;
    assert(nodes == expected);
    apply(400);
    assert(nodes == expected);
    nodes[12] = 0xffffffff;
    const auto broken = nodes;
    apply(500);
    assert(nodes == broken);
}

static void check_menu_aspect() {
    using namespace fable_ui;
    for (auto width : {3456u, 3840u}) {
        const auto small = calculate(42, width, 2160, 300);
        float x = small.logical_w / 1024.f, y = small.logical_h / 768.f;
        assert(small.fit_menu(x, y));
        assert(x == 0.9375f && y == x);
        assert(!small.fit_menu(x, y));
        // Keep the guest's opt-out path and all native/offscreen draws.
        x = y = 1;
        assert(!small.fit_menu(x, y));
        x = 1.25f;
        y = 0.9375f;
        assert(!Layout{}.fit_menu(x, y));
        assert(!calculate(42, width, 2160, 200).fit_menu(x, y));
        assert(x == 1.25f && y == 0.9375f);
    }
}

int main() {
    using namespace fable_ui;
    check_modal_motion();
    check_menu_aspect();
    assert(!preference(nullptr));
    assert(!preference("") && !preference("100") && !preference("99"));
    assert(!preference("101px") && !preference("-150") && !preference("301"));
    assert(preference("101") == 101 && preference("300") == 300);
    assert(!calculate(42, 4096, 4096, 200).owner);
    assert(!calculate(0, 2560, 1440, 133).owner);

    // The effect at the Guild bridge saves the active surfaces and later
    // rebinds them with the same call used to switch to a render texture.
    // A size check alone cannot distinguish a full-resolution texture.
    constexpr uint32_t bind = 0x009bf1ab, refresh = 0x009bea26;
    for (auto caller : {bind, refresh}) {
        assert(!for_target(42, caller, 0, 0, 3456, 2160, 200).owner);
        assert(!for_target(42, caller, 7, 8, 3456, 2160, 200).owner);
        assert(!for_target(42, caller, 8, 8, 1024, 768, 200).owner);
    }
    assert(!for_target(42, 0, 8, 8, 3456, 2160, 200).owner);
    constexpr uint32_t reset = 0x009bfe5d;
    for (auto caller : {0x009bf265u, 0x009c103au, bind, refresh, reset}) {
        auto restored = for_target(42, caller, 8, 8, 3456, 2160, 200);
        assert(restored.logical_w == 1728 && restored.logical_h == 1080);
    }

    unsigned w, h, p, lw, lh, count = 0;
    while (std::scanf("%u %u %u %u %u", &w, &h, &p, &lw, &lh) == 5) {
        ++count;
        const auto scale = calculate(42, w, h, p);
        if (!scale.owner) {
            assert(w == lw && h == lh);
            continue;
        }
        assert(lw == scale.logical_w && lh == scale.logical_h && lw >= 960 && lh >= 720);
        // Recreate the Steam PC menu's sub-1024x768 branch. Both axes of
        // artwork must fit, including the width-limited 5:4 display mode.
        float sx = 1, sy = 1;
        if (lw < 1024 || lh < 768) {
            sx = lw / 1024.f;
            sy = lh / 768.f;
        }
        scale.fit_menu(sx, sy);
        assert(sx == sy && sx > 0 && sx <= 1);
        assert(sx * 1024 <= lw && sy * 768 <= lh);
        assert(sx == 1 || sx * 1024 == lw || sy * 768 == lh);
        struct View { uint32_t x, y, width, height; };
        View full{0, 0, lw, lh};
        scale.viewport(full);
        assert(full.width == w && full.height == h);
        View left{0, 0, lw / 3, lh}, right{lw / 3, 0, lw - lw / 3, lh};
        scale.viewport(left);
        scale.viewport(right);
        assert(left.width == right.x && right.x + right.width == w);
        scale.inverse().viewport(right);
        assert(right.x == lw / 3 && right.width == lw - lw / 3 && right.height == lh);
        for (auto caller : {bind, refresh, reset}) {
            const auto back = for_target(42, caller, 8, 8, w, h, p);
            assert(back.logical_w == lw && back.logical_h == lh);
            View restored{0, 0, lw, lh};
            back.viewport(restored);
            assert(restored.width == w && restored.height == h);
        }
        assert(!scale.fits(UINT32_MAX, 0, 1, 1));
        assert(!scale.fits(1, 0, UINT32_MAX, 1));
        for (auto x : {0u, lw / 2, lw - 1, lw}) {
            assert(scale.convert(scale.convert(x, lw, w), w, lw) == x);
        }
    }
    assert(count >= 26 * 201);
    std::printf("PASS %u launcher and runtime UI scale combinations and viewport boundaries\n", count);
}
