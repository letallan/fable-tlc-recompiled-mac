// Exercise a slow writer, full queue, interleaved producers and final drain.
#include "fable_pacing.h"
#include "fable_spikes.h"
#include "fable_producer.h"

#include <array>
#include <cassert>
#include <vector>

struct TestRow { unsigned producer, index; };
static std::atomic<bool> blocked{false}, release_worker{false};
static std::atomic<unsigned> consumed{0};
static std::vector<TestRow> saved;
static bool stalled(FILE *, const TestRow &r) {
    blocked.store(true);
    while (!release_worker.load())
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    saved.push_back(r);
    consumed.fetch_add(1);
    return true;
}
int main(int argc, char **) {
    if (argc == 2) {
        assert(!fable_spikes::trace());
        assert(fable_spikes::samples());
        fable_spikes::write(fable_spikes::Sample, 42, 150, 300, 5, 6, 7, 9);
        assert(!fable_spikes::trace());
        return 0;
    }
    using namespace std::chrono_literals;
    {
        auto *file = std::fopen("overflow.bin", "wbx");
        assert(file);
        fable_qa::TraceQueue<TestRow, 8> q(file, "expected overflow", stalled);
        assert(q.push({0, 0}));
        auto deadline = std::chrono::steady_clock::now() + 2s;
        while (!blocked.load() && std::chrono::steady_clock::now() < deadline)
            std::this_thread::sleep_for(1ms);
        assert(blocked.load());
        // A producer using the file lock would deadlock at this point.
        for (unsigned i = 1; i < 8; ++i) assert(q.push({0, i}));
        assert(!q.push({0, 8}));
        release_worker.store(true);
        assert(!q.finish());
        assert(!q.push({0, 9}));
        assert(saved.size() == 8);
        for (unsigned i = 0; i < saved.size(); ++i) assert(saved[i].index == i);
    }
    {
        auto *file = std::fopen("io-error.bin", "wbx");
        assert(file);
        fable_qa::TraceQueue<TestRow, 8> q(file, "expected I/O failure",
                                          [](FILE *, const TestRow &) { return false; });
        assert(q.push({0, 0}));
        assert(!q.finish());
    }
    {
        saved.clear();
        consumed.store(0);
        auto *file = std::fopen("concurrent.bin", "wbx");
        assert(file);
        fable_qa::TraceQueue<TestRow, 8192> q(file, "concurrent", stalled);
        for (unsigned pass = 0; pass < 4; ++pass) {
            std::array<std::thread, 4> workers;
            for (unsigned k = 0; k < workers.size(); ++k)
                workers[k] = std::thread([&, k, pass] {
                    for (unsigned i = 0; i < 1000; ++i)
                        assert(q.push({k, pass*1000+i}));
                });
            for (auto &worker : workers) worker.join();
            auto deadline = std::chrono::steady_clock::now() + 2s;
            while (consumed.load() < (pass+1)*4000 && std::chrono::steady_clock::now() < deadline)
                std::this_thread::sleep_for(1ms);
            assert(consumed.load() == (pass+1)*4000);
        }
        assert(q.finish());
        std::array<unsigned, 4> next{};
        assert(saved.size() == 16000);
        for (const auto &row : saved) assert(row.index == next.at(row.producer)++);
    }
    // Actual trace writers must flush at normal process exit, including
    // incomplete batches, while keeping the legacy CSV and binary formats.
    fable_pacing::simulation_tick(2.5, 0.125, 16, 15);
    fable_pacing::Row row;
    row.frame = {42, 3, true, 2.45, 1920, 1200, "fable-tlc"};
    row.time = 2.51;
    row.width = 4112;
    row.height = 2580;
    row.presented = true;
    std::strcpy(row.device, "GPU, \"A\"");
    assert(fable_pacing::trace()->push(row));
    fable_spikes::write(fable_spikes::Select, 42, 150, 300, 5, 6, 7, 9);
    fable_producer::measured((1ull << 63) + 1, 13);
    fable_producer::measured((1ull << 63) + 2, 257);
    std::puts("Trace queue overflow, I/O errors, final drain and 16000 ordered records passed");
}
