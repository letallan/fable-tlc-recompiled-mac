#import <Foundation/Foundation.h>
#include "fable_temporal.h"
#include <cassert>
#include <vector>
#include <array>
#include <limits>

using namespace fable_fx;
namespace {
constexpr int W = 640, H = 384;
constexpr float nearZ = .09f, farZ = 4000.f, dist = 1.f;
constexpr float a = .99f * farZ / (farZ - nearZ), b = -nearZ * a;
constexpr float sx = 1.f, sy = float(W) / H;
constexpr int step = 8;
using Pose = std::array<float, 20>;
Pose pose(float pixels) {
    return {2.f * pixels * dist / (sx * W),0,0,0, sx,0,0,0, 0,sy,0,0, 0,0,a,b, 0,0,1,0};
}
void checkCamera() {
    Camera p{}, n{};
    assert(camera(pose(0).data(), W, H, p));
    assert(camera(pose(step).data(), W, H, n));
    assert(std::abs(n.nearPlane - nearZ) < .001f);
    assert(std::abs(n.farPlane - farZ) < 30.f);
    auto point = simd_make_float4(0.f, 0.f, (a + b / dist)/.99f, 1.f);
    auto inPrevious = simd_mul(reprojection(n, p), point);
    assert(std::abs(inPrevious.x / inPrevious.w * W * .5f - step) < .01f);
    assert(continuous(n, p, 1.f / 60));
    assert(!continuous(n, p, .2f));
    n.eye.x += 8.f;
    assert(!continuous(n, p, .01f));
    Pose bad = pose(0);
    bad[7] = 100.f;
    assert(!camera(bad.data(), W, H, p));
    bad[7] = std::numeric_limits<float>::quiet_NaN();
    assert(!camera(bad.data(), W, H, p));
    // c4..c8, Steam landscape background, Bowerstone South.
    Pose town = {3946.1418f,4303.9707f,22.903858f,0, .9062032f,-.016150156f,0,-.00024414063f,
        .0041995933f,.23564386f,1.4308755f,0, .01740662f,.97670484f,-.1608998f,-.08900223f,
        .01758205f,.98654836f,-.1625214f,0};
    assert(camera(town.data(), 1920, 1200, p));
    assert(p.nearPlane > .08f && p.nearPlane < .1f && p.farPlane > 3900 && p.farPlane < 4100);
    assert(std::abs(p.verticalFov - 69.18f) < .5f);
}

using Pixels = std::vector<uint8_t>;
Pixels image(int offset) {
    Pixels pixels(W * H * 4);
    for (int y=0; y<H; y++) for (int x=0; x<W; x++) {
        int i = (y*W+x)*4;
        int u = x + offset;
        bool gold = ((u/32 + y/29) & 1);
        bool stripe = (u + 2*y) % 17 < 3;
        pixels[i+0] = gold ? 225 : 15;
        pixels[i+1] = stripe ? 220 : (gold ? 139 : 78);
        pixels[i+2] = gold ? 28 : 179;
        pixels[i+3] = 255;
    }
    return pixels;
}

double difference(const uint8_t *actual, const Pixels &wanted) {
    double sum = 0;
    for (int y=32; y<H-32; y++) for (int x=32; x<W-32; x++) for (int c=0; c<3; c++) {
        int i = (y*W+x)*4+c;
        sum += std::abs(int(actual[i]) - int(wanted[i]));
    }
    return sum / ((W-64)*(H-64)*3);
}

id<MTLTexture> upload(id<MTLDevice> gpu, const Pixels &src) {
    auto *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm
                                                                   width:W height:H mipmapped:NO];
    desc.storageMode = MTLStorageModeShared;
    desc.usage = MTLTextureUsageShaderRead;
    auto t = [gpu newTextureWithDescriptor:desc];
    [t replaceRegion:MTLRegionMake2D(0,0,W,H) mipmapLevel:0 withBytes:src.data() bytesPerRow:W*4];
    return t;
}

