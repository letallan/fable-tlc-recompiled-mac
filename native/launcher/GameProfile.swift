import Foundation

// Steam 41dc9109 stores the index in IDirect3D9::EnumAdapterModes. The
// dynamically appended desktop mode may differ on the next launch.
struct DisplayMode: Equatable {
    let width: Int
    let height: Int
    var title: String { "\(width) × \(height)" }

    // Keep room for a 960-by-720 layout and the original 1024-by-768
    // front end. These limits are also checked in runtime/fable_ui.h.
    var maxScale: Int {
        guard width >= 1152, height >= 800, width > height else { return 100 }
        return min(300, width * 100 / 960, height * 100 / 720)
    }

    var fullHDScale: Int { min(maxScale, max(100, (height * 100 + 540) / 1080)) }

    func layout(at scale: Int) -> DisplayMode {
        let percent = min(maxScale, max(100, scale))
        guard percent > 100 else { return self }
        let h = percent == fullHDScale ? 1080 : (height * 100 + percent / 2) / percent
        return DisplayMode(width: (width * h + height / 2) / height, height: h)
    }

    static let fixed = [
        (640,480), (800,600), (1024,768), (1152,864), (1280,720), (1280,800),
        (1280,960), (1280,1024), (1366,768), (1400,1050), (1440,900), (1600,900),
        (1600,1200), (1680,1050), (1920,1080), (1920,1200), (1920,1440),
        (2048,1536), (2560,1440), (2560,1600), (2560,1920),
        (2880,1800), (3200,1800), (3456,2160), (3840,2160), (3840,2400)
    ].map { DisplayMode(width: $0.0, height: $0.1) }

    static let rates = [60, 75, 85, 100]
    static func mode(_ index: Int) -> DisplayMode? { fixed.indices.contains(index) ? fixed[index] : nil }
}

// The launcher edits only simple, known scalars. Leave bindings, save
// names, player identifiers, tutorial history and all other bytes intact.
enum PlayerKey: String, CaseIterable {
    case resolution = "Resolution", refresh = "RefreshRate", sync = "VerticalSyncEnabled"
    case textures = "TextureDetail", shadows = "ShadowDetail", effects = "EffectsDetail", meshes = "MeshDetail"
    case opacity = "HUDAlpha", dialogue = "DialogueVolume", sound = "SoundVolume", music = "MusicVolume"
    case camera = "CameraSensitivity", headphones = "UsingHeadPhones", subtitles = "SubtitlingEnabled"
    case tips = "HUDTooltipEnabled", guide = "GuildMasterEnabled", tutorial = "TutorialSystemEnabled"
    case target = "ShowTargetingStatus", vibration = "VibrationEnabled", recenter = "CameraResetting"
    case invertX = "CameraXYInverted", invertY = "CameraYZInverted"
    case bowX = "CameraPCBowXYInverted", bowY = "CameraPCBowYZInverted"
    case firstX = "CameraFPBowXYInverted", firstY = "CameraFPBowYZInverted"
    case heroX = "CameraPCViewHeroXYInverted", heroY = "CameraPCViewHeroYZInverted"

    private enum Kind { case flag, index, quality, percent }
    private var kind: Kind {
        switch self {
        case .resolution, .refresh: return .index
        case .shadows, .textures, .effects, .meshes: return .quality
        case .dialogue, .sound, .music, .opacity, .camera: return .percent
        default: return .flag
        }
    }

    var limits: ClosedRange<Int> {
        switch kind {
        case .flag: return 0...1
        case .percent: return 0...100
        case .quality: return 0...3
        case .index: return 0...(self == .resolution ? DisplayMode.fixed.count - 1 : DisplayMode.rates.count - 1)
        }
    }

    func read(_ text: String) -> Int? {
        let value: Int
        switch kind {
        case .flag:
            guard text == "TRUE" || text == "FALSE" else { return nil }
            value = text == "TRUE" ? 1 : 0
        case .index, .quality:
            guard let number = Double(text), let exact = Int(exactly: number) else { return nil }
            value = exact
        case .percent:
            guard let number = Double(text), (0...1).contains(number) else { return nil }
            value = Int((number * 100).rounded())
        }
        return limits.contains(value) ? value : nil
    }

    func write(_ value: Int) -> String {
        switch kind {
        case .flag: return value == 0 ? "FALSE" : "TRUE"
        case .index: return String(value)
        case .quality: return "\(value).0"
        case .percent: return String(Double(value) / 100)
        }
    }
}

struct GameProfile {
    static let directory = "Documents/My Games/Fable/Saves"
    let root: URL
    let file: URL
    let original: Data
    private var ranges = [PlayerKey: Range<Int>]()
    private var initial = [PlayerKey: Int]()
    private var edits = [PlayerKey: Int]()

    var name: String { file.deletingLastPathComponent().lastPathComponent }
    var backup: URL { root.file("Launcher Backups").file(name).file("Profile.bin") }
    var changed: Bool { !edits.isEmpty }
    var mode: DisplayMode? { has(.resolution) ? DisplayMode.mode(self[.resolution]) : nil }
    func has(_ key: PlayerKey) -> Bool { initial[key] != nil }

