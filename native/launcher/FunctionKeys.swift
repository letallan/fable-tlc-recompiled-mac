import AppKit
import ApplicationServices

// The digit row, quick slots, the keypad and F4–F12 always pass through.
// A key-up follows the original key-down even when Fn is released first.
struct ContextKeyMap {
    static let game: [CGKeyCode] = [122, 120, 99]
    static let missionControl: CGKeyCode = 160
    static let fn: CGKeyCode = 63
    static let brightness = [3, 2] // NX_KEYTYPE_BRIGHTNESS_DOWN / UP
    static let systemType = CGEventType(rawValue: UInt32(NSEvent.EventType.systemDefined.rawValue))!
    static let auxButtons: Int16 = 8
    enum Mode: Equatable { case game, system, unchanged }
    private var held: [Int: Mode] = [:]
    private var fnHeld = false

    static func functionKey(_ index: Int, down: Bool, repeatKey: Bool) -> CGEvent? {
        guard game.indices.contains(index),
              let key = CGEvent(keyboardEventSource: nil, virtualKey: game[index], keyDown: down)
        else { return nil }
        key.flags = []
        key.setIntegerValueField(.keyboardEventAutorepeat, value: repeatKey ? 1 : 0)
        return key
    }

    static func systemKey(_ index: Int, down: Bool, repeatKey: Bool) -> CGEvent? {
        if index == 2 {
            let key = CGEvent(keyboardEventSource: nil, virtualKey: missionControl, keyDown: down)
            key?.flags = []
            key?.setIntegerValueField(.keyboardEventAutorepeat, value: repeatKey ? 1 : 0)
            return key
        }
        guard brightness.indices.contains(index) else { return nil }
        let edge = (down ? 0xA00 : 0xB00) | (repeatKey ? 1 : 0)
        let data = (brightness[index] << 16) | edge
        return NSEvent.otherEvent(with: .systemDefined, location: .zero,
                                  modifierFlags: NSEvent.ModifierFlags(rawValue: UInt(edge)),
                                  timestamp: ProcessInfo.processInfo.systemUptime,
                                  windowNumber: 0, context: nil, subtype: auxButtons,
                                  data1: data, data2: -1)?.cgEvent
    }

    // nil means to forward the original event, untouched. Do not query
    // characters, labels or any application data in the keyboard callback.
    mutating func replacement(for event: CGEvent) -> CGEvent? {
        let type = event.type
        let index: Int, media: Bool, down: Bool, repeated: Bool
        if type == Self.systemType {
            guard let aux = NSEvent(cgEvent: event), aux.subtype.rawValue == Self.auxButtons,
                  let match = Self.brightness.firstIndex(of: aux.data1 >> 16) else { return nil }
            let edge = (aux.data1 >> 8) & 255
            guard edge == 10 || edge == 11 else { return nil }
            index = match
            media = true
            down = edge == 10
            repeated = (aux.data1 & 1) != 0
        } else {
            guard type == .keyDown || type == .keyUp || type == .flagsChanged else { return nil }
            let code = CGKeyCode(truncatingIfNeeded: event.getIntegerValueField(.keyboardEventKeycode))
            if type == .flagsChanged {
                if code == Self.fn { fnHeld = event.flags.contains(.maskSecondaryFn) }
                return nil
            }
            if code == Self.missionControl {
                index = 2
                media = true
            } else if let match = Self.game.firstIndex(of: code) {
                index = match
                media = false
            } else { return nil }
            down = type == .keyDown
            repeated = event.getIntegerValueField(.keyboardEventAutorepeat) != 0
        }
        let mode: Mode
        if let prior = held[index] {
            mode = prior
        } else {
            guard down, !repeated else { return nil }
            let shortcuts: CGEventFlags = [.maskCommand, .maskAlternate, .maskControl, .maskShift]
            if !event.flags.intersection(shortcuts).isEmpty {
                mode = .unchanged
            } else if media {
                mode = fnHeld ? .unchanged : .game
            } else {
                // Some keyboards send normal F-keys even in media-key mode.
                mode = fnHeld ? .system : .unchanged
            }
            held[index] = mode
        }
        if !down { held[index] = nil }
        let result: CGEvent?
        switch mode {
        case .unchanged: return nil
        case .game: result = Self.functionKey(index, down: down, repeatKey: repeated)
        case .system: result = Self.systemKey(index, down: down, repeatKey: repeated)
        }
        result?.timestamp = event.timestamp
        return result
    }
}

