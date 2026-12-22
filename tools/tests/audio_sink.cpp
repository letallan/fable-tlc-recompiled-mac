// Exercise the actual sink callback against a simulated SDL device and clock.
// Compile this file with the SDK's real headers but do not link libSDL.
#include "sink.h"
#include "os.h"
#include <SDL3/SDL.h>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <future>
#include <thread>

struct SDL_AudioStream {
    SDL_AudioStreamCallback pull;
    void *context;
    int submitted = 0, queued = 1024, expected = 1024;
    bool valid = true;
    float gain = 1.0f;
    bool started = false, closed = false;
};
static SDL_AudioStream stream;
static const char *quiet = nullptr;
static bool reject_gain = false;
static Uint64 now = 1000000000;
extern "C" {
const char *os_getenv(const char *key) {
    return std::strcmp(key, "FABLE_QA_QUIET") == 0 ? quiet : nullptr;
}
const char *recomp_env(const char *) { return nullptr; }
uint64_t os_monotonic_ns() { return now; }
bool SDL_InitSubSystem(SDL_InitFlags) { return true; }
bool SDL_SetHint(const char *, const char *) { return true; }
const char *SDL_GetError() { return "test driver"; }
Uint64 SDL_GetTicksNS() { return now; }
SDL_AudioStream *SDL_OpenAudioDeviceStream(SDL_AudioDeviceID, const SDL_AudioSpec *,
                                           SDL_AudioStreamCallback pull, void *ctx) {
    stream = {pull, ctx};
    return &stream;
}
SDL_AudioDeviceID SDL_GetAudioStreamDevice(SDL_AudioStream *) { return 1; }
bool SDL_GetAudioDeviceFormat(SDL_AudioDeviceID, SDL_AudioSpec *spec, int *frames) {
    *spec = {SDL_AUDIO_F32, 2, 48000};
    *frames = 1024;
    return true;
}
bool SDL_SetAudioStreamGain(SDL_AudioStream *s, float gain) {
    if (s->started || reject_gain) return false;
    s->gain = gain;
    return true;
}
float SDL_GetAudioStreamGain(SDL_AudioStream *s) { return s->gain; }
bool SDL_ResumeAudioStreamDevice(SDL_AudioStream *s) { s->started = true; return true; }
bool SDL_PauseAudioStreamDevice(SDL_AudioStream *) { return true; }
void SDL_DestroyAudioStream(SDL_AudioStream *s) { s->closed = true; }
int SDL_GetAudioStreamQueued(SDL_AudioStream *s) { return s->queued * 8; }
bool SDL_PutAudioStreamData(SDL_AudioStream *s, const void *buf, int len) {
    const auto *f = static_cast<const float *>(buf);
    s->valid &= len == s->expected * 8;
    for (int i = 0; i < len / 8; ++i)
        s->valid &= f[i*2] == 0.125f && f[i*2+1] == -0.5f;
    ++s->submitted;
    return true;
}
}

int main() {
    using namespace std::chrono_literals;
    auto sink = make_sdl_sink();
    auto mix = [](float *l, float *r, uint32_t n) {
        for (uint32_t i = 0; i < n; ++i) {
            stream.valid &= l[i] == 0 && r[i] == 0;
            l[i] = 0.125f;
            r[i] = -0.5f;
        }
    };
    if (!sink->start(48000, mix) || stream.gain != 1.0f) return 2;
    sink->stop();
    quiet = "1";
    reject_gain = true;
    if (sink->start(48000, mix) || stream.started || !stream.closed || sink->running()) return 3;
    reject_gain = false;
    if (!sink->start(48000, mix) || !stream.started || stream.gain != 0.1f) return 4;
    // The mixer samples below must still have full amplitude.
    stream.pull(stream.context, &stream, 8192, 8192);
    std::promise<void> started, finished;
    auto begin = started.get_future();
    auto done = finished.get_future();
    // Simulate another thread writing a large log while crossing the sink's
    // old 30-second reporting boundary. Release the lock even on failure.
    flockfile(stdout);
    std::thread callback([&] {
        started.set_value();
        for (int i = 0; i < 4600; ++i) {
            now += 21333333;
            stream.pull(stream.context, &stream, 8192, 8192);
        }
        finished.set_value();
    });
    begin.wait();
    bool independent = done.wait_for(1s) == std::future_status::ready;
    funlockfile(stdout);
    callback.join();
    sink->stop();
    fprintf(stderr, "Audio callbacks %d, correct stereo %d, independent of stdout %d\n",
            stream.submitted, stream.valid, independent);
#ifndef FABLE_LIVE_RESERVE
    return stream.valid && stream.submitted == 4601 && independent ? 0 : 1;
#else
    // When the source runs low, the callback may trim only the optional
    // backlog. Even a short pull must supply SDL and retain the reserve.
    auto partial = [](float *l, float *r, uint32_t n) {
        auto *request = fable_audio::budget;
        if (!request || request->frames != n || request->required > n) {
            stream.valid = false;
            return;
        }
        request->frames = request->required;
        for (uint32_t i = 0; i < request->frames; ++i) {
            l[i] = 0.125f;
            r[i] = -0.5f;
        }
    };
    if (!stream.valid || !independent || stream.submitted != 4601) return 5;
    sink = make_sdl_sink();
    if (!sink->start(48000, partial)) return 6;
    auto check = [](int queued, int missing, int expect) {
        stream.queued = queued;
        stream.expected = expect;
        int previous = stream.submitted;
        now += 21333333;
        stream.pull(stream.context, &stream, missing * 8, 1024 * 8);
        return fable_audio::budget == nullptr && stream.valid && stream.submitted == previous + 1;
    };
    if (!check(1024, 0, 128) || !check(128, 896, 1024) ||
        !check(0, 1024, 1152) || !check(0, 2048, 2048)) return 7;
    sink->stop();
    std::puts("SDL callback reserve and mandatory device requests passed");
    return 0;
#endif
}
