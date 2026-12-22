import AppKit

// Construct local in-memory event pairs only. No OS post, tap or permission prompt.
@main
struct CheckKeys {
    static func main() {
        var map = ContextKeyMap()
        func fn(_ held: Bool) {
            let event = CGEvent(keyboardEventSource: nil, virtualKey: 63, keyDown: held)!
            event.type = .flagsChanged
            event.flags = held ? .maskSecondaryFn : []
            precondition(map.replacement(for: event) == nil)
        }
        func verify(_ event: CGEvent?, _ index: Int, media: Bool, down: Bool, repeated: Bool = false) {
            let result = event!
            if media && index < 2 {
                let key = NSEvent(cgEvent: result)!
                precondition(key.type == .systemDefined && key.subtype.rawValue == 8)
                precondition(key.data1 >> 16 == [3, 2][index])
                precondition(key.data1 & 0xFFFF == (down ? 0xA00 : 0xB00) + (repeated ? 1 : 0))
            } else {
                precondition(result.type == (down ? .keyDown : .keyUp))
                let code = result.getIntegerValueField(.keyboardEventKeycode)
                precondition(code == (media ? 160 : [122, 120, 99][index]))
                precondition(result.getIntegerValueField(.keyboardEventAutorepeat) == (repeated ? 1 : 0))
            }
        }
        for index in 0..<3 {
            for down in [true, false] {
                let media = ContextKeyMap.systemKey(index, down: down, repeatKey: false)!
                verify(media, index, media: true, down: down)
                verify(map.replacement(for: media), index, media: false, down: down)
                if down {
                    fn(true)
                    let again = ContextKeyMap.systemKey(index, down: true, repeatKey: true)!
                    verify(map.replacement(for: again), index, media: false, down: true, repeated: true)
                }
            }
            for down in [true, false] {
                if !down { fn(false) }
                let key = ContextKeyMap.functionKey(index, down: down, repeatKey: false)!
                verify(map.replacement(for: key), index, media: true, down: down)
            }
            for down in [true, false] {
                let normal = ContextKeyMap.functionKey(index, down: down, repeatKey: false)!
                // Other keyboards may add this flag without a physical Fn press.
                normal.flags = .maskSecondaryFn
                precondition(map.replacement(for: normal) == nil)
                let shortcut = ContextKeyMap.systemKey(index, down: down, repeatKey: false)!
                if down { shortcut.flags.insert(.maskCommand) }
                precondition(map.replacement(for: shortcut) == nil)
            }
            let press = ContextKeyMap.systemKey(index, down: true, repeatKey: false)!
            precondition(map.replacement(for: press) != nil)
            map = ContextKeyMap()
            let release = ContextKeyMap.systemKey(index, down: false, repeatKey: false)!
            precondition(map.replacement(for: release) == nil)
        }
        for held in [false, true] {
            fn(held)
            for code in UInt16(0)...UInt16(255) where ![122, 120, 99, 160, 63].contains(code) {
                for down in [true, false] {
                    let event = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: down)!
                    precondition(map.replacement(for: event) == nil)
                }
            }
            for kind in [0, 1, 7, 16, 17, 18, 21, 22] {
                let media = NSEvent.otherEvent(with: .systemDefined, location: .zero, modifierFlags: [],
                    timestamp: 0, windowNumber: 0, context: nil, subtype: 8,
                    data1: kind << 16 | 0xA00, data2: -1)!.cgEvent!
                precondition(map.replacement(for: media) == nil)
            }
        }
        print("PASS F1–F3, Fn, brightness, Mission Control, repeats, focus resets, shortcuts, 251 unaffected key codes and 8 other media keys")
    }
}
