#pragma once

#import <Metal/Metal.h>
#import <MetalFX/MetalFX.h>
#include "fable_fx_motion.h"
#include "fable_fx_inspect.h"
#include <cstdio>
#include <cstdlib>
#include <time.h>
#include <atomic>
#include <memory>
#include <mutex>
#include <vector>
#include <dispatch/dispatch.h>

namespace fable_fx {

// World velocity from the D3D9 depth buffer, in current-to-previous pixels.
// Use the original world when available. Legacy and temporal inputs still
// contain the HUD, so reject motion on stationary, high-contrast UI edges.
inline constexpr const char *motionSource = R"metal(
#include <metal_stdlib>
using namespace metal;
struct Projection {
    float4x4 toPrevious;
    float depthRange;
    uint sample;
    float2 jitter;
    float2 previousJitter;
    uint mask;
    uint interpolate;
};
// Letterboxed conversations have neither a following player camera nor the
// normal corner HUD. Fixed coordinates are uniform for every thread.
template<typename Image>
inline bool movieBars(Image color) {
    uint w = color.get_width(), y = color.get_height() - 3;
    float3 bars = color.read(uint2(w/4,2)).rgb + color.read(uint2(w*3/4,2)).rgb +
                  color.read(uint2(w/4,y)).rgb + color.read(uint2(w*3/4,y)).rgb;
    return all(bars < .004f);
}

// Estimate the motion of the hero relative to the screen. Match a cross of
// five samples per 4x4 block, looking up to seven pixels in each direction.
// Prefer small displacements on flat or repetitive textures. The arms and
// equipment can move separately, so only use half of this estimate as a hint.
inline float2 foregroundMotion(texture2d<float, access::read> current,
                               texture2d<float, access::sample> previous,
                               uint2 xy, int2 size) {
    if (any(size < 20)) return float2(0);
    int2 center = clamp(int2((xy / 4) * 4 + 2), int2(9), size - 10);
    constexpr int2 taps[] = { int2(0), int2(1,0), int2(-1,0), int2(0,1), int2(0,-1) };
    float3 patch[5];
    for (int i=0; i<5; ++i)
        patch[i] = current.read(uint2(center + 2*taps[i])).rgb;
    int2 delta(0);
    float best = 1.e6f;
    for (int step=4; step>0; step/=2) {
        int2 start = delta;
        // The centre of the next search is the previous winner.
        for (int i=(step == 4 ? 0 : 1); i<5; ++i) {
            int2 v = start + step*taps[i];
            // A single sample can cross an occluding edge on the hero.
            // Cap its contribution so the remaining details still vote.
            float cost = .000025f * dot(float2(v), float2(v));
            for (int j=0; j<5; ++j) {
                uint2 pos = uint2(center + v + 2*taps[j]);
                float3 d = patch[j] - previous.read(pos).rgb;
                cost += min(.008f, dot(d,d));
            }
            if (cost < best) {
                best = cost;
                delta = v;
            }
        }
    }
    return .5f * float2(delta);
}

kernel void fableMotion(
    depth2d<float, access::read> z [[texture(0)]],
    texture2d<float, access::write> sceneDepth [[texture(1)]],
    texture2d<half, access::write> velocity [[texture(2)]],
    texture2d<float, access::read> current [[texture(3)]],
    texture2d<float, access::sample> previous [[texture(4)]],
    texture2d<float, access::write> reactive [[texture(5)]],
    constant Projection &p [[buffer(0)]],
    device atomic_uint *stats [[buffer(1)]],
    uint2 xy [[thread_position_in_grid]]) {
    float2 size = float2(z.get_width(), z.get_height());
    float2 uv = (float2(xy) + .5f) / size;
    float raw = z.read(xy);
    float d = saturate(raw / p.depthRange);
    float2 sceneUV = uv + p.jitter / size;
    float4 clip = float4(sceneUV * float2(2,-2) + float2(-1,1), d, 1);
    float4 prior = p.toPrevious * clip;
    float2 projected = prior.w > 1e-5f ? prior.xy / prior.w * float2(.5f,-.5f) + .5f : sceneUV;
    float2 motion = clamp((projected - sceneUV) * size, -.5f * size, .5f * size);
    // A following camera translates with the player. The captured scene
    // vectors assume a static world and otherwise drag the foreground along
    // the ground. Reject that hint only inside the close central depth band.
    // Keep the temporal scaler's jittered inputs out of the block search.
    if (raw > .930f && raw < .956f && abs(uv.x - .5f) < .115f && uv.y > .40f) {
        float focus = z.read(uint2(size * float2(.5f, .625f)));
        if (focus > .93f && focus < .956f && abs(raw - focus) < .008f && !movieBars(current)) {
            motion = p.interpolate && dot(motion,motion) >= 4.f ?
                foregroundMotion(current, previous, xy, int2(size)) : float2(0);
            projected = sceneUV + motion / size;
        }
    }
    bool sample = p.sample && ((xy.x | xy.y) & 31u) == 0;
    bool edge = p.interpolate != 2u && (uv.x < .32f || uv.x > .68f || uv.y < .21f || uv.y > .78f);
    if (p.mask || sample || (edge && dot(motion, motion) > .25f)) {
        constexpr sampler linear(coord::normalized, address::clamp_to_edge, filter::linear);
        float3 color = current.read(xy).rgb;
        float here = distance(color, previous.read(xy).rgb);
        float there = distance(color, previous.sample(linear, projected - p.previousJitter / size).rgb);
        bool stableOverlay = edge && here < .006f && there > .05f;
        if (stableOverlay) motion = 0.f;
        else if (p.interpolate && edge && here < .25f && there > .02f) {
            // Health, minimap and action slots are translucent. Suppress the
            // background motion only where the fixed position fits better.
            bool panel = uv.x < .5f ?
                ((uv.x < .20f && uv.y > .90f) || (uv.x < .11f && uv.y < .048f)) :
                (uv.x > .91f && (uv.y < .13f || uv.y > .91f));
            if (panel && !movieBars(current))
                motion *= smoothstep(.25f, .90f, here / there);
        }
        if (p.mask) {
            // Reduce historical weight for disocclusions, effects and independently
            // moving objects where camera-only vectors cannot follow the image.
            float mask = stableOverlay ? 1.f : smoothstep(.04f, .29f, there);
            reactive.write(float4(mask), xy);
        }
        if (sample) {
            atomic_fetch_add_explicit(&stats[0], 1u, memory_order_relaxed);
            atomic_fetch_add_explicit(&stats[1], uint(raw > 0.f && raw < p.depthRange), memory_order_relaxed);
            atomic_fetch_add_explicit(&stats[2], uint(length(motion)*100.f), memory_order_relaxed);
            atomic_fetch_add_explicit(&stats[3], uint(here*10000.f), memory_order_relaxed);
            atomic_fetch_add_explicit(&stats[4], uint(there*10000.f), memory_order_relaxed);
        }
    }
    sceneDepth.write(float4(d), xy);
    velocity.write(half4(half2(motion), 0.h, 1.h), xy);
}

// For each sample the composited frame C = foreground + transmission * world.
// Estimate transmission by fitting changes across the two endpoints, then
// draw the HUD over the interpolated world. This also covers the transparent
// minimap, hero prompts and subtitles wherever the UI scale places them.
// Without a split, keep the old static corner and letterbox protection.
kernel void fableOverlay(
    texture2d<float, access::sample> current [[texture(0)]],
    texture2d<float, access::sample> previous [[texture(1)]],
    texture2d<float, access::read_write> output [[texture(2)]],
    texture2d<float, access::sample> scene [[texture(3)]],
    texture2d<float, access::sample> oldScene [[texture(4)]],
    constant uint &split [[buffer(0)]],
    uint2 xy [[thread_position_in_grid]]) {
    bool boxed = movieBars(current);
    uint2 dims = uint2(output.get_width(), output.get_height());
    uint h = (dims.y * 14 + 99u) / 100u;
    uint2 pos = split ? xy : uint2(xy.x, xy.y < h ? xy.y : dims.y - 2*h + xy.y);
    if (!split && !boxed && pos.x >= dims.x*.2f && pos.x < dims.x*.8f) return;
    float2 uv = (float2(pos) + .5f) / float2(dims);
    constexpr sampler lin(coord::normalized, address::clamp_to_edge, filter::linear);
    float4 color = split ? current.read(pos) : current.sample(lin, uv);
    if (split) {
        float4 w1 = scene.read(pos);
        float4 w0 = oldScene.read(pos);
        float4 c0 = previous.read(pos);
        float4 c1 = color;
        float3 change = abs(c0.rgb-w0.rgb) + abs(c1.rgb-w1.rgb);
        if ((boxed || (abs(uv.x - .5f)>.3f && abs(uv.y - .5f)>.36f)) &&
            all(abs(c0.rgb - c1.rgb) < .004f)) {
            output.write(c1, pos);
            return;
        }
        if (all(change < .001f)) return;
        float3 dc = c1.rgb-c0.rgb, dw = w1.rgb-w0.rgb;
        float transmission = saturate(dot(dc,dw) / (.00001f + dot(dw,dw)));
        float3 sceneMid = output.read(pos).rgb;
        float3 uiMid = .5f * (c0.rgb + c1.rgb);
        float3 final = uiMid + transmission * (sceneMid - .5f*(w0.rgb + w1.rgb));
        output.write(float4(final,1.f),pos);
        return;
    }
    if (boxed && any(color.rgb > .004f)) return;
    float3 delta = abs(color.rgb - previous.sample(lin, uv).rgb);
    if (max3(delta.x,delta.y,delta.z) < .004f)
        output.write(color, pos);
}
)metal";

