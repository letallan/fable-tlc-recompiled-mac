import Foundation
import Metal
import MetalFX

// Share the exact setting names and limits used by host/preferences.cpp.
// Additional renderer preferences are scoped to this installation profile.
enum GameOption: String, CaseIterable {
    case mode = "host.display/window"
    case overlay = "host.display/performance_overlay"
    case target = "fable.display/performance_target"
    case filter = "host.display/presentation_filter"
    case adapter = "host.display/reported_gpu"
    case contextKeys = "fable.input/context_keys"
    case keyNames = "host.input/keyboard_names"
    case sensitivity = "host.input/mouse_sensitivity"
    case acceleration = "host.input/mouse_acceleration"
    case scaler = "fable.display/metalfx"
    case factor = "fable.display/scale_limit"
    case interpolate = "fable.display/interpolate"
    case shadowMap = "fable.display/shadow_map"
    case softShadows = "fable.display/filtered_shadows"
    case uiScale = "fable.display/interface_scale"
    case quiet = "fable.audio/quiet"

    var initial: Int {
        switch self {
        case .filter, .target, .softShadows: return 1
        case .sensitivity, .uiScale: return 100
        default: return 0
        }
    }

    var accepted: ClosedRange<Int> {
        switch self {
        case .mode, .overlay, .scaler: return 0...2
        case .adapter: return 0...6
        case .sensitivity: return 25...400
        case .factor: return 0...3
        case .uiScale: return 100...300
        default: return 0...1
        }
    }

    func normalize(_ value: Int) -> Int {
        let clamped = min(accepted.upperBound, max(accepted.lowerBound, value))
        return self == .sensitivity ? clamped / 25 * 25 : clamped
    }
}

struct FXSupport: Equatable {
    let device: String
    let spatial: Bool
    let temporal: Bool
    let interpolation: Bool
    let version: Int
    var highResolutionShadows = false
    var interfaceSizing = false

    static func detect(app: URL) -> FXSupport {
        let plist = app.file("Contents/Info.plist")
        let info = (try? Data(contentsOf: plist)).flatMap {
            try? PropertyListSerialization.propertyList(from: $0, format: nil) as? [String: Any]
        }
        let version = info?["FableMetalFXVersion"] as? Int ?? 0
        let largeMap = (info?["FableShadowMapMax"] as? Int ?? 0) >= 2048
        guard let gpu = MTLCreateSystemDefaultDevice() else {
            return FXSupport(device: L10n.noMetal, spatial: false, temporal: false,
                             interpolation: false, version: version)
        }
        var frames = false
        #if compiler(>=6.2)
        if #available(macOS 26.0, *) {
            frames = version >= 2 && MTLFXFrameInterpolatorDescriptor.supportsDevice(gpu)
        }
        #endif
        return FXSupport(device: gpu.name,
                         spatial: version >= 1 && MTLFXSpatialScalerDescriptor.supportsDevice(gpu),
                         temporal: version >= 3 && MTLFXTemporalScalerDescriptor.supportsDevice(gpu),
                         interpolation: frames, version: version, highResolutionShadows: largeMap,
                         interfaceSizing: info?["FableUIScaling"] as? Bool == true)
    }
}

struct EngineSettings {
    private let file: URL
    private let source: Data?
    private var values: [String: Int]
    let support: FXSupport

    private let testing: Bool

