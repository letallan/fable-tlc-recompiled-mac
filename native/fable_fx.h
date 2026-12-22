#pragma once

// Included from wgpu_surface.mm. MetalFX only borrows wgpu-owned textures
// and the current encoder's Metal command buffer. The queue stays with wgpu.
#import <Metal/Metal.h>
#import <MetalFX/MetalFX.h>
#include "fable_temporal.h"
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>

extern "C" void recomp_fable_set_spatial(
    uint32_t limit, uint32_t (*encode)(const void *, const void *, const void *));

extern "C" void recomp_fable_set_temporal(uint32_t, decltype(&fable_fx::temporal));
extern "C" void recomp_fable_set_interpolation(decltype(&fable_fx::interpolate));

namespace fable_fx {
struct Spatial {
    id<MTLFXSpatialScaler> scaler = nil;
    NSUInteger iw = 0, ih = 0, ow = 0, oh = 0;
    MTLPixelFormat format = MTLPixelFormatInvalid;
    id<MTLDevice> device = nil;
    bool logged = false;
    bool matches(id<MTLTexture> input, id<MTLTexture> output) const {
        return iw == input.width && ih == input.height && ow == output.width && oh == output.height &&
               device == input.device && format == input.pixelFormat;
    }
    void prepare(id<MTLTexture> input, id<MTLTexture> output) {
        scaler = nil;
        logged = false;
        iw = input.width;
        ih = input.height;
        ow = output.width;
        oh = output.height;
        format = input.pixelFormat;
        device = input.device;
        if (![MTLFXSpatialScalerDescriptor supportsDevice:device])
            return;
        MTLFXSpatialScalerDescriptor *d = [MTLFXSpatialScalerDescriptor new];
        d.inputWidth = iw;
        d.inputHeight = ih;
        d.outputWidth = ow;
        d.outputHeight = oh;
        d.colorTextureFormat = format;
        d.outputTextureFormat = output.pixelFormat;
        // The D3D9 final colour buffer is display-referred SDR.
        d.colorProcessingMode = MTLFXSpatialScalerColorProcessingModePerceptual;
        scaler = [d newSpatialScalerWithDevice:device];
        if (!scaler || output.storageMode != MTLStorageModePrivate ||
            (input.usage & scaler.colorTextureUsage) != scaler.colorTextureUsage ||
            (output.usage & scaler.outputTextureUsage) != scaler.outputTextureUsage) {
            fprintf(stderr, "[fable-fx] spatial fallback input=%lux%lu output=%lux%lu usage=%lu/%lu requested=%lu/%lu\n",
                    (unsigned long)iw, (unsigned long)ih, (unsigned long)ow, (unsigned long)oh,
                    (unsigned long)input.usage, (unsigned long)output.usage,
                    (unsigned long)scaler.colorTextureUsage, (unsigned long)scaler.outputTextureUsage);
            scaler = nil;
        }
    }
};

inline uint32_t spatial(const void *commands, const void *src, const void *dst) {
    @autoreleasepool {
        id<MTLCommandBuffer> cb = (__bridge id<MTLCommandBuffer>)commands;
        id<MTLTexture> input = (__bridge id<MTLTexture>)src;
        id<MTLTexture> output = (__bridge id<MTLTexture>)dst;
        if (!cb || !input || !output || cb.device != input.device || cb.device != output.device ||
            input.sampleCount != 1 || output.sampleCount != 1 ||
            output.pixelFormat != MTLPixelFormatRGBA8Unorm)
            return 0;
        // A renderer per presenter thread keeps resize and device teardown independent.
        static thread_local Spatial state;
        @try {
            if (!state.matches(input, output))
                state.prepare(input, output);
            id<MTLFXSpatialScaler> scaler = state.scaler;
            if (!scaler)
                return 0;
            scaler.inputContentWidth = input.width;
            scaler.inputContentHeight = input.height;
            scaler.colorTexture = input;
            scaler.outputTexture = output;
            [scaler encodeToCommandBuffer:cb];
            if (!state.logged) {
                state.logged = true;
                fprintf(stderr, "[fable-fx] spatial encoded input=%lux%lu output=%lux%lu color=%lu format=%lu\n",
                        (unsigned long)input.width, (unsigned long)input.height,
                        (unsigned long)output.width, (unsigned long)output.height,
                        (unsigned long)input.pixelFormat, (unsigned long)output.pixelFormat);
                [cb addCompletedHandler:^(id<MTLCommandBuffer> done) {
                    fprintf(stderr, "[fable-fx] spatial complete ok=%d gpu_ms=%.3f\n",
                            int(done.status == MTLCommandBufferStatusCompleted),
                            1000. * (done.GPUEndTime - done.GPUStartTime));
                }];
            }
            return 1;
        } @catch (NSException *exception) {
            state.scaler = nil;
            fprintf(stderr, "[fable-fx] spatial unavailable %s\n", exception.name.UTF8String);
            return 0;
        }
    }
}

inline void install() {
    const char *frames = std::getenv("FABLE_FX_INTERPOLATE");
    const bool generate = frames && std::strcmp(frames, "1") == 0;
    const char *selected = std::getenv("FABLE_FX_SCALER");
    if (generate || (selected && std::strcmp(selected, "temporal") == 0))
        motionPrograms(MTLCreateSystemDefaultDevice(), true);
    if (generate)
        recomp_fable_set_interpolation(interpolate);
    if (selected && (std::strcmp(selected, "spatial") == 0 || std::strcmp(selected, "temporal") == 0)) {
        const char *limit = std::getenv("FABLE_FX_LIMIT");
        uint32_t percent = 0;
        if (limit && std::strcmp(limit, "133") == 0) percent = 133;
        if (limit && std::strcmp(limit, "150") == 0) percent = 150;
        if (limit && std::strcmp(limit, "200") == 0) percent = 200;
        if (std::strcmp(selected, "temporal") == 0) recomp_fable_set_temporal(percent, temporal);
        else recomp_fable_set_spatial(percent, spatial);
    }
}
} // namespace fable_fx