inline id<MTLTexture> field(id<MTLDevice> device, NSUInteger width, NSUInteger height, MTLPixelFormat format,
                            MTLTextureUsage usage = MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite) {
    auto *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format
                                                                  width:width height:height mipmapped:NO];
    desc.storageMode = MTLStorageModePrivate;
    desc.usage = usage;
    return [device newTextureWithDescriptor:desc];
}

// Pipeline compilation can take several hundred ms on first use. Begin
// once per device when the window opens, before the game begins submitting
// depth. Only immutable PSOs cross threads. Textures, filters and command
// buffers stay on the presenter that owns the corresponding history.
struct MotionPrograms {
    id<MTLDevice> device = nil;
    id<MTLComputePipelineState> pipeline = nil;
    id<MTLComputePipelineState> protect = nil;
    std::atomic<bool> ready{false};

    void compile() {
        @autoreleasepool {
            const char *trace = std::getenv("FABLE_TRACE_AUDIO_TIMES");
            auto start = trace && !std::strcmp(trace, "1") ? clock_gettime_nsec_np(CLOCK_UPTIME_RAW) : 0;
            @try {
                NSError *error = nil;
                auto library = [device newLibraryWithSource:[NSString stringWithUTF8String:motionSource]
                                                    options:nil error:&error];
                auto function = [library newFunctionWithName:@"fableMotion"];
                if (function)
                    pipeline = [device newComputePipelineStateWithFunction:function error:&error];
                auto hud = [library newFunctionWithName:@"fableOverlay"];
                if (hud) protect = [device newComputePipelineStateWithFunction:hud error:nullptr];
                if (!pipeline)
                    fprintf(stderr, "[fable-fx] motion unavailable %s\n",
                            error ? error.localizedDescription.UTF8String : "missing kernel");
            } @catch (NSException *exception) {
                pipeline = protect = nil;
                fprintf(stderr, "[fable-fx] motion unavailable %s\n", exception.name.UTF8String);
            }
            if (start)
                fprintf(stderr, "[fable-fx-warm] start=%.9f ready=%.9f ok=%u\n", start * 1e-9,
                        clock_gettime_nsec_np(CLOCK_UPTIME_RAW) * 1e-9, unsigned(pipeline != nil));
            ready.store(true, std::memory_order_release);
        }
    }
};

