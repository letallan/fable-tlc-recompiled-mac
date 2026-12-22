#pragma once

#include "fable_interpolation.h"
#include <cstddef>

namespace fable_fx {

// Mirrors TemporalInputs in the D3D9 presentation ring. All resources are
// owned by wgpu. Metal borrows the handles while the raw encoder is open.
struct TemporalInputs {
    const void *commands, *current, *previous, *depth, *output, *priorOutput, *midpoint;
    const float *pose, *priorPose;
    float seconds, jitterX, jitterY, priorJitterX, priorJitterY;
    uint32_t reset;
};

static_assert(sizeof(TemporalInputs) == 96 && offsetof(TemporalInputs, reset) == 92);

struct Temporal {
    Motion motion;
    id<MTLFXTemporalScaler> scaler = nil;
#if __MAC_OS_X_VERSION_MAX_ALLOWED >= 260000
    id interpolator = nil;
#endif
    id<MTLDevice> device = nil;
    NSUInteger width = 0, height = 0, outWidth = 0, outHeight = 0;
    bool logged = false, logPair = false, usePairs = false, useMask = false;
    unsigned warm = 0;

    bool matches(id<MTLTexture> src, id<MTLTexture> dst, bool pairs) const {
        return src.device == device && src.width == width && src.height == height &&
               dst.width == outWidth && dst.height == outHeight && pairs == usePairs;
    }
    void prepare(id<MTLTexture> src, id<MTLTexture> dst, bool pairs) {
        scaler = nil;
        device = src.device;
        width = src.width;
        height = src.height;
        outWidth = dst.width;
        outHeight = dst.height;
        usePairs = pairs;
        logged = logPair = useMask = false;
        warm = 0;
        if (![MTLFXTemporalScalerDescriptor supportsDevice:device] ||
            !motion.prepare(device, width, height)) return;
        auto *d = [MTLFXTemporalScalerDescriptor new];
        d.inputWidth = width;
        d.inputHeight = height;
        d.outputWidth = outWidth;
        d.outputHeight = outHeight;
        d.colorTextureFormat = src.pixelFormat;
        d.outputTextureFormat = dst.pixelFormat;
        d.depthTextureFormat = motion.depth.pixelFormat;
        d.motionTextureFormat = motion.velocity.pixelFormat;
        d.autoExposureEnabled = NO;
        if (@available(macOS 14.4, *)) {
            d.reactiveMaskTextureEnabled = YES;
            d.reactiveMaskTextureFormat = motion.reactive.pixelFormat;
            useMask = true;
        }
        scaler = [d newTemporalScalerWithDevice:device];
        if (!scaler || (scaler.colorTextureUsage & src.usage) != scaler.colorTextureUsage ||
            (scaler.outputTextureUsage & dst.usage) != scaler.outputTextureUsage ||
            (scaler.motionTextureUsage & motion.velocity.usage) != scaler.motionTextureUsage ||
            (scaler.depthTextureUsage & motion.depth.usage) != scaler.depthTextureUsage) {
            fprintf(stderr, "[fable-fx] temporal unavailable source=%lux%lu output=%lux%lu usage=%lu/%lu\n",
                    (unsigned long)width, (unsigned long)height, (unsigned long)outWidth, (unsigned long)outHeight,
                    (unsigned long)scaler.colorTextureUsage, (unsigned long)scaler.outputTextureUsage);
            scaler = nil;
            return;
        }
#if __MAC_OS_X_VERSION_MAX_ALLOWED >= 260000
        if (@available(macOS 26.0, *)) {
            interpolator = nil;
            if (usePairs && [MTLFXFrameInterpolatorDescriptor supportsDevice:device]) {
                auto *f = [MTLFXFrameInterpolatorDescriptor new];
                f.inputWidth = width;
                f.inputHeight = height;
                f.outputWidth = outWidth;
                f.outputHeight = outHeight;
                f.colorTextureFormat = f.outputTextureFormat = dst.pixelFormat;
                f.depthTextureFormat = d.depthTextureFormat;
                f.motionTextureFormat = d.motionTextureFormat;
                f.scaler = scaler;
                interpolator = [f newFrameInterpolatorWithDevice:device];
                if (!interpolator)
                    fprintf(stderr, "[fable-fx] temporal interpolation unavailable\n");
            }
        }
#endif
    }

