#pragma once

// Explicit QA only. Copy the two real inputs and the generated midpoint
// before presentation. Never read a texture back in the normal game loop.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <vector>

namespace fable_fx {
inline void inspectPair(id<MTLCommandBuffer> cb, id<MTLTexture> previous, id<MTLTexture> midpoint,
                        id<MTLTexture> current, unsigned index) {
    if (index != 540 && index != 1320 && index != 2520) return;
    const auto *dir = std::getenv("FABLE_FX_INSPECT");
    if (!dir || !dir[0]) return;
    auto directory = [NSString stringWithUTF8String:dir];
    const NSUInteger width = current.width, height = current.height;
    const NSUInteger pitch = (width * 4 + 255u) & ~NSUInteger(255);
    const NSUInteger bytes = pitch * height;
    const bool bgra = current.pixelFormat == MTLPixelFormatBGRA8Unorm;
    if (bytes > 64u * 1024u * 1024u || previous.width != width || previous.height != height ||
        midpoint.width != width || midpoint.height != height ||
        (!bgra && current.pixelFormat != MTLPixelFormatRGBA8Unorm)) return;
    auto buffer = [cb.device newBufferWithLength:bytes * 3 options:MTLResourceStorageModeShared];
    if (!buffer) return;
    auto blit = [cb blitCommandEncoder];
    NSUInteger offset = 0;
    for (id<MTLTexture> texture : {previous, midpoint, current}) {
        [blit copyFromTexture:texture sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0,0,0)
                   sourceSize:MTLSizeMake(width,height,1) toBuffer:buffer destinationOffset:offset
            destinationBytesPerRow:pitch destinationBytesPerImage:bytes];
        offset += bytes;
    }
    [blit endEncoding];
    [cb addCompletedHandler:^(id<MTLCommandBuffer> done) {
        if (done.status != MTLCommandBufferStatusCompleted) return;
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
            @autoreleasepool {
                const auto *data = static_cast<const uint8_t *>(buffer.contents);
                std::vector<uint8_t> row(width * 3);
                uint64_t before = 0, after = 0, full = 0;
                for (unsigned i = 0; i < 3; ++i) {
                    const char *names[] = {"previous", "midpoint", "current"};
                    auto filename = [NSString stringWithFormat:@"fx-%04u-%s.ppm", index, names[i]];
                    auto path = [directory stringByAppendingPathComponent:filename];
                    FILE *file = std::fopen(path.fileSystemRepresentation, "wbx");
                    if (!file) return;
                    std::fprintf(file, "P6\n%lu %lu\n255\n", (unsigned long)width, (unsigned long)height);
                    for (NSUInteger y = 0; y < height; ++y) {
                        auto *p = data + y * pitch;
                        for (NSUInteger x = 0; x < width; ++x) {
                            for (NSUInteger c = 0; c < 3; ++c) {
                                auto j = x * 4 + (bgra ? 2-c : c);
                                row[x*3+c] = p[i*bytes+j];
                                if (i == 1) {
                                    before += std::abs(int(p[j]) - int(p[bytes+j]));
                                    after += std::abs(int(p[2*bytes+j]) - int(p[bytes+j]));
                                    full += std::abs(int(p[2*bytes+j]) - int(p[j]));
                                }
                            }
                        }
                        if (std::fwrite(row.data(), 1, row.size(), file) != row.size()) break;
                    }
                    if (std::fclose(file)) return;
                }
                const auto count = double(width*height*3);
                std::fprintf(stderr, "[fable-fx] inspection frame=%u before=%.4f after=%.4f full=%.4f\n",
                             index, before/count, after/count, full/count);
            }
        });
    }];
}

// Save short runs of adjacent *real* inputs for objective interpolation QA.
// The game never reads these files. QA replays even frames on Metal and
// compares each interpolated image to the corresponding withheld odd frame.
struct ReferenceFrame {
    uint32_t version, index, width, height, pitch, format;
    float seconds, pose[20];
};
static_assert(sizeof(ReferenceFrame) == 108);

inline void captureReference(id<MTLCommandBuffer> cb, id<MTLTexture> src, id<MTLTexture> depth,
                             const float *pose, float seconds, unsigned index, const char *path,
                             id<MTLTexture> ui = nil) {
    if (!((index >= 900 && index <= 920) || (index >= 2100 && index <= 2120) ||
          (index >= 3900 && index <= 3920))) return;
    if (depth.pixelFormat != MTLPixelFormatDepth32Float_Stencil8 ||
        src.pixelFormat != MTLPixelFormatRGBA8Unorm || src.width != depth.width ||
        src.height != depth.height || src.width > 2048 || src.height > 1280) return;
    const NSUInteger pitch = (src.width * 4 + 255u) & ~NSUInteger(255);
    const NSUInteger bytes = pitch * src.height;
    const unsigned planes = ui ? 3 : 2;
    auto buffer = [cb.device newBufferWithLength:bytes * planes options:MTLResourceStorageModeShared];
    if (!buffer) return;
    auto blit = [cb blitCommandEncoder];
    if (!blit) return;
    for (unsigned i = 0; i < planes; ++i) {
        auto texture = i == 1 ? depth : (i == 0 && ui ? ui : src);
        [blit copyFromTexture:texture sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0,0,0)
                   sourceSize:MTLSizeMake(src.width,src.height,1) toBuffer:buffer destinationOffset:i*bytes
            destinationBytesPerRow:pitch destinationBytesPerImage:bytes
            options:i == 1 ? MTLBlitOptionDepthFromDepthStencil : MTLBlitOptionNone];
    }
    [blit endEncoding];
    ReferenceFrame frame{ui ? 2u : 1u,index,uint32_t(src.width),uint32_t(src.height),uint32_t(pitch),
                         uint32_t(src.pixelFormat),seconds,{}};
    std::memcpy(frame.pose, pose, sizeof(frame.pose));
    auto filename = [NSString stringWithFormat:@"reference-%04u.bin", index];
    auto file = [[NSString stringWithUTF8String:path] stringByAppendingPathComponent:filename];
    [cb addCompletedHandler:^(id<MTLCommandBuffer> done) {
        if (done.status != MTLCommandBufferStatusCompleted) return;
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
            @autoreleasepool {
                FILE *out = std::fopen(file.fileSystemRepresentation, "wbx");
                if (!out) return;
                const bool ok = std::fwrite(&frame, sizeof(frame), 1, out) == 1 &&
                                std::fwrite(buffer.contents, bytes, planes, out) == planes;
                const bool closed = std::fclose(out) == 0;
                if (!ok || !closed) std::fprintf(stderr, "[fable-fx] reference write failed frame=%u\n", frame.index);
            }
        });
    }];
}
} // namespace fable_fx
