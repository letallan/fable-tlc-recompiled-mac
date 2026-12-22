import AppKit
import SwiftUI

let gold = Color(red: 0.94, green: 0.82, blue: 0.57)
let ivory = Color(red: 0.96, green: 0.94, blue: 0.87)
let muted = Color(red: 0.70, green: 0.74, blue: 0.71)
let forest = Color(red: 0.065, green: 0.101, blue: 0.097)

struct FableButton: ButtonStyle {
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 17, weight: .semibold)).foregroundStyle(forest)
            .frame(maxWidth: .infinity).frame(height: 46)
            .background(gold, in: RoundedRectangle(cornerRadius: 9))
            .brightness(configuration.isPressed ? -0.10 : 0)
            .opacity(enabled ? 1 : 0.43)
            .contentShape(Rectangle())
    }
}

struct Cover: View {
    let image: NSImage?
    static let woodland = Bundle.main.url(forResource: "Woodland", withExtension: "png")
        .flatMap { NSImage(contentsOf: $0) }
    var body: some View {
        GeometryReader { geo in
            ZStack(alignment: .bottom) {
                if let image {
                    // Draw only the original forest artwork below the bitmap's embedded logo.
                    Image(nsImage: image).resizable().interpolation(.high)
                        .frame(width: geo.size.height * 1.86, height: geo.size.height * 1.395)
                        .frame(width: geo.size.width, height: geo.size.height, alignment: .bottom)
                        .offset(x: 10, y: 12).accessibilityHidden(true)
                } else if let artwork = Self.woodland {
                    Image(nsImage: artwork).resizable().interpolation(.high).scaledToFill()
                        .frame(width: geo.size.width, height: geo.size.height)
                        .accessibilityHidden(true)
                }
                LinearGradient(colors: [.black.opacity(0.25), .clear, .black.opacity(0.1), forest],
                               startPoint: .top, endPoint: .bottom)
                LinearGradient(colors: [.clear, forest.opacity(0.36)],
                               startPoint: .leading, endPoint: .trailing)
                VStack(spacing: 9) {
                    Text("FABLE").font(.custom("Baskerville", size: 78)).tracking(8)
                        .foregroundStyle(ivory).shadow(color: .black, radius: 5)
                    HStack(spacing: 10) {
                        Rectangle().frame(width: 29, height: 1)
                        Text("THE LOST CHAPTERS").font(.custom("Baskerville-SemiBold", size: 15)).tracking(3.1)
                        Rectangle().frame(width: 29, height: 1)
                    }.foregroundStyle(gold)
                }.padding(.bottom, 53)
            }.frame(width: geo.size.width, height: geo.size.height).clipped()
        }
    }
}