    init(profile: URL, support: FXSupport, testing: Bool = false) throws {
        self.testing = testing
        file = profile.file("mod-settings.json")
        source = try Self.read(file)
        self.support = support
        values = [:]
        if let source {
            // The host accepts a flat object with unique, unescaped keys
            // and decimal integers only. Don't silently repair a damaged file.
            guard let object = try? JSONDecoder().decode([String: Int].self, from: source),
                  !source.contains(92), source.filter({ $0 == 34 }).count == object.count * 2,
                  let text = String(data: source, encoding: .utf8),
                  text.replacingOccurrences(of: #""[^"]*""#, with: "", options: .regularExpression)
                    .range(of: #"[^0-9,:{}\s-]"#, options: .regularExpression) == nil,
                  text.range(of: #",\s*}\s*$"#, options: .regularExpression) == nil
            else { throw Problem(L10n.settingsReadError) }
            values = object
        }
    }

    private static func read(_ file: URL) throws -> Data? {
        guard file.exists else { return nil }
        let attr = try file.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
        guard attr.isRegularFile == true, attr.isSymbolicLink != true, (attr.fileSize ?? 0) <= 4_194_304 else {
            throw Problem(L10n.checkProfile)
        }
        return try Data(contentsOf: file)
    }

    private func initial(_ option: GameOption) -> Int {
        option == .quiet && testing ? 1 : option.initial
    }

    subscript(_ option: GameOption) -> Int {
        get { option.normalize(values[option.rawValue] ?? initial(option)) }
        set { values[option.rawValue] = option.normalize(newValue) }
    }

    mutating func reset() {
        for option in GameOption.allCases { self[option] = initial(option) }
    }

    func save(player: GameProfile? = nil) throws {
        if let player, player.changed {
            guard player.root.real.path == file.deletingLastPathComponent().real.path else {
                throw Problem(L10n.checkProfile)
            }
            try player.validate()
        }
        guard try Self.read(file) == source else {
            throw Problem(L10n.settingsChanged)
        }
        try file.deletingLastPathComponent().makeDirectory()
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        var data = try encoder.encode(values)
        data.append(10)
        // Check both snapshots before changing either file. If the second
        // write fails, only roll back our own update, never a newer profile.
        if let player, player.changed {
            try player.save()
            do {
                guard try Self.read(file) == source else { throw Problem(L10n.settingsChanged) }
                try data.write(to: file, options: .atomic)
            } catch {
                try player.rollback()
                throw error
            }
        } else {
            try data.write(to: file, options: .atomic)
        }
    }

    // Keep requests on disk when the current GPU or OS lacks a feature.
    var activeScaler: Int {
        switch self[.scaler] {
        case 1 where support.spatial: return 1
        case 2 where support.temporal: return 2
        default: return 0
        }
    }

    var generatesFrames: Bool { support.interpolation && self[.interpolate] == 1 }

    var launchSummary: String {
        var parts = [String]()
        if activeScaler != 0 {
            let factor = ["", " " + L10n.scale133, " " + L10n.scale150, " 2×"][self[.factor]]
            parts.append((activeScaler == 1 ? "Spatial" : "Temporal") + factor)
        }
        if generatesFrames { parts.append(L10n.frameSummary) }
        if self[.overlay] == 1 { parts.append(L10n.counters) }
        if self[.overlay] == 2 {
            parts.append(support.version < 2 ? L10n.graph : (self[.target] == 1 ? L10n.graph120 : L10n.graph60))
        }
        return parts.joined(separator: "  ·  ")
    }

    func environment() -> [String: String] {
        var result: [String: String] = [:]
        if support.highResolutionShadows && self[.shadowMap] == 1 {
            result["FABLE_SHADOW_SIZE"] = "2048"
        }
        if support.interfaceSizing && self[.uiScale] > 100 {
            result["FABLE_UI_SCALE"] = String(self[.uiScale])
        }
        if support.version >= 2 && self[.overlay] == 2 {
            result["FABLE_HUD_HZ"] = self[.target] == 0 ? "60" : "120"
        }
        if activeScaler != 0 {
            result["FABLE_FX_SCALER"] = activeScaler == 1 ? "spatial" : "temporal"
            result["FABLE_FX_LIMIT"] = ["0", "133", "150", "200"][self[.factor]]
        }
        if generatesFrames {
            result["FABLE_FX_INTERPOLATE"] = "1"
        }
        return result
    }
}
