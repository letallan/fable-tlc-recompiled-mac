#pragma once

// Fable TLC projects the world into the first 99% of the depth range.
// Landscape shaders subtract c4.xyz from each position before applying
// the four rows c5..c8. Keep this relative form to avoid subtracting
// thousands of world units at a near plane just under 0.1 units.
#include <simd/simd.h>
#include <cmath>
#include <algorithm>
#include <cstdint>
#include <cstring>

namespace fable_fx {

struct Camera {
    simd_float4x4 projection, view, clip;
    simd_float3 eye;
    simd_float3 forward;
    float nearPlane, farPlane, verticalFov, range;
};

inline simd_float4x4 translation(simd_float3 delta) {
    auto t = matrix_identity_float4x4;
    t.columns[3] = simd_make_float4(delta, 1.f);
    return t;
}

inline bool camera(const float *constants, unsigned width, unsigned height, Camera &out) {
    if (!constants || !width || !height)
        return false;
    for (int i = 0; i < 20; ++i)
        if (!std::isfinite(constants[i])) return false;

    simd_float4 row[5];
    std::memcpy(row, constants, sizeof(row));
    auto x = row[1], y = row[2], z = row[3], w = row[4];
    const float sx = simd_length(x.xyz), sy = simd_length(y.xyz);
    if (sx <= .05f || sy <= .05f || sy > 30.f ||
        std::abs(simd_length(w.xyz) - 1.f) > .005f ||
        std::abs(simd_dot(x.xyz, y.xyz) / (sx * sy)) > .005f ||
        std::abs(simd_dot(x.xyz, w.xyz) / sx) > .005f ||
        std::abs(simd_dot(y.xyz, w.xyz) / sy) > .005f ||
        std::abs((sy / sx) * float(height) / float(width) - 1.f) > .08f ||
        std::max({std::abs(x.w), std::abs(y.w), std::abs(w.w)}) > .05f)
        return false;

    float a = simd_dot(z.xyz, w.xyz) / simd_dot(w.xyz, w.xyz);
    const float b = z.w - a * w.w;
    const float range = a < 1.f ? .99f : 1.f;
    if (a <= range || a > range + .03f || b >= -.001f ||
        simd_length(z.xyz - a * w.xyz) > .001f)
        return false;
    const float nearPlane = -b / a;
    const float farPlane = -b / (a - range);
    if (nearPlane >= farPlane || farPlane > 1.e6f || nearPlane > 10.f)
        return false;

    // Present a conventional 0..1 depth image and matching matrices to MetalFX.
    out.range = range;
    out.nearPlane = nearPlane;
    out.farPlane = farPlane;
    out.verticalFov = 114.591559f * std::atan(1.f / sy);
    out.forward = w.xyz;
    out.eye = row[0].xyz;
    out.clip = simd_matrix_from_rows(x, y, z / range, w);
    auto view = simd_matrix_from_rows(x / sx, y / sy, w, simd_make_float4(0.f, 0.f, 0.f, 1.f));
    out.view = simd_mul(view, translation(-out.eye));
    out.projection = simd_matrix_from_rows(
        simd_make_float4(sx, 0.f, 0.f, 0.f), simd_make_float4(0.f, sy, 0.f, 0.f),
        simd_make_float4(0.f, 0.f, a / range, b / range), simd_make_float4(0.f, 0.f, 1.f, 0.f));
    return true;
}

inline bool continuous(const Camera &now, const Camera &previous, float seconds) {
    return seconds > 0.f && seconds < .1f &&
           simd_distance(now.eye, previous.eye) < 3.f &&
           simd_dot(now.forward, previous.forward) > .93f &&
           std::abs(now.verticalFov - previous.verticalFov) < 6.f;
}

inline simd_float4x4 reprojection(const Camera &now, const Camera &previous) {
    return simd_mul(previous.clip, simd_mul(translation(now.eye - previous.eye), simd_inverse(now.clip)));
}

} // namespace fable_fx