// Only called on setup, first use and resize. A shared job outlives window
// destruction, without holding the CAMetalLayer or its drawables. Offline
// reference tests that do not create an SDL surface prepare synchronously.
inline std::shared_ptr<MotionPrograms> motionPrograms(id<MTLDevice> device, bool start = false) {
    if (!device) return {};
    static std::mutex lock;
    static std::vector<std::shared_ptr<MotionPrograms>> cache;
    std::lock_guard<std::mutex> guard(lock);
    if (!start && cache.empty()) return {};
    for (const auto &job : cache) if (job->device == device) return job;
    auto job = std::make_shared<MotionPrograms>();
    job->device = device;
    cache.push_back(job);
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        job->compile();
    });
    return job;
}

inline bool motionReady(id<MTLDevice> device) {
    auto programs = motionPrograms(device);
    return !programs || programs->ready.load(std::memory_order_acquire);
}

struct Motion {
    id<MTLComputePipelineState> pipeline = nil;
    id<MTLComputePipelineState> protect = nil;
    id<MTLTexture> depth = nil;
    id<MTLTexture> velocity = nil;
    id<MTLTexture> reactive = nil;
    id<MTLBuffer> unused = nil;
    bool trace = false;
    unsigned encoded = 0;

    void overlay(id<MTLCommandBuffer> cb, id<MTLTexture> current, id<MTLTexture> previous,
                 id<MTLTexture> dst, id<MTLTexture> scene = nil, id<MTLTexture> oldScene = nil) {
        if (!protect || !(dst.usage & MTLTextureUsageShaderRead) || !(dst.usage & MTLTextureUsageShaderWrite)) return;
        auto encoder = [cb computeCommandEncoder];
        encoder.label = scene ? @"Fable game interface" : @"Fable fixed overlay";
        [encoder setComputePipelineState:protect];
        [encoder setTexture:current atIndex:0];
        [encoder setTexture:previous atIndex:1];
        [encoder setTexture:dst atIndex:2];
        uint32_t split = scene && oldScene ? 1u : 0u;
        [encoder setTexture:scene ? scene : current atIndex:3];
        [encoder setTexture:oldScene ? oldScene : previous atIndex:4];
        [encoder setBytes:&split length:4 atIndex:0];
        const NSUInteger w = dst.width;
        const NSUInteger h = scene ? dst.height : 2*((dst.height*14 + 99)/100);
        [encoder dispatchThreads:MTLSizeMake(w,h,1) threadsPerThreadgroup:MTLSizeMake(16, 8, 1)];
        [encoder endEncoding];
    }

