#pragma once

// Measurements outside the renderer. The native drawable callback can run
// after a presentation worker exits and may deliver samples out of order.
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <vector>

namespace fable_hud {
inline std::atomic<bool> enabled{false};
inline std::atomic<bool> installed{false};

inline int target() {
    static const int hz = [] {
        const auto *v = std::getenv("FABLE_HUD_HZ");
        return v && !std::strcmp(v, "60") ? 60 : 120;
    }();
    return hz;
}
inline double budget() { return 1000. / target(); }
inline bool late(double ms) { return ms > budget() * 1.2; }

struct Event {
    uint64_t id, epoch;
    double time, sealed;
};
struct Span {
    double first, last;
};
struct Reading {
    bool physical = false;
    double fresh = 0, presented = 0, generated = 0, age = 0, repeat = 0;
    double median = 0, p95 = 0, gpu = -1;
    std::vector<double> intervals;
    std::vector<bool> midpoints;
};

inline Reading measure(std::vector<Event> &events, std::vector<Span> &work, double now) {
    Reading out;
    if (events.size() < 2) return out;
    std::sort(events.begin(), events.end(), [](const Event &a, const Event &b) { return a.time < b.time; });
    const auto &last = events.back();
    if (std::abs(now - last.time) > .3) return out;
    size_t i = events.size() - 1;
    while (i && events[i].time > last.time - 1.0 + 1e-6 && events[i - 1].epoch == last.epoch) --i;
    const auto &first = events[i];
    const double duration = last.time - first.time;
    if (duration < .20 || duration > 1.5) return out;

    size_t fresh = 0, generated = 0, count = 0, ages = 0;
    double latency = 0, changed = first.time;
    for (++i; i < events.size(); ++i) {
        const auto &e = events[i];
        if (e.time <= events[i-1].time) return {};
        ++count;
        if (e.id == events[i-1].id) continue;
        bool midpoint = (e.id >> 62) == 3;
        if (midpoint) {
            ++generated;
        } else {
            ++fresh;
            if (e.sealed > 0 && e.time >= e.sealed) {
                ++ages;
                latency += e.time - e.sealed;
            }
        }
        out.intervals.push_back((e.time - changed) * 1000.);
        out.midpoints.push_back(midpoint);
        changed = e.time;
    }
    out.physical = true;
    out.presented = count / duration;
    out.fresh = fresh / duration;
    out.generated = generated / duration;
    out.repeat = 100. * (count - fresh - generated) / count;
    out.age = ages ? 1000. * latency / ages : 0.;
    if (!out.intervals.empty()) {
        auto sorted = out.intervals;
        std::sort(sorted.begin(), sorted.end());
        out.median = sorted[sorted.size()/2];
        out.p95 = sorted[(sorted.size()*95+99)/100 - 1];
        if (sorted.size() > 120) {
            out.intervals.erase(out.intervals.begin(), out.intervals.end() - 120);
            out.midpoints.erase(out.midpoints.begin(), out.midpoints.end() - 120);
        }
    }

    // Union the reported Metal command spans rather than adding overlapping
    // render, copy and compute durations. This is coverage for this app only.
    std::sort(work.begin(), work.end(), [](Span a, Span b) { return a.first < b.first; });
    double busy = 0, end = first.time;
    for (auto span : work) {
        if (span.first >= last.time) break;
        double left = std::max(end, span.first);
        double right = std::min(last.time, span.last);
        if (right <= left) continue;
        busy += right - left;
        end = right;
    }
    if (busy > 0) out.gpu = std::min(100., 100. * busy / duration);
    return out;
}

class Timeline {
    std::mutex lock;
    std::array<Event, 512> events{};
    std::array<Span, 16384> work{};
    size_t displays = 0, commands = 0;
  public:
    void display(Event event) {
        if (!event.id || !(event.time > 0) || !std::isfinite(event.time)) return;
        std::lock_guard guard(lock);
        events[displays++ % events.size()] = event;
    }
    void command(double start, double end) {
        if (!(end > start && start > 0) || !std::isfinite(end)) return;
        std::lock_guard guard(lock);
        work[commands++ % work.size()] = {start, end};
    }
    Reading read(double now) {
        std::vector<Event> shown;
        std::vector<Span> busy;
        shown.reserve(events.size());
        busy.reserve(work.size());
        {
            std::lock_guard guard(lock);
            shown.assign(events.begin(), events.begin() + std::min(displays, events.size()));
            busy.assign(work.begin(), work.begin() + std::min(commands, work.size()));
        }
        std::erase_if(busy, [now](Span s) { return s.last < now - 1.8; });
        return measure(shown, busy, now);
    }
    void reset() {
        std::lock_guard guard(lock);
        displays = commands = 0;
    }
};

inline Timeline &timeline() {
    static Timeline *samples = new Timeline;
    return *samples;
}
} // namespace fable_hud
