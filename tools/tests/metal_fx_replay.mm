// Offline comparison on the same GPU. Each run analyses three 21-frame
// snapshots of real Fable camera motion. Interpolate the even frames and
// compare to withheld odd frames. Actual game intervals may be uneven.
#import <Foundation/Foundation.h>
#include "fable_interpolation.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>
#include <cstring>

namespace {
using namespace fable_fx;
struct Input {
    ReferenceFrame frame{};
    NSData *file;
    const uint8_t *color() const {
        return static_cast<const uint8_t *>(file.bytes) + sizeof(ReferenceFrame);
    }
    const uint8_t *depth() const {
        return color() + size_t(frame.pitch) * frame.height;
    }
    const uint8_t *scene() const {
        return frame.version == 2 ? depth() + size_t(frame.pitch) * frame.height : color();
    }
    bool load(NSString *directory, unsigned index) {
        auto filename = [NSString stringWithFormat:@"reference-%04u.bin", index];
        auto name = [directory stringByAppendingPathComponent:filename];
        file = [NSData dataWithContentsOfFile:name options:NSDataReadingMappedIfSafe error:nil];
        if (!file || file.length < sizeof(frame)) return false;
        std::memcpy(&frame, file.bytes, sizeof(frame));
        return frame.index == index && (frame.version == 1 || frame.version == 2) &&
               frame.format == MTLPixelFormatRGBA8Unorm &&
               frame.width > 0 && frame.width <= 2048 && frame.height > 0 && frame.height <= 1280 &&
               frame.pitch >= frame.width * 4 && frame.pitch <= 8192 &&
               file.length == sizeof(frame) + size_t(frame.pitch) * frame.height * (frame.version + 1);
    }
};

struct Metric {
    uint64_t count=0, total=0, large=0, hold=0, blend=0;
    void add(const uint8_t *p, const uint8_t *r, const uint8_t *n, const uint8_t *g) {
        int error=0;
        for (int c=0; c<3; ++c) {
            error += std::abs(int(g[c])-r[c]);
            hold += std::abs(int(p[c])-r[c]);
            blend += std::abs((p[c]+n[c]+1)/2-r[c]);
        }
        total += error;
        large += error > 3*24;
        ++count;
    }
    void dump(const char *region) const {
        double n = std::max<uint64_t>(1, count);
        printf(" %s=%.3f hold=%.3f blend=%.3f large=%.2f%%",region,total/(3*n),hold/(3*n),blend/(3*n),100.*large/n);
    }
};
struct Metrics {
    Metric total, hero, hud, still, near, sharp, black, ui, border;
    int count=0;
    double msec=0;
    void add(const Input &left, const Input &ref, const Input &right, const uint8_t *out, double ms) {
        const auto w=ref.frame.width, h=ref.frame.height;
        for (unsigned y=0; y<h; ++y) for (unsigned x=0; x<w; ++x) {
            size_t i = size_t(y)*ref.frame.pitch + x*4;
            auto p=left.color()+i, r=ref.color()+i, n=right.color()+i, g=out+i;
            total.add(p,r,n,g);
            if (ref.frame.version == 2) {
                auto behind = ref.scene() + i;
                int visible = 0;
                for (int c=0; c<3; ++c) visible += std::abs(int(behind[c])-r[c]);
                if (visible > 12) ui.add(p,r,n,g);
                else if (x>.2*w && x<.8*w) border.add(p,r,n,g);
            }
            if (x>.425*w && x<.575*w && y>.418*h && y<.965*h) hero.add(p,r,n,g);
            if (x>.39*w && x<.61*w && y>.38*h && y<.965*h) {
                float d;
                std::memcpy(&d, ref.depth()+i, sizeof(float));
                if (d>=.93f && d<=.956f) {
                    if (y>.418*h) near.add(p,r,n,g);
                    // Measure high-contrast detail in the reference image.
                    // Flat foreground pixels can hide errors along a contour.
                    auto above=r-ref.frame.pitch, leftPixel=r-4;
                    int gradient=0;
                    for (int c=0; c<3; ++c)
                        gradient+=std::abs(int(r[c])-above[c])+std::abs(int(r[c])-leftPixel[c]);
                    if (gradient>75) sharp.add(p,r,n,g);
                }
            }
            if ((y<h*.06 || y>h*.94) &&
                r[0]+r[1]+r[2]+n[0]+n[1]+n[2]+p[0]+p[1]+p[2]==0)
                black.add(p,r,n,g);
            if ((x<.19*w || x>.81*w) && (y<.122*h || y>.891*h)) {
                hud.add(p,r,n,g);
                if (std::memcmp(p,r,3)==0 && std::memcmp(r,n,3)==0) still.add(p,r,n,g);
            }
        }
        ++count;
        msec+=ms;
    }
    void dump() const {
        printf("samples=%d gpu_ms=%.3f", count, msec / std::max(1,count));
        total.dump("rgb"); hero.dump("center"); near.dump("near"); hud.dump("corners"); still.dump("static");
        if (sharp.count) sharp.dump("sharp");
        if (black.count) black.dump("black");
        if (ui.count) ui.dump("ui");
        if (border.count) border.dump("world");
        printf("\n");
    }
};

void save(NSString *directory, unsigned frame, NSString *label, const ReferenceFrame &info, const uint8_t *rgb) {
    auto filename = [NSString stringWithFormat:@"replay-%04u-%@.ppm", frame, label];
    auto name = [directory stringByAppendingPathComponent:filename];
    auto file = std::fopen(name.fileSystemRepresentation, "wbx");
    if (!file) return;
    std::fprintf(file, "P6\n%u %u\n255\n", info.width, info.height);
    std::vector<uint8_t> row(info.width*3);
    for (unsigned y=0; y<info.height; ++y) {
        for (unsigned x=0; x<info.width; ++x)
            std::memcpy(&row[x*3], rgb+y*info.pitch+x*4, 3);
        std::fwrite(row.data(), row.size(), 1, file);
    }
    std::fclose(file);
}

int sequence(NSString *directory, unsigned first, id<MTLCommandQueue> queue, Metrics &all,
             NSString *previews) {
    auto gpu = queue.device;
    Input previous;
    if (!previous.load(directory, first)) return 3;
    auto info = previous.frame;
    const auto w = info.width, h = info.height, pitch = info.pitch;
    const size_t bytes = size_t(pitch)*h;
    auto old = field(gpu, w, h, MTLPixelFormatRGBA8Unorm, MTLTextureUsageShaderRead);
    auto src = field(gpu, w, h, MTLPixelFormatRGBA8Unorm, MTLTextureUsageShaderRead);
    auto z = field(gpu, w, h, MTLPixelFormatDepth32Float, MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget);
    auto dst = field(gpu, w, h, MTLPixelFormatRGBA8Unorm, MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite);
    const bool split = info.version == 2 && !std::getenv("FABLE_REPLAY_BAKED_UI");
    auto ui = split ? field(gpu, w, h, MTLPixelFormatRGBA8Unorm, MTLTextureUsageShaderRead) : nil;
    auto oldUI = split ? field(gpu, w, h, MTLPixelFormatRGBA8Unorm, MTLTextureUsageShaderRead) : nil;
    auto input = [gpu newBufferWithLength:bytes*(split ? 5 : 3) options:MTLResourceStorageModeShared];
    auto output = [gpu newBufferWithLength:bytes options:MTLResourceStorageModeShared];
    if (!old || !src || !z || !dst || !input || !output || (split && (!ui || !oldUI))) return 4;
    Metrics local;
    for (unsigned i=2; i<=20; i+=2) {
        @autoreleasepool {
            Input mid, current;
            if (!mid.load(directory,first+i-1) || !current.load(directory,first+i)) return 3;
            for (auto *x : {&mid, &current}) {
                if (x->frame.width != w || x->frame.height != h || x->frame.pitch != pitch ||
                    x->frame.version != info.version) return 5;
            }
            auto data = static_cast<uint8_t *>(input.contents);
            std::memcpy(data,split ? previous.scene() : previous.color(),bytes);
            std::memcpy(data+bytes,split ? current.scene() : current.color(),bytes);
            std::memcpy(data+bytes*2,current.depth(),bytes);
            if (split) {
                std::memcpy(data+bytes*3,current.color(),bytes);
                std::memcpy(data+bytes*4,previous.color(),bytes);
            }
            auto copy = [queue commandBuffer];
            auto blit = [copy blitCommandEncoder];
            int index=0;
            for (id<MTLTexture> tex : {old,src,z,ui,oldUI}) {
                if (!tex) continue;
                [blit copyFromBuffer:input sourceOffset:bytes*index sourceBytesPerRow:pitch
                  sourceBytesPerImage:bytes sourceSize:MTLSizeMake(w,h,1) toTexture:tex
                  destinationSlice:0 destinationLevel:0 destinationOrigin:MTLOriginMake(0,0,0)];
                ++index;
            }
            [blit endEncoding];
            [copy commit];
            auto cb = [queue commandBuffer];
            const auto dt = mid.frame.seconds + current.frame.seconds;
            auto status = interpolate((__bridge void *)cb, (__bridge void *)src, (__bridge void *)old,
                (__bridge void *)z, (__bridge void *)dst, current.frame.pose, previous.frame.pose, dt, i == 2,
                (__bridge void *)ui, (__bridge void *)oldUI);
            [cb commit];
            auto read = [queue commandBuffer];
            blit = [read blitCommandEncoder];
            [blit copyFromTexture:dst sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0,0,0)
                sourceSize:MTLSizeMake(w,h,1) toBuffer:output destinationOffset:0
                destinationBytesPerRow:pitch destinationBytesPerImage:bytes];
            [blit endEncoding];
            [read commit];
            [read waitUntilCompleted];
            for (id<MTLCommandBuffer> batch : {copy,cb,read}) {
                if (batch.status != MTLCommandBufferStatusCompleted) {
                    fprintf(stderr,"GPU error %s\n",batch.error.localizedDescription.UTF8String);
                    return 6;
                }
            }
            if (status == 2) {
                auto pixels=static_cast<const uint8_t *>(output.contents);
                const double ms = 1000.*(cb.GPUEndTime-cb.GPUStartTime);
                for (auto *m : {&all, &local}) m->add(previous,mid,current,pixels,ms);
                if (previews && i==14) {
                    save(previews,first+i-1,@"reference",info,mid.color());
                    save(previews,first+i-1,@"interpolated",info,pixels);
                }
            } else if (i>6) {
                fprintf(stderr,"frame %u skipped dt=%.5f status=%u\n",first+i,dt,status);
            }
            previous=current;
        }
    }
    printf("start=%u ", first);
    local.dump();
    // Three warm-up pairs, then seven midpoints. A dropped hard frame
    // must not silently improve the aggregate score of one variant.
    return local.count == 7 ? 0 : 7;
}
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if ((argc != 2 && argc != 3) || !argv[1][0]) return 1;
        auto gpu = MTLCreateSystemDefaultDevice();
        auto queue = [gpu newCommandQueue];
        if (!queue) return 2;
        Metrics all;
        auto directory = [NSString stringWithUTF8String:argv[1]];
        NSString *previews = argc == 3 ? [NSString stringWithUTF8String:argv[2]] : nil;
        for (unsigned start : {900,2100,3900}) {
            if (int status=sequence(directory,start,queue,all,previews)) return status;
        }
        printf("combined ");
        all.dump();
    }
    return 0;
}
