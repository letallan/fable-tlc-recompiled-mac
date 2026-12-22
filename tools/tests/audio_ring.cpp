// Unit test for the real mixer. Link the offline entry points only, no SDL device.
#include "mixer.cpp"
#include <cassert>
#include <cstdio>

extern "C" const char *recomp_env(const char *) { return nullptr; }
static uint64_t tick = 0;
extern "C" uint64_t os_monotonic_ns() { return ++tick; }
extern "C" const char *os_getenv(const char *) { return nullptr; }
std::unique_ptr<AudioSink> make_sdl_sink() { std::abort(); }

int main() {
    constexpr unsigned size = 4480, frames = 128, offset = 128;
    host_audio_offline_begin(48000, 1024);
    auto &ch = (*g_channels)[0];
    ch.playing = ch.streaming = ch.ring_mode = true;
    ch.base_rate = ch.rate = 44100;
    ch.bits = 16;
    ch.channels = 2;
    ch.pcm.resize(size * 4);
    ch.ring = std::make_shared<Segment>();
    ch.ring->l.resize(size);
    ch.ring->r.resize(size);
    ch.ring->loop = true;
    auto &p = g_players[0];
    p.playing = true;
    p.segments.push_back(ch.ring);
    int16_t pcm[frames * 2];
    for (unsigned j = 0; j < frames; ++j) {
        pcm[j * 2] = 16384;
        pcm[j * 2 + 1] = -16384;
    }

    auto verify = [&](unsigned at, unsigned clock, double head, unsigned count) {
        ch.stream_base = clock * 4;
        p.pos = p.played = head;
        std::fill(ch.ring->l.begin(), ch.ring->l.end(), -0.5f);
        std::fill(ch.ring->r.begin(), ch.ring->r.end(), 0.5f);
        auto written = host_audio_write(0, pcm, at * 4, count * 4);
        assert(written == count * 4);
        const unsigned cursor = unsigned(head);
        for (unsigned j = 0; j < size; ++j) {
            float expected = -0.5f;
            if (j >= at && j < at + count) {
                expected = 0.5f;
                if (at <= cursor && cursor <= j && j - cursor < 88)
                    expected = -0.5f + float(j - cursor + 1) / std::min(88u, at + count - cursor);
            }
            if (std::abs(ch.ring->l[j] - expected) > 1e-6 ||
                std::abs(ch.ring->r[j] + expected) > 1e-6) {
                std::fprintf(stderr, "clock=%u render=%.3f frame=%u left=%.5f expected=%.5f\n",
                             clock, head, j, ch.ring->l[j], expected);
                return false;
            }
        }
        return true;
    };

    // The device pulls 1024 frames at a time, or 940.8 source frames.
    if (!verify(offset, 144, 1084.8, frames)) return 1;
    if (!verify(offset, 1084, 144.9, frames)) return 1;
    if (!verify(offset, 144, 144, frames)) return 1;
    if (!verify(offset, 144, 256, frames)) return 1;
    if (!verify(0, 4200, 0, frames)) return 1;
    if (!verify(size - 32, 16, size - 5, 32)) return 1;
    std::puts("Audio ring cursor, crossfade, half-open end and wrap cases passed");

    // Refill the same live ring for a full lap, then stop producing data.
    // The device pulls more samples than the ring has, at a different rate.
    ch.ring->rate = 44100;
    p.pos = p.played = 0;
    ch.ring_from_frame = ch.stream_base = 0;
    auto refill = [&](unsigned end) {
        for (unsigned at = 0; at < end; at += frames)
            assert(host_audio_write(0, pcm, at * 4, sizeof(pcm)) == int(sizeof(pcm)));
    };
#ifdef FABLE_REFILL_TIMES
    g_ring_gaps.trace = true;
#endif
    refill(size);
    float left[6400] = {}, right[6400] = {};
    render_player(0, p, left, right, 6400);
    assert(p.playing && p.played >= size - 4 && p.played < size - 3);
    const auto held = p.played;
    const auto cursor = host_audio_played_bytes(0);
    assert(cursor == unsigned(held) * 4);
    for (unsigned j = 130; j < 4750; ++j)
        assert(std::abs(left[j] - 0.5f) < 0.006f && std::abs(right[j] + 0.5f) < 0.006f);
    for (unsigned j = 4750; j < 4900; ++j)
        assert(std::abs(left[j] - left[j - 1]) < 0.01f);
    for (unsigned j = 4900; j < 6400; ++j)
        assert(left[j] == 0 && right[j] == 0);

    // Empty pulls must preserve other voices and keep space visible to the
    // producer. Resume across the wrap with different audio and no step.
    std::fill_n(left, 1024, 0.25f);
    std::fill_n(right, 1024, -0.25f);
    render_player(0, p, left, right, 1024);
    assert(p.played == held && host_audio_played_bytes(0) == cursor);
    assert(g_ring_gaps.count == 1 && g_ring_gaps.maximum == g_ring_gaps.frames);
    assert(g_ring_gaps.frames == 7424 - std::llround(held / (44100.0 / 48000.0)));
    for (unsigned j = 0; j < 1024; ++j)
        assert(left[j] == 0.25f && right[j] == -0.25f);
    for (auto &value : pcm)
        value = -value;
#ifdef FABLE_REFILL_TIMES
    assert(g_ring_gaps.used == 1);
    auto &gap = g_ring_gaps.events[0];
    assert(gap.last_write_ns && gap.held_ns > gap.last_write_ns && !gap.next_write_ns);
    assert(gap.frames == g_ring_gaps.frames);
#endif
    refill(size - frames);
#ifdef FABLE_REFILL_TIMES
    assert(gap.next_write_ns > gap.held_ns && gap.next_write_ns < tick);
#endif
    std::fill_n(left, 1024, 0.0f);
    std::fill_n(right, 1024, 0.0f);
    render_player(0, p, left, right, 1024);
    assert(std::abs(p.played - held - 940.8) < 1e-6);
    assert(std::abs(left[0]) < 0.01f);
    for (unsigned j = 1; j < 120; ++j)
        assert(std::abs(left[j] - left[j - 1]) < 0.04f);
    assert(std::abs(left[120] + 0.5f) < 0.006f && std::abs(right[120] - 0.5f) < 0.006f);
    std::puts("Starvation, stable cursor, preserved voices and smooth refill passed");

    // At 44100 / 48000 the fractional resampler can wrap to a point a
    // fraction below an integer while absolute played has rounded up.
    // Keep replenishing exactly what DirectSound reports as consumed.
    ch.ring = std::make_shared<Segment>();
    ch.ring->l.resize(size);
    ch.ring->r.resize(size);
    ch.ring->rate = 44100;
    ch.ring->loop = true;
    p.segments.clear();
    p.segments.push_back(ch.ring);
    p.pos = p.played = 0;
    refill(size);
    unsigned next = 0;
    for (unsigned block = 1; block <= 2048; ++block) {
        std::fill_n(left, 1024, 0.0f);
        std::fill_n(right, 1024, 0.0f);
        render_player(0, p, left, right, 1024);
        assert(std::abs(p.played - block * 940.8) < 0.001);
        assert(left[1023] < -0.49f && right[1023] > 0.49f);
        unsigned consumed = host_audio_played_bytes(0) / 4;
        while (next + frames <= consumed) {
            assert(host_audio_write(0, pcm, (next % size) * 4, sizeof(pcm)) == int(sizeof(pcm)));
            next += frames;
        }
    }

    // A non-sequential update changes the ring back to a normal sound loop.
    assert(host_audio_write(0, pcm, ((next + frames) % size) * 4, sizeof(pcm)) == int(sizeof(pcm)));
    const double before = p.played;
    render_player(0, p, left, right, 6400);
    assert(std::abs(p.played - before - 5880) < 0.001);
    std::puts("Continuous fractional-rate refills and non-sequential loop passed");

#ifdef FABLE_LIVE_RESERVE
    // A stalled producer with one whole device period still queued.
    // The fifth pull reaches stale samples, but the speaker only needs
    // them on the sixth. Render what is fresh and let the guest write.
    for (unsigned j = 0; j < frames; ++j) {
        pcm[j * 2] = 16384;
        pcm[j * 2 + 1] = -16384;
    }
    ch.ring->forget_ring();
    p.pos = p.played = 0;
    ch.ring_from_frame = ch.stream_base = 0;
    refill(size);
    float ahead_l[2048]{}, ahead_r[2048]{};
    auto pull = [&](uint32_t minimum, uint32_t offered) {
        fable_audio::PullBudget b{minimum, offered};
        fable_audio::budget = &b;
        std::fill_n(ahead_l, offered, 0.0f);
        std::fill_n(ahead_r, offered, 0.0f);
        render_block(ahead_l, ahead_r, offered);
        fable_audio::budget = nullptr;
        assert(b.frames >= minimum && b.frames <= offered);
        return b.frames;
    };
    const auto gaps = g_ring_gaps.count;
    for (unsigned j = 0; j < 4; ++j)
        assert(pull(0, 1024) == 1024);
    auto partial = pull(0, 1024);
    assert(partial > 600 && partial < 800);
    assert(ahead_l[partial - 1] > .49f && ahead_l[partial] == 0);
    assert(ch.ring->fable_gain == 1 && g_ring_gaps.count == gaps);
    auto at_cutoff = p.played;
    assert(pull(0, 1024) == 0 && p.played == at_cutoff);

    // Data arrives before SDL needs it. Return to the usual backlog on
    // the very next pull. Do not lose, repeat or attenuate these samples.
    refill(size - frames);
    assert(pull(1024 - partial, 2048 - partial) == 2048 - partial);
    assert(std::abs(p.played - 6 * 940.8) < .001);
    for (unsigned j = 0; j < 2048 - partial; ++j)
        assert(ahead_l[j] > .49f && ahead_r[j] < -.49f);
    assert(g_ring_gaps.count == gaps);

    // The device output itself stays mandatory, even if the producer
    // stops for longer than the entire ring and queued audio combined.
    for (unsigned j = 0; j < 5; ++j)
        assert(pull(1024, 1024) == 1024);
    assert(g_ring_gaps.count == gaps + 1);
    assert(ahead_l[1023] == 0 && ahead_r[1023] == 0);
    std::puts("Live device minimum, backlog recovery and uninterrupted PCM passed");

    // Replay the same interruptions with and without the available queue.
    // 48 kHz, a 1024-frame period, a 2048-frame target and a 128-frame reserve.
    auto missing = [&](unsigned periods, unsigned phase, bool adaptive) {
        ch.ring->forget_ring();
        p.pos = p.played = 0;
        refill(size);
        p.pos = p.played = phase;
        const auto start = g_ring_gaps.frames;
        uint32_t queued = 1024;
        for (unsigned j = 0; j <= periods; ++j) {
            if (j == periods)
                refill((unsigned(p.played) / frames) * frames);
            const uint32_t requested = 2048 - queued;
            const auto sent = pull(adaptive ? 1024 - queued + 128 : requested, requested);
            queued = queued + sent - 1024;
            assert(queued >= 128 && queued <= 1024);
        }
        assert(queued == 1024);
        return unsigned(g_ring_gaps.frames - start);
    };
    for (unsigned phase : {0u, 32u, 64u, 96u, 124u}) {
        for (unsigned periods = 1; periods <= 13; ++periods) {
            const unsigned fixed = missing(periods, phase, false);
            const unsigned reserved = missing(periods, phase, true);
            assert(reserved == fixed - std::min(fixed, 896u));
        }
    }
    std::puts("65 paired interruptions recovered up to 896 output frames without draining SDL");
#endif
}