    subscript(_ key: PlayerKey) -> Int {
        get { edits[key] ?? initial[key] ?? 0 }
        set {
            guard let old = initial[key], key.limits.contains(newValue) else { return }
            edits[key] = newValue == old ? nil : newValue
        }
    }

    // Only one independent profile per directory. Choosing a profile here
    // determines which settings are edited. Fable still chooses the hero.
    static func files(in root: URL) throws -> [URL] {
        let folder = root.file(directory)
        guard folder.exists else { return [] }
        guard folder.real.path == root.real.file(directory).path else { throw Problem(L10n.checkProfile) }
        return try fm.contentsOfDirectory(at: folder, includingPropertiesForKeys: [.isDirectoryKey],
                                          options: .skipsHiddenFiles)
            .map { $0.file("Profile.bin") }.filter { $0.exists }
            .sorted { $0.path.localizedStandardCompare($1.path) == .orderedAscending }
    }

    private static func checkPath(_ path: URL, root: URL, backup: Bool = false) throws {
        let name = path.deletingLastPathComponent().lastPathComponent
        let base = root.real.file(backup ? "Launcher Backups" : directory)
        guard !name.isEmpty, name != ".", name != "..",
              path.real.path == base.file(name).file("Profile.bin").path else { throw Problem(L10n.checkProfile) }
        if backup && !path.exists { return }
        let attrs = try fm.attributesOfItem(atPath: path.path)
        guard attrs[.type] as? FileAttributeType == .typeRegular,
              (attrs[.referenceCount] as? NSNumber)?.intValue == 1,
              (attrs[.size] as? NSNumber)?.intValue ?? Int.max <= 4_194_304 else {
            throw Problem(L10n.checkProfile)
        }
    }

    private static func read(_ path: URL, root: URL) throws -> Data {
        try checkPath(path, root: root)
        return try Data(contentsOf: path)
    }

    // Fable's CRC uses an initial register of zero and no final complement.
    static func checksum(_ bytes: Data) -> UInt32 {
        var crc: UInt32 = 0
        for byte in bytes {
            crc ^= UInt32(byte)
            for _ in 0..<8 { crc = (crc >> 1) ^ ((crc & 1 == 0) ? 0 : 0xedb88320) }
        }
        return crc
    }

    init(root: URL, file: URL) throws {
        self.root = root
        self.file = file
        let data = try Self.read(file, root: root)
        original = data
        func word(_ index: Int) -> Int {
            (0..<4).reduce(0) { $0 | (Int(data[index + $1]) << ($1 * 8)) }
        }
        let end = data.count - 4
        guard end > 16, data.prefix(8) == Data("FablePro".utf8), word(12) == end,
              word(end) == Int(Self.checksum(data.prefix(end))) else { throw Problem(L10n.checkProfile) }
        var start = 16
        var seen = Set<PlayerKey>()
        while start < end {
            let stop = data[start..<end].firstIndex(of: 10) ?? end
            let line = data[start..<stop]
            defer { start = stop + 1 }
            guard let space = line.firstIndex(of: 32), space - start <= 48,
                  let key = PlayerKey(rawValue: String(decoding: line[..<space], as: UTF8.self)) else { continue }
            guard seen.insert(key).inserted else { throw Problem(L10n.checkProfile) }
            let last = stop - (line.last == 13 ? 1 : 0) - 1
            guard last > space + 1, data[last] == 59 else { throw Problem(L10n.checkProfile) }
            let range = (space + 1)..<last
            // A custom desktop mode or a future value should round-trip unchanged.
            if let value = key.read(String(decoding: data[range], as: UTF8.self)) {
                initial[key] = value
                ranges[key] = range
            }
        }
        guard !initial.isEmpty else { throw Problem(L10n.checkProfile) }
    }

    func encoded() -> Data {
        guard changed else { return original }
        var body = original.dropLast(4)
        for (key, value) in edits.sorted(by: { ranges[$0.key]!.lowerBound > ranges[$1.key]!.lowerBound }) {
            body.replaceSubrange(ranges[key]!, with: key.write(value).utf8)
        }
        withUnsafeBytes(of: UInt32(body.count).littleEndian) { body.replaceSubrange(12..<16, with: $0) }
        withUnsafeBytes(of: Self.checksum(body).littleEndian) { body.append(contentsOf: $0) }
        return body
    }

    func validate() throws {
        guard try Self.read(file, root: root) == original else { throw Problem(L10n.settingsChanged) }
    }

    func rollback() throws {
        guard try Self.read(file, root: root) == encoded() else { throw Problem(L10n.settingsChanged) }
        try original.write(to: file, options: .atomic)
    }

    func save() throws {
        guard changed else { return }
        try validate()
        try Self.checkPath(backup, root: root, backup: true)
        try backup.deletingLastPathComponent().makeDirectory()
        try Self.checkPath(backup, root: root, backup: true)
        try original.write(to: backup, options: .atomic)
        try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: backup.path)
        let updated = encoded()
        try validate()
        try updated.write(to: file, options: .atomic)
    }
}