    bool prepare(id<MTLDevice> device, NSUInteger width, NSUInteger height) {
        const char *t = std::getenv("FABLE_FX_TRACE");
        trace = t && std::strcmp(t, "1") == 0;
        encoded = 0;
        if (!pipeline || pipeline.device != device) {
            auto programs = motionPrograms(device);
            if (!programs) {
                programs = std::make_shared<MotionPrograms>();
                programs->device = device;
                programs->compile();
            }
            if (!programs->ready.load(std::memory_order_acquire)) return false;
            pipeline = programs->pipeline;
            protect = programs->protect;
            if (!pipeline) return false;
        }
        depth = field(device, width, height, MTLPixelFormatR32Float);
        velocity = field(device, width, height, MTLPixelFormatRG16Float);
        reactive = field(device, width, height, MTLPixelFormatR8Unorm);
        unused = [device newBufferWithLength:32 options:MTLResourceStorageModePrivate];
        return depth && velocity && reactive && unused;
    }

    bool encode(id<MTLCommandBuffer> cb, id<MTLTexture> sourceDepth,
                id<MTLTexture> current, id<MTLTexture> previous, const Camera &now, const Camera &prior,
                bool interpolate, simd_float2 jitter = {}, simd_float2 previousJitter = {}, bool mask = false,
                bool separateUI = false) {
        if (!pipeline || !sourceDepth || sourceDepth.width != depth.width ||
            sourceDepth.height != depth.height || sourceDepth.sampleCount != 1 ||
            !(sourceDepth.usage & MTLTextureUsageShaderRead) || sourceDepth.device != cb.device)
            return false;
        id<MTLBuffer> stats = nil;
        if (trace && encoded % 120 == 0)
            stats = [cb.device newBufferWithLength:32 options:MTLResourceStorageModeShared];
        const struct {
            simd_float4x4 toPrevious;
            float depthRange;
            uint32_t sample;
            simd_float2 jitter, previousJitter;
            uint32_t mask, interpolate;
        } projection = {reprojection(now, prior), now.range, stats ? 1u : 0u, jitter, previousJitter,
                        mask ? 1u : 0u, interpolate ? (separateUI ? 2u : 1u) : 0u};
        auto encoder = [cb computeCommandEncoder];
        if (!encoder) return false;
        encoder.label = @"Fable camera reprojection";
        [encoder setComputePipelineState:pipeline];
        [encoder setBytes:&projection length:sizeof(projection) atIndex:0];
        [encoder setBuffer:stats ?: unused offset:0 atIndex:1];
        [encoder setTexture:sourceDepth atIndex:0];
        [encoder setTexture:depth atIndex:1];
        [encoder setTexture:velocity atIndex:2];
        [encoder setTexture:current atIndex:3];
        [encoder setTexture:previous atIndex:4];
        [encoder setTexture:reactive atIndex:5];
        [encoder dispatchThreads:MTLSizeMake(depth.width, depth.height, 1)
            threadsPerThreadgroup:MTLSizeMake(16, 8, 1)];
        [encoder endEncoding];
        if (stats) {
            unsigned frame = encoded;
            [cb addCompletedHandler:^(id<MTLCommandBuffer> cmd) {
                const auto *s = static_cast<const uint32_t *>(stats.contents);
                if (cmd.status != MTLCommandBufferStatusCompleted || !s[0]) return;
                double n = s[0];
                fprintf(stderr, "[fable-fx] motion frame=%u samples=%u scene=%.1f%% pixels=%.3f unwarped=%.4f reprojected=%.4f\n",
                        frame, s[0], s[1] * 100. / n, s[2] * .01 / n, s[3] * .0001 / n, s[4] * .0001 / n);
            }];
        }
        ++encoded;
        return true;
    }
};