// Owned by the launcher. Only attach while its own Fable process is in
// front. No global setting, persistent helper or disk capture is involved.
final class GameFunctionKeys {
    enum Status { case standard, needsAccess, available }
    static var standard: Bool { UserDefaults.standard.bool(forKey: "com.apple.keyboard.fnState") }
    static var status: Status {
        if standard { return .standard }
        return AXIsProcessTrusted() ? .available : .needsAccess
    }

    static func requestAccess() {
        let key = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
        _ = AXIsProcessTrustedWithOptions([key: true] as CFDictionary)
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility") {
            NSWorkspace.shared.open(url)
        }
    }

    private(set) var unavailable = false
    private var suspended = false
    private var game: NSRunningApplication?
    private var observers = [NSObjectProtocol]()
    private var tap: CFMachPort?
    private var source: CFRunLoopSource?
    private var map = ContextKeyMap()
    private var active: Bool {
        guard let game, !game.isTerminated, game.isActive else { return false }
        return NSWorkspace.shared.frontmostApplication?.processIdentifier == game.processIdentifier
    }

    func follow(_ app: NSRunningApplication) {
        stop()
        guard app.bundleIdentifier == "dev.fablerecomp.tlc" else { return }
        game = app
        let center = NSWorkspace.shared.notificationCenter
        for note in [NSWorkspace.didActivateApplicationNotification,
                     NSWorkspace.didDeactivateApplicationNotification,
                     NSWorkspace.didTerminateApplicationNotification,
                     NSWorkspace.sessionDidResignActiveNotification,
                     NSWorkspace.sessionDidBecomeActiveNotification] {
            observers.append(center.addObserver(forName: note, object: nil, queue: .main) { [weak self] event in
                guard let self else { return }
                if event.name == NSWorkspace.sessionDidResignActiveNotification { self.suspended = true }
                if event.name == NSWorkspace.sessionDidBecomeActiveNotification { self.suspended = false }
                self.update()
            })
        }
        update()
    }

    func update() {
        guard game != nil else { return }
        guard !suspended && active && Self.status == .available else { detach(); return }
        guard tap == nil && !unavailable else { return }
        let types: [CGEventType] = [.keyDown, .keyUp, .flagsChanged, ContextKeyMap.systemType]
        let mask = types.reduce(CGEventMask(0)) { $0 | (CGEventMask(1) << $1.rawValue) }
        let handler: CGEventTapCallBack = { _, type, event, context in
            guard let context else { return .passUnretained(event) }
            let monitor = Unmanaged<GameFunctionKeys>.fromOpaque(context).takeUnretainedValue()
            if type == .tapDisabledByTimeout || type == .tapDisabledByUserInput {
                monitor.detach()
                return .passUnretained(event)
            }
            guard monitor.active, let output = monitor.map.replacement(for: event)
            else { return .passUnretained(event) }
            return .passRetained(output)
        }
        guard let port = CGEvent.tapCreate(tap: .cgSessionEventTap, place: .headInsertEventTap,
                    options: .defaultTap, eventsOfInterest: mask, callback: handler,
                    userInfo: Unmanaged.passUnretained(self).toOpaque()),
              let input = CFMachPortCreateRunLoopSource(nil, port, 0) else { unavailable = true; return }
        tap = port
        source = input
        CFRunLoopAddSource(CFRunLoopGetMain(), input, .commonModes)
        CGEvent.tapEnable(tap: port, enable: true)
    }

    private func detach() {
        if let tap {
            CGEvent.tapEnable(tap: tap, enable: false)
            CFMachPortInvalidate(tap)
        }
        if let source { CFRunLoopRemoveSource(CFRunLoopGetMain(), source, .commonModes) }
        tap = nil
        source = nil
        map = ContextKeyMap()
    }

    func stop() {
        detach()
        let center = NSWorkspace.shared.notificationCenter
        for token in observers { center.removeObserver(token) }
        observers.removeAll()
        game = nil
        unavailable = false
        suspended = false
    }
    deinit { stop() }
}
