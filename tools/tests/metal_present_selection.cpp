// Build with clang++ -std=c++20 -I <prepared-toolkit>/kit metal_present_selection.cpp
// <librecomp_compositor.a>. Links against the compositor C ABI. Exercises real guest frame
// ownership and the macOS buffered-selection flag, including the fallback path.
#include "graphics/compositor/include/presenter.h"
#include <cassert>

struct Frame {
    RcFrameInfo info;
    RcFrameState *state = rc_frame_state_new();
    ~Frame() { rc_frame_state_free(state); }
    RcFrameLease lease() {
        return {this, [](void *f, uint8_t) { return static_cast<Frame *>(f)->info; },
                [](void *) {}, state, [](void *f) { return static_cast<Frame *>(f)->lease(); }};
    }
};

static void check(bool buffered, bool ready, bool capture, bool switch_view, int expected) {
    Frame older{{uint8_t(switch_view), 0, 1, uint32_t(ready), 1}};
    Frame newer{{0, uint8_t(capture), 1, 1, 2}};
    RcPresenter *presenter = rc_presenter_new();
    RcMailbox *mailbox = rc_presenter_mailbox(presenter);
    assert(!rc_mailbox_enqueue(mailbox, older.lease(), -1));
    assert(!rc_mailbox_enqueue(mailbox, newer.lease(), -1));
    RcTurnInput input{};
    input.ts = 1.0;
    input.period = 1.0 / 60.0;
    input.flight_limit = 3;
    input.viewport = switch_view ? 1 : -1;
    input.buffered_display = buffered;
    rc_presenter_signal(presenter, input.ts, true);
    const auto selected = rc_presenter_admit(presenter, input);
    void *wanted = expected == 1 ? &older : expected == 2 ? &newer : nullptr;
    assert(selected.frame == wanted);
    if (expected == 2) assert(selected.discarded[0] == &older);
    rc_presenter_free(presenter);
}

int main() {
    check(true, true, false, false, 1);
    check(false, true, false, false, 2);
    check(true, false, false, false, 2);
    check(true, true, true, false, 2);
    check(true, true, false, true, 0);
}