#if __MAC_OS_X_VERSION_MAX_ALLOWED >= 260000
struct API_AVAILABLE(macos(26.0)) Interpolator {
    Motion motion;
    id<MTLFXFrameInterpolator> filter = nil;
    id<MTLDevice> device = nil;
    NSUInteger width = 0, height = 0;
    MTLPixelFormat format = MTLPixelFormatInvalid;
    bool logged = false;
    unsigned warm = 0;
    bool separateUI = false;

    bool matches(id<MTLTexture> current) const {
        return device == current.device && width == current.width &&
               height == current.height && format == current.pixelFormat;
    }

    void prepare(id<MTLTexture> current, bool ui) {
        separateUI = ui;
        filter = nil;
        logged = false;
        device = current.device;
        width = current.width;
        height = current.height;
        format = current.pixelFormat;
        const char *timing = std::getenv("FABLE_TRACE_AUDIO_TIMES");
        bool measure = timing && !std::strcmp(timing, "1");
        auto started = measure ? clock_gettime_nsec_np(CLOCK_UPTIME_RAW) : 0;
        if (![MTLFXFrameInterpolatorDescriptor supportsDevice:device] ||
            !motion.prepare(device, width, height)) return;
        auto prepared = measure ? clock_gettime_nsec_np(CLOCK_UPTIME_RAW) : 0;
        auto *d = [MTLFXFrameInterpolatorDescriptor new];
        d.inputWidth = d.outputWidth = width;
        d.inputHeight = d.outputHeight = height;
        d.colorTextureFormat = d.outputTextureFormat = format;
        d.motionTextureFormat = motion.velocity.pixelFormat;
        d.depthTextureFormat = motion.depth.pixelFormat;
        filter = [d newFrameInterpolatorWithDevice:device];
        if (measure)
            fprintf(stderr, "[fable-fx-prepare] start=%.9f motion=%.9f ready=%.9f size=%lux%lu\n",
                    started * 1e-9, prepared * 1e-9, clock_gettime_nsec_np(CLOCK_UPTIME_RAW) * 1e-9,
                    (unsigned long)width, (unsigned long)height);
        if (motion.trace)
            fprintf(stderr, "[fable-fx] interpolate required usage color=%lu output=%lu depth=%lu motion=%lu\n",
                    (unsigned long)filter.colorTextureUsage, (unsigned long)filter.outputTextureUsage,
                    (unsigned long)filter.depthTextureUsage, (unsigned long)filter.motionTextureUsage);
        if (!filter) {
            fprintf(stderr, "[fable-fx] interpolate unavailable size=%lux%lu format=%lu\n",
                    (unsigned long)width, (unsigned long)height, (unsigned long)format);
        }
    }

