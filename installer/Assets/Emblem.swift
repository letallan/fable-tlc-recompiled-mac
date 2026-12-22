// An open book and a four-point star for the launcher, a descending
// arrow for the installer. Render vector paths at each native icon size.
import CoreGraphics
import Foundation
import ImageIO

let rgb = CGColorSpace(name: CGColorSpace.sRGB)!
func ink(_ hex: Int, alpha: CGFloat = 1) -> CGColor {
    CGColor(colorSpace: rgb, components: [CGFloat(hex >> 16) / 255, CGFloat((hex >> 8) & 255) / 255,
                                         CGFloat(hex & 255) / 255, alpha])!
}
let gold = ink(0xf4d093)
let light = ink(0xffefbf)
let pine = ink(0x102222)
func point(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: x, y: y) }

func drawIcon(size: Int, installer: Bool) -> CGImage {
    let c = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8, bytesPerRow: size * 4,
                      space: rgb, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let scale = CGFloat(size) / 1024
    c.scaleBy(x: scale, y: scale)
    let small = size < 64
    let inset: CGFloat = small ? 74 : 100
    let edge = CGRect(x: inset, y: inset, width: 1024 - inset * 2, height: 1024 - inset * 2)
    func tile(_ amount: CGFloat) -> CGPath {
        CGPath(roundedRect: edge.insetBy(dx: amount, dy: amount), cornerWidth: 188 - amount,
               cornerHeight: 188 - amount, transform: nil)
    }
    func fill(_ shape: CGPath, _ color: CGColor) {
        c.addPath(shape)
        c.setFillColor(color)
        c.fillPath()
    }
    func line(_ shape: CGPath, _ color: CGColor, _ width: CGFloat) {
        c.addPath(shape)
        c.setStrokeColor(color)
        c.setLineCap(.round)
        c.setLineJoin(.round)
        c.setLineWidth(width)
        c.strokePath()
    }
    func gradient(_ shape: CGPath, _ colors: [CGColor], _ from: CGPoint, _ to: CGPoint) {
        c.saveGState()
        c.addPath(shape)
        c.clip()
        let ramp = CGGradient(colorsSpace: rgb, colors: colors as CFArray, locations: nil)!
        c.drawLinearGradient(ramp, start: from, end: to, options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
        c.restoreGState()
    }
    func star(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat, _ stretch: CGFloat = 1) -> CGPath {
        let path = CGMutablePath()
        let h = stretch * r
        path.move(to: point(x, y + h))
        for (sx, sy) in [(1.0, 1.0), (1.0, -1.0), (-1.0, -1.0), (-1.0, 1.0)] {
            let px = CGFloat(sx) * r, py = CGFloat(sy) * h
            let corner = point(x + px * 0.18, y + py * 0.18)
            path.addQuadCurve(to: point(sx == sy ? x + px : x, sx == sy ? y : y + py), control: corner)
        }
        path.closeSubpath()
        return path
    }

    c.saveGState()
    c.setShadow(offset: CGSize(width: 0, height: -12 * scale), blur: 20 * scale, color: ink(0, alpha: 0.46))
    fill(tile(0), pine)
    c.restoreGState()
    gradient(tile(0), [ink(0x526554), ink(0x243b34), pine, ink(0x0d191b)], point(415, 943), point(531, 100))
    c.saveGState()
    c.addPath(tile(0))
    c.clip()
    let glow = CGGradient(colorsSpace: rgb, colors: [ink(0xffdd85, alpha: 0.27),
                          ink(0xdbc16d, alpha: 0)] as CFArray, locations: nil)!
    c.drawRadialGradient(glow, startCenter: point(512, 600), startRadius: 0,
                         endCenter: point(512, 600), endRadius: 418, options: [])
    c.restoreGState()
    if !small {
        line(tile(3), ink(0xfff0cc, alpha: 0.26), 5)
        line(tile(32), ink(0xf2da9a, alpha: 0.54), 5)
        line(tile(43), ink(0xf2da9a, alpha: 0.15), 2)
        for (x, y, radius) in [(281, 701, 18), (733, 674, 19), (651, 766, 12), (385, 738, 10)] {
            fill(star(CGFloat(x), CGFloat(y), CGFloat(radius), 1.21), light)
        }
    }

    for flipped in [false, true] {
        c.saveGState()
        if flipped { c.translateBy(x: 1024, y: 0); c.scaleBy(x: -1, y: 1) }
        let binding = CGMutablePath()
        binding.move(to: point(221, 543))
        binding.addLine(to: point(221, 291))
        binding.addCurve(to: point(512, 223), control1: point(343, 302), control2: point(420, 286))
        line(binding, ink(0x0a1918), small ? 52 : 35)
        line(binding, ink(0xd0a76d), small ? 34 : 19)
        let page = CGMutablePath()
        page.move(to: point(264, 586))
        page.addCurve(to: point(501, 506), control1: point(369, 585), control2: point(433, 563))
        page.addLine(to: point(501, 274))
        page.addCurve(to: point(264, 339), control1: point(434, 323), control2: point(352, 342))
        page.closeSubpath()
        gradient(page, [light, gold, ink(0xbd8b52)], point(266, 536), point(506, 400))
        if !small {
            let curve = CGMutablePath()
            curve.move(to: point(280, 565))
            curve.addCurve(to: point(483, 499), control1: point(361, 566), control2: point(423, 548))
            line(curve, ink(0xfffae1, alpha: 0.85), 6)
            let crease = CGMutablePath()
            crease.move(to: point(280, 356))
            crease.addQuadCurve(to: point(480, 308), control: point(381, 357))
            line(crease, ink(0x84532d, alpha: 0.45), 5)
        }
        c.restoreGState()
    }

    c.saveGState()
    c.setShadow(offset: .zero, blur: 24 * scale, color: ink(0xf8cb62, alpha: 0.58))
    if installer {
        let arrow = CGMutablePath()
        arrow.move(to: point(512, 782))
        arrow.addLine(to: point(512, 558))
        arrow.move(to: point(417, 655))
        arrow.addLine(to: point(512, 554))
        arrow.addLine(to: point(607, 655))
        line(arrow, light, small ? 61 : 39)
    } else {
        let shine = star(512, 676, small ? 163 : 139, 1.12)
        gradient(shine, [light, gold], point(512, 757), point(512, 538))
        if !small { fill(star(512, 676, 43, 1.12), ink(0xfffbda)) }
    }
    c.restoreGState()
    return c.makeImage()!
}

for path in CommandLine.arguments.dropFirst() {
    let folder = URL(fileURLWithPath: path, isDirectory: true)
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    for points in [16, 32, 128, 256, 512] {
        for density in [1, 2] {
            let suffix = density == 2 ? "@2x" : ""
            let file = folder.appendingPathComponent("icon_\(points)x\(points)\(suffix).png")
            let output = CGImageDestinationCreateWithURL(file as CFURL, "public.png" as CFString, 1, nil)!
            let icon = drawIcon(size: points * density, installer: folder.lastPathComponent == "installer.iconset")
            CGImageDestinationAddImage(output, icon, nil)
            precondition(CGImageDestinationFinalize(output))
        }
    }
}