void checkForeground(id<MTLDevice> gpu, id<MTLCommandQueue> queue, id<MTLTexture> depth) {
    Motion motion;
    assert(motion.prepare(gpu, W, H) && motion.protect);
    auto old = image(0), shifted = old;
    // At the centre of the depth band the foreground moved four pixels
    // independently of the camera. Use a unique match for every sample.
    uint32_t seed = 7;
    for (auto &v : old) {
        seed = 1664525u * seed + 1013904223u;
        v = seed >> 24;
    }
    for (int y=0; y<H; ++y)
        std::memcpy(&shifted[y*W*4], &old[(y*W+4)*4], (W-4)*4);
    auto velocity = [gpu newBufferWithLength:W*H*4 options:MTLResourceStorageModeShared];
    auto horizontal = [&](int pixels, bool interpolate) {
        Camera now{}, prior{};
        assert(camera(pose(pixels).data(), W, H, now) && camera(pose(0).data(), W, H, prior));
        auto cb = [queue commandBuffer];
        auto pass = [MTLRenderPassDescriptor renderPassDescriptor];
        pass.depthAttachment.texture = depth;
        pass.depthAttachment.loadAction = MTLLoadActionClear;
        pass.depthAttachment.clearDepth = .948;
        pass.depthAttachment.storeAction = MTLStoreActionStore;
        [[cb renderCommandEncoderWithDescriptor:pass] endEncoding];
        assert(motion.encode(cb, depth, upload(gpu, shifted), upload(gpu, old), now, prior, interpolate));
        auto blit = [cb blitCommandEncoder];
        [blit copyFromTexture:motion.velocity sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0,0,0)
             sourceSize:MTLSizeMake(W,H,1) toBuffer:velocity destinationOffset:0
             destinationBytesPerRow:W*4 destinationBytesPerImage:W*H*4];
        [blit endEncoding];
        [cb commit];
        [cb waitUntilCompleted];
        assert(cb.status == MTLCommandBufferStatusCompleted);
        auto values = static_cast<const __fp16 *>(velocity.contents);
        return float(values[2*(5*H/8*W+W/2)]);
    };
    assert(horizontal(step, true) == 2.f);
    assert(horizontal(0, true) == 0.f);
    assert(horizontal(step, false) == 0.f);

    // A letterbox may run across the entire screen. Shared black should
    // be restored, while a subtitle that just appeared must be left alone.
    Pixels black(W*H*4, 0), text = black, fill(W*H*4, 93);
    const int glyph = (4*W+W/2)*4;
    text[glyph] = 241;
    auto desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm
                                                                  width:W height:H mipmapped:NO];
    desc.storageMode = MTLStorageModeShared;
    desc.usage = MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite;
    auto output = [gpu newTextureWithDescriptor:desc];
    [output replaceRegion:MTLRegionMake2D(0,0,W,H) mipmapLevel:0 withBytes:fill.data() bytesPerRow:W*4];
    auto cb = [queue commandBuffer];
    motion.overlay(cb, upload(gpu, text), upload(gpu, black), output);
    [cb commit];
    [cb waitUntilCompleted];
    assert(cb.status == MTLCommandBufferStatusCompleted);
    [output getBytes:fill.data() bytesPerRow:W*4 fromRegion:MTLRegionMake2D(0,0,W,H) mipmapLevel:0];
    assert(fill[glyph-4] == 0 && fill[glyph] == 93 && fill[(H/2*W+W/2)*4] == 93);
}