    bool encode(id<MTLCommandBuffer> cb, id<MTLTexture> current, id<MTLTexture> previous,
                id<MTLTexture> z, id<MTLTexture> dst, const Camera &now, const Camera &prior, float dt, bool reset,
                id<MTLTexture> ui = nil, id<MTLTexture> oldUI = nil) {
        if (!matches(current)) {
            prepare(current, ui != nil);
            reset = true;
        }
        separateUI = ui != nil;
        if (!filter || !matches(previous) || !matches(dst) ||
            (ui && (!matches(ui) || !matches(oldUI) || !(ui.usage & MTLTextureUsageShaderRead) ||
                    !(oldUI.usage & MTLTextureUsageShaderRead) || !(dst.usage & MTLTextureUsageShaderRead) ||
                    !(dst.usage & MTLTextureUsageShaderWrite))) ||
            dst.storageMode != MTLStorageModePrivate ||
            (current.usage & filter.colorTextureUsage) != filter.colorTextureUsage ||
            (previous.usage & filter.colorTextureUsage) != filter.colorTextureUsage ||
            (dst.usage & filter.outputTextureUsage) != filter.outputTextureUsage ||
            (motion.depth.usage & filter.depthTextureUsage) != filter.depthTextureUsage ||
            (motion.velocity.usage & filter.motionTextureUsage) != filter.motionTextureUsage)
            return false;
        if (!motion.encode(cb, z, current, previous, now, prior, true, {}, {}, false, ui != nil)) return false;
        filter.colorTexture = current;
        filter.prevColorTexture = previous;
        filter.outputTexture = dst;
        filter.motionTexture = motion.velocity;
        filter.depthTexture = motion.depth;
        filter.motionVectorScaleX = filter.motionVectorScaleY = 1.f;
        filter.depthReversed = NO;
        filter.deltaTime = dt;
        filter.nearPlane = now.nearPlane;
        filter.farPlane = now.farPlane;
        filter.fieldOfView = now.verticalFov;
        filter.aspectRatio = float(width) / float(height);
        filter.shouldResetHistory = reset;
#if __MAC_OS_X_VERSION_MAX_ALLOWED >= 270000
        if (@available(macOS 27.0, *)) {
            filter.worldToViewMatrix = now.view;
            filter.viewToClipMatrix = now.projection;
        }
#endif
        [filter encodeToCommandBuffer:cb];
        motion.overlay(cb, ui ? ui : current, ui ? oldUI : previous, dst,
                       ui ? current : nil, ui ? previous : nil);
        if (motion.trace) inspectPair(cb, ui ? oldUI : previous, dst, ui ? ui : current, motion.encoded);
        if (!logged) {
            logged = true;
            if (ui) fprintf(stderr, "[fable-fx] separate UI supplied\n");
            fprintf(stderr, "[fable-fx] interpolate encoded size=%lux%lu color=%lu depth=%lu near=%.4f far=%.1f fov=%.2f\n",
                    (unsigned long)width, (unsigned long)height, (unsigned long)format,
                    (unsigned long)z.pixelFormat, now.nearPlane, now.farPlane, now.verticalFov);
            [cb addCompletedHandler:^(id<MTLCommandBuffer> done) {
                fprintf(stderr, "[fable-fx] interpolate complete ok=%d gpu_ms=%.3f\n",
                        int(done.status == MTLCommandBufferStatusCompleted),
                        1000. * (done.GPUEndTime - done.GPUStartTime));
            }];
        }
        return true;
    }
};
#endif

