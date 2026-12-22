// Exercise shared Metal queue submission, callback delivery and orderly shutdown.
#include "host_gpu.h"
#include <array>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <thread>

struct Completions {
    std::mutex mutex;
    std::condition_variable changed;
    unsigned completed = 0;
    bool failed = false;
};

static void completed(void *user, int32_t status, double) {
    auto &state = *static_cast<Completions *>(user);
    std::lock_guard lock(state.mutex);
    ++state.completed;
    state.failed |= status != 0;
    state.changed.notify_one();
}

static void submit_frames(HostGpu *device, unsigned frames) {
    const HostGpuTextureDesc description{16, 16, 1, 2, 1};
    const uint64_t target = host_gpu_texture_create(device, &description);
    if (!target) std::abort();
    HostGpuRenderPass pass{};
    pass.color_count = 1;
    pass.color[0] = {target, 1, 0, {0, 0, 0, 1}};
    Completions state;
    for (unsigned i = 1; i <= frames; ++i) {
        const auto command = host_gpu_begin(device);
        if (!command) std::abort();
        pass.color[0].clear[0] = float(i % 256) / 255.0f;
        host_gpu_begin_render_pass(device, command, &pass);
        host_gpu_end_render_pass(device, command);
        host_gpu_on_complete(device, command, completed, &state);
        host_gpu_commit(device, command);
        // Keep sufficient real work in flight to exercise concurrent poll and submit.
        if (i % 64 == 0 || i == frames) {
            std::unique_lock lock(state.mutex);
            if (!state.changed.wait_for(lock, std::chrono::seconds(10), [&] {
                    return state.failed || state.completed == i;
                }) || state.failed) {
                std::fprintf(stderr, "Metal reported %u completions for %u submissions\n",
                             state.completed, i);
                std::_Exit(2);
            }
        }
    }
    host_gpu_texture_destroy(device, target);
}

int main() {
    HostGpu *device = host_gpu_create();
    if (!device) return 1;
    constexpr unsigned frames = 8192;
    std::array<std::thread, 4> submitters;
    for (auto &worker : submitters) worker = std::thread(submit_frames, device, frames);
    for (auto &worker : submitters) worker.join();
    host_gpu_free(device);
    std::printf("%zu Metal command completions, orderly device shutdown\n", frames * submitters.size());
}