// Compare downsampled private MetalFX output to known integer-pixel motion.
// This catches wrong-sized source vectors, stale history and a copied endpoint.
int checkTemporal(id<MTLDevice> gpu, id<MTLCommandQueue> queue, id<MTLTexture> depth, bool pairs) {
    constexpr int width = 2 * W, height = 2 * H;
    constexpr int bytes = width * height * 4;
    auto output = [&] {
        return field(gpu, width, height, MTLPixelFormatRGBA8Unorm, MTLTextureUsageShaderRead |
                     MTLTextureUsageShaderWrite | MTLTextureUsageRenderTarget);
    };
    auto readback = [gpu newBufferWithLength:bytes*2 options:MTLResourceStorageModeShared];
    id<MTLTexture> previous = upload(gpu, image(0)), priorOutput = nil;
    auto middle = pairs ? output() : nil;
    double worst = 0, worstMid = 0;
    int passed = 0;
    for (int i = 1; i <= 20; ++i) {
        auto cb = [queue commandBuffer];
        int offset = i*step;
        auto src = upload(gpu, image(offset));
        auto target = output();
        auto now = pose(offset), last = pose(offset-step);
        bool reset = i == 1 || i == 11;
        TemporalInputs in{(__bridge void *)cb, (__bridge void *)src, (__bridge void *)previous,
            (__bridge void *)depth, (__bridge void *)target, (__bridge void *)priorOutput,
            (__bridge void *)middle, now.data(), last.data(), 1.f/60, 0,0,0,0, uint32_t(reset)};
        auto status = temporal(&in);
        bool generated = pairs && ((i >= 5 && i <= 10) || i >= 14);
        if (status != (generated ? 2u : 1u)) {
            fprintf(stderr, "temporal failed pairs=%d frame=%d status=%d\n", pairs, i, status);
            return 6;
        }
        auto blit = [cb blitCommandEncoder];
        for (int j = 0; j <= int(generated); ++j) {
            [blit copyFromTexture:j ? middle : target sourceSlice:0 sourceLevel:0
               sourceOrigin:MTLOriginMake(0,0,0) sourceSize:MTLSizeMake(width,height,1)
               toBuffer:readback destinationOffset:bytes*j destinationBytesPerRow:width*4
               destinationBytesPerImage:bytes];
        }
        [blit endEncoding];
        [cb commit];
        [cb waitUntilCompleted];
        if (cb.status != MTLCommandBufferStatusCompleted) {
            fprintf(stderr, "temporal GPU failed %s\n", cb.error.localizedDescription.UTF8String);
            return 7;
        }
        for (int j = 0; j <= int(generated); ++j) {
            auto data = static_cast<const uint8_t *>(readback.contents) + bytes*j;
            Pixels small(W*H*4);
            for (int y=0; y<H; y++) for (int x=0; x<W; x++) for (int c=0; c<3; c++) {
                auto p = data + (y*2*width + x*2)*4+c;
                small[(y*W+x)*4+c] = (p[0] + p[4] + p[width*4] + p[width*4+4] + 2)/4;
            }
            double real = difference(small.data(), image(offset));
            double mid = difference(small.data(), image(offset-step/2));
            double before = difference(small.data(), image(offset-step));
            if (!j) worst = std::max(worst, real);
            else worstMid = std::max(worstMid, mid);
            if ((!j && (real >= 15 || real >= mid)) ||
                (j && (mid >= 18 || mid >= std::min(before, real)))) {
                fprintf(stderr, "temporal image mismatch generated=%d frame=%d errors %.3f %.3f %.3f\n",
                        j, i, before, mid, real);
                return 8;
            }
            ++passed;
        }
        priorOutput = target;
        previous = src;
    }
    printf("Temporal pairs=%d checked=%d worst real=%.2f mid=%.2f\n", pairs, passed, worst, worstMid);
    return 0;
}

// A stationary game prompt in the middle must survive interpolation and
// changes in effective UI scale. Also try a partially transparent corner.
Pixels withUI(int offset) {
    Pixels data = image(offset);
    for (int y=0;y<H;++y) for (int x=0;x<W;++x) {
        const int i = (W*y+x)*4;
        if (x>=220 && x<420 && y>=160 && y<210) {
            data[i] = 23; data[i+1] = 217; data[i+2] = 149;
        } else if (x>=420 && x<586 && y>=40 && y<120) {
            for (int c=0;c<3;c++) data[i+c] = (data[i+c]+240)/2;
        }
    }
    return data;
}