// 0 = unavailable, 1 = history primed (do not present), 2 = new intermediate.
inline uint32_t interpolate(const void *commands, const void *src, const void *prev,
                            const void *depth, const void *dst, const float *thisPose,
                            const float *prevPose, float seconds, uint32_t reset, const void *composite = nullptr,
                            const void *previousComposite = nullptr) {
#if __MAC_OS_X_VERSION_MAX_ALLOWED >= 260000
    if (@available(macOS 26.0, *)) {
        @autoreleasepool {
            id<MTLCommandBuffer> cb = (__bridge id<MTLCommandBuffer>)commands;
            id<MTLTexture> current = (__bridge id<MTLTexture>)src;
            id<MTLTexture> previous = (__bridge id<MTLTexture>)prev;
            id<MTLTexture> z = (__bridge id<MTLTexture>)depth;
            id<MTLTexture> target = (__bridge id<MTLTexture>)dst;
            id<MTLTexture> ui = (__bridge id<MTLTexture>)composite;
            id<MTLTexture> oldUI = (__bridge id<MTLTexture>)previousComposite;
            Camera now, prior;
            if (!cb || !current || !previous || !z || !target ||
                cb.device != current.device || current.sampleCount != 1 ||
                !camera(thisPose, current.width, current.height, now) ||
                !camera(prevPose, current.width, current.height, prior) ||
                !continuous(now, prior, seconds)) return 0;
            static thread_local Interpolator state;
            @try {
                if (!state.matches(current) && !motionReady(current.device)) return 0;
                bool prime = reset || !state.matches(current) || state.separateUI != (ui != nil);
                if (!state.encode(cb, current, previous, z, target, now, prior, seconds, prime, ui, oldUI)) return 0;
                if (state.motion.trace) {
                    const char *path = std::getenv("FABLE_FX_REFERENCE");
                    if (path && path[0]) {
                        static thread_local unsigned first = 0;
                        if (!first && state.motion.encoded % 32 == 0) {
                            auto marker = [[NSString stringWithUTF8String:path]
                                stringByAppendingPathComponent:@"window.json"];
                            if ([[NSFileManager defaultManager] fileExistsAtPath:marker])
                                first = state.motion.encoded;
                        }
                        if (first && state.motion.encoded >= first) {
                            captureReference(cb, current, z, thisPose, seconds, state.motion.encoded - first, path, ui);
                        }
                        return 1; // keep the normal real-frame cadence during this diagnostic
                    }
                }
                // The device can pass through the current image for up to
                // three calls after reset. Never enqueue those as new frames.
                if (prime) state.warm = 0;
                if (state.warm < 3) {
                    ++state.warm;
                    return 1;
                }
                return 2;
            } @catch (NSException *exception) {
                state.filter = nil;
                fprintf(stderr, "[fable-fx] interpolate disabled %s\n", exception.reason.UTF8String);
            }
        }
    }
#endif
    return 0;
}

} // namespace fable_fx