    uint32_t encode(const TemporalInputs &in) {
        id<MTLCommandBuffer> cb = (__bridge id<MTLCommandBuffer>)in.commands;
        id<MTLTexture> src = (__bridge id<MTLTexture>)in.current;
        id<MTLTexture> previous = (__bridge id<MTLTexture>)in.previous;
        id<MTLTexture> depth = (__bridge id<MTLTexture>)in.depth;
        id<MTLTexture> output = (__bridge id<MTLTexture>)in.output;
        id<MTLTexture> priorOutput = (__bridge id<MTLTexture>)in.priorOutput;
        id<MTLTexture> middle = (__bridge id<MTLTexture>)in.midpoint;
        if (!cb || !src || !previous || !depth || !output || cb.device != src.device ||
            src.device != previous.device || src.device != output.device || depth.device != src.device ||
            previous.pixelFormat != src.pixelFormat || src.pixelFormat != output.pixelFormat ||
            src.width != previous.width || src.height != previous.height ||
            src.width >= output.width || src.height >= output.height ||
            src.sampleCount != 1 || previous.sampleCount != 1 || output.sampleCount != 1 ||
            output.storageMode != MTLStorageModePrivate) return 0;
        Camera now, prior;
        if (!camera(in.pose, src.width, src.height, now)) return 0;
        const bool changed = !matches(src, output, middle != nil);
        if (changed && !motionReady(src.device)) return 0;
        if (changed) prepare(src, output, middle != nil);
        bool reset = changed || in.reset || !camera(in.priorPose, src.width, src.height, prior) ||
                     !continuous(now, prior, in.seconds);
        if (reset) {
            prior = now;
            warm = 0;
        }
        auto jitter = simd_make_float2(in.jitterX, in.jitterY);
        auto last = simd_make_float2(in.priorJitterX, in.priorJitterY);
        if (!scaler || !motion.encode(cb, depth, src, previous, now, prior, false, jitter, last, useMask))
            return 0;
        scaler.colorTexture = src;
        scaler.outputTexture = output;
        scaler.inputContentWidth = width;
        scaler.inputContentHeight = height;
        scaler.depthTexture = motion.depth;
        scaler.depthReversed = NO;
        scaler.motionTexture = motion.velocity;
        scaler.motionVectorScaleX = scaler.motionVectorScaleY = 1.f;
        scaler.jitterOffsetX = jitter.x;
        scaler.jitterOffsetY = jitter.y;
        scaler.preExposure = 1.f;
        scaler.reset = reset;
        if (@available(macOS 14.4, *)) scaler.reactiveMaskTexture = motion.reactive;
        [scaler encodeToCommandBuffer:cb];
        motion.overlay(cb, src, previous, output);
        if (!logged) {
            logged = true;
            fprintf(stderr, "[fable-fx] temporal encoded input=%lux%lu output=%lux%lu mask=%d jitter=%.4f,%.4f\n",
                    (unsigned long)width, (unsigned long)height, (unsigned long)outWidth,
                    (unsigned long)outHeight, useMask, jitter.x, jitter.y);
            [cb addCompletedHandler:^(id<MTLCommandBuffer> done) {
                fprintf(stderr, "[fable-fx] temporal complete ok=%d gpu_ms=%.3f\n",
                        int(done.status == MTLCommandBufferStatusCompleted),
                        1000. * (done.GPUEndTime - done.GPUStartTime));
            }];
        }
#if __MAC_OS_X_VERSION_MAX_ALLOWED >= 260000
        if (@available(macOS 26.0, *)) {
            id<MTLFXFrameInterpolator> filter = interpolator;
            if (!filter || !middle || !priorOutput ||
                middle.width != outWidth || middle.height != outHeight ||
                priorOutput.width != outWidth || priorOutput.height != outHeight ||
                (middle.usage & filter.outputTextureUsage) != filter.outputTextureUsage ||
                (output.usage & filter.colorTextureUsage) != filter.colorTextureUsage) {
                warm = 0;
                return 1;
            }
            filter.colorTexture = output;
            filter.prevColorTexture = priorOutput;
            filter.outputTexture = middle;
            filter.motionTexture = motion.velocity;
            filter.depthTexture = motion.depth;
            filter.motionVectorScaleX = filter.motionVectorScaleY = 1.f;
            filter.depthReversed = NO;
            filter.deltaTime = reset ? 1.f/60.f : in.seconds;
            filter.nearPlane = now.nearPlane;
            filter.farPlane = now.farPlane;
            filter.fieldOfView = now.verticalFov;
            filter.aspectRatio = float(width) / float(height);
            filter.jitterOffsetX = jitter.x;
            filter.jitterOffsetY = jitter.y;
            filter.shouldResetHistory = reset || !warm;
#if __MAC_OS_X_VERSION_MAX_ALLOWED >= 270000
            if (@available(macOS 27.0, *)) {
                filter.worldToViewMatrix = now.view;
                filter.viewToClipMatrix = now.projection;
            }
#endif
            [filter encodeToCommandBuffer:cb];
            motion.overlay(cb, src, previous, middle);
            if (motion.trace) inspectPair(cb, priorOutput, middle, output, motion.encoded);
            if (!logPair) {
                logPair = true;
                fprintf(stderr, "[fable-fx] interpolate encoded with temporal output\n");
                [cb addCompletedHandler:^(id<MTLCommandBuffer> done) {
                    fprintf(stderr, "[fable-fx] interpolate complete ok=%d gpu_ms=%.3f\n",
                            int(done.status == MTLCommandBufferStatusCompleted),
                            1000. * (done.GPUEndTime - done.GPUStartTime));
                }];
            }
            if (warm < 3) ++warm;
            else return 2;
        }
#endif
        return 1;
    }
};

inline uint32_t temporal(const TemporalInputs *in) {
    if (!in) return 0;
    @autoreleasepool {
        static thread_local Temporal state;
        @try {
            return state.encode(*in);
        } @catch (NSException *exception) {
            state.scaler = nil;
            fprintf(stderr, "[fable-fx] temporal disabled %s\n", exception.reason.UTF8String);
            return 0;
        }
    }
}

} // namespace fable_fx