int run() {
    checkCamera();
    auto gpu = MTLCreateSystemDefaultDevice();
    if (!gpu) return 2;
    assert(!motionPrograms(nil, true));
    auto job = motionPrograms(gpu, true);
    assert(job && job == motionPrograms(gpu, true));
    // Only the test waits. The presenter falls back to real frames while
    // the asynchronous pipelines are still compiling.
    for (int i = 0; i < 500 && !motionReady(gpu); ++i) [NSThread sleepForTimeInterval:.01];
    assert(motionReady(gpu) && job->pipeline && job->protect);
    Motion resized;
    assert(resized.prepare(gpu, W / 2, H / 2));
    assert(resized.pipeline == job->pipeline && resized.protect == job->protect);
    assert(resized.prepare(gpu, W, H));
    assert(resized.pipeline == job->pipeline && resized.velocity.width == W);
    auto queue = [gpu newCommandQueue];
    auto *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatDepth32Float_Stencil8
                                                                   width:W height:H mipmapped:NO];
    desc.storageMode = MTLStorageModePrivate;
    desc.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget;
    auto depth = [gpu newTextureWithDescriptor:desc];
    checkForeground(gpu, queue, depth);
    auto target = field(gpu, W, H, MTLPixelFormatRGBA8Unorm, MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite);
    auto readback = [gpu newBufferWithLength:W*H*4 options:MTLResourceStorageModeShared];
    id<MTLTexture> previous = upload(gpu, image(0));
    int good = 0;
    for (int i=1; i<=30; ++i) {
        auto cb = [queue commandBuffer];
        auto pass = [MTLRenderPassDescriptor renderPassDescriptor];
        pass.depthAttachment.texture = depth;
        pass.depthAttachment.loadAction = MTLLoadActionClear;
        pass.depthAttachment.clearDepth = a + b / dist;
        pass.depthAttachment.storeAction = MTLStoreActionStore;
        [[cb renderCommandEncoderWithDescriptor:pass] endEncoding];
        int offset = i * step;
        auto src = upload(gpu, image(offset));
        bool reset = i == 1 || i == 11;
        // The switch on frame 21 must re-prime the history independently.
        const bool split = i > 20;
        auto combined = split ? upload(gpu, withUI(offset)) : nil;
        auto oldCombined = split ? upload(gpu, withUI(offset-step)) : nil;
        bool prime = ((i-1) % 10) < 3;
        int status = interpolate((__bridge void *)cb, (__bridge void *)src, (__bridge void *)previous,
            (__bridge void *)depth, (__bridge void *)target, pose(offset).data(),
            pose(offset-step).data(), 1.f/60, reset,
            (__bridge void *)combined, (__bridge void *)oldCombined);
        if (status != (prime ? 1 : 2)) {
            fprintf(stderr, "interpolation failed on frame %d status=%d\n", i, status);
            return 3;
        }
        auto blit = [cb blitCommandEncoder];
        [blit copyFromTexture:target sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0,0,0)
             sourceSize:MTLSizeMake(W,H,1) toBuffer:readback destinationOffset:0
             destinationBytesPerRow:W*4 destinationBytesPerImage:W*H*4];
        [blit endEncoding];
        [cb commit];
        [cb waitUntilCompleted];
        if (cb.status != MTLCommandBufferStatusCompleted) {
            fprintf(stderr, "GPU failed %s\n", cb.error.localizedDescription.UTF8String);
            return 4;
        }
        previous = src;
        if (prime) continue;
        auto data = static_cast<const uint8_t *>(readback.contents);
        if (split) {
            for (int y=160;y<210;++y) for (int x=220;x<420;++x) {
                const auto p = data + 4*(y*W+x);
                assert(p[0]==23 && p[1]==217 && p[2]==149);
            }
        }
        auto display = split ? withUI : image;
        double mid = difference(data, display(offset-step/2));
        double left = difference(data, display(offset-step));
        double right = difference(data, display(offset));
        fprintf(stderr, "frame=%d errors previous=%.2f mid=%.2f current=%.2f\n", i,left,mid,right);
        if (mid < .75 * std::min(left, right) && mid < 9.) ++good;
    }
    if (good != 21) return 5;
    printf("MetalFX interpolation passed on %s (%d midpoints, 3 history resets and separate UI)\n", gpu.name.UTF8String, good);
    if (int status = checkTemporal(gpu, queue, depth, false)) return status;
    return checkTemporal(gpu, queue, depth, true);
}
} // namespace

int main() {
    @autoreleasepool { return run(); }
}
