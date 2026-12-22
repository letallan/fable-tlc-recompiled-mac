import Foundation
import CryptoKit

struct Problem: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

let fm = FileManager.default
let originalHash = "41dc91090ae853715ac06d2e9fc96e5d545381d197ed55d624c642f34509ac10"
let english = "English"
let appBinary = "Contents/MacOS/Fable TLC"

extension URL {
    func file(_ path: String) -> URL { appendingPathComponent(path) }
    var exists: Bool { fm.fileExists(atPath: path) }
    var real: URL { standardizedFileURL.resolvingSymlinksInPath() }
    func makeDirectory() throws {
        try fm.createDirectory(at: self, withIntermediateDirectories: true)
    }
    func digest() throws -> String {
        SHA256.hash(data: try Data(contentsOf: self, options: .mappedIfSafe))
            .map { String(format: "%02x", $0) }.joined()
    }
}

// Read only data files by their known retail names. Never import an installer,
// scripts, a mod manifest or any other executable from a language pack.
struct LanguagePack: Identifiable {
    static let textNames = ["text.big", "fonts.big"]
    static let audioNames = ["Dialogue.lut", "Dialogue2.lut", "ScriptDialogue.lut", "ScriptDialogue2.lut", "dialogue.big"]
    static let indices = ["dialoguesnds.bin", "dialoguesnds2.bin", "scriptdialoguesnds.bin", "scriptdialoguesnds2.bin"]
    let id: String
    let folder: URL
    var text = [String: URL]()
    var audio = [String: URL]()
    var label: String { id == english ? L10n.englishLabel : id }

    static func validate(_ url: URL) throws {
        let attr = try url.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey, .isSymbolicLinkKey])
        guard attr.isRegularFile == true, attr.isSymbolicLink != true, let size = attr.fileSize, size > 0 else {
            throw Problem(L10n.unreadable(url.lastPathComponent))
        }
        let file = try FileHandle(forReadingFrom: url)
        defer { try? file.close() }
        let header = try file.read(upToCount: 64) ?? Data()
        let valid: Bool
        switch url.pathExtension.lowercased() {
        case "big":
            valid = size > 4096 && header.starts(with: [66,73,71,66,100,0,0,0])
        case "lut":
            valid = size >= 64 && header.starts(with: Data("LiOnHeAdLHAudioBankCompData".utf8))
        case "txt": valid = size < 32768
        case "bin": valid = size >= 12 && size < 8 * 1024 * 1024
        default: valid = false
        }
        if !valid { throw Problem(L10n.invalidFile(url.lastPathComponent)) }
    }

    init(_ name: String, _ folder: URL) throws {
        self.id = name
        self.folder = folder
        let paths = ["", "English", "Russian", "lang/English", "lang/Russian",
                     "data/lang/English", "data/lang/Russian", "data/lang/" + name]
        let candidates = paths.map { $0.isEmpty ? folder : folder.file($0) }
        guard let lang = candidates.first(where: { $0.file("text.big").exists || $0.file("ScriptDialogue.lut").exists }) else {
            throw Problem(L10n.unpack)
        }
        let names = try fm.contentsOfDirectory(atPath: lang.path)
        func collect(_ keys: [String]) throws -> [String: URL] {
            var result = [String: URL]()
            for key in keys {
                let hits = names.filter { $0.caseInsensitiveCompare(key) == .orderedSame }
                guard hits.count <= 1 else { throw Problem(L10n.duplicateFile(key)) }
                guard let hit = hits.first else { continue }
                let file = lang.file(hit)
                try Self.validate(file)
                result["lang/English/" + key] = file
            }
            return result
        }
        let content = try collect(Self.textNames)
        if content.count == Self.textNames.count {
            text = content.merging(try collect(["lang_settings.txt"])) { a, _ in a }
        }
        let voices = try collect(Self.audioNames)
        if voices.count == Self.audioNames.count {
            audio = voices
            let defs = lang.deletingLastPathComponent().deletingLastPathComponent().file("Defs")
            if lang.deletingLastPathComponent().lastPathComponent.lowercased() == "lang" {
                for file in Self.indices where defs.file(file).exists {
                    try Self.validate(defs.file(file))
                    audio["Defs/" + file] = defs.file(file)
                }
            }
        }
        if text.isEmpty && audio.isEmpty {
            throw Problem(L10n.incomplete)
        }
    }

    func install(in root: URL) throws {
        let dest = root.file(id)
        guard !id.isEmpty, id.count < 50, !id.hasPrefix("."), !id.contains("/"), !id.contains(":"),
              id.lowercased() != english.lowercased(), !dest.exists else {
            throw Problem(L10n.uniqueName)
        }
        try root.makeDirectory()
        let staging = root.file(".import-" + UUID().uuidString)
        defer { try? fm.removeItem(at: staging) }
        for (path, file) in text.merging(audio, uniquingKeysWith: { first, _ in first }) {
            let target = staging.file("data/" + path)
            try target.deletingLastPathComponent().makeDirectory()
            try fm.copyItem(at: file, to: target)
        }
        _ = try LanguagePack(id, staging)
        try fm.moveItem(at: staging, to: dest)
    }
}

struct Installation {
    let root: URL
    var game: URL { root.file("Fable TLC.app") }
    var data: URL { root.file("Game Data") }
    var exe: URL { data.file("Fable.exe") }
    var art: URL { data.file("splashimage.bmp") }

    init(_ root: URL) throws {
        self.root = root.real
        let manifest = self.root.file(".recomp-toolkit/installation.json")
        guard let bytes = try? Data(contentsOf: manifest),
              let obj = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any],
              obj["gameId"] as? String == "fable-tlc",
              (obj["launchPaths"] as? [String: String])?["game"] == "Fable TLC.app/" + appBinary,
              fm.isExecutableFile(atPath: game.file(appBinary).path),
              try exe.digest() == originalHash else {
            throw Problem(L10n.wrongInstall)
        }
        _ = try LanguagePack(english, data)
    }

    static func locate(beside: URL, saved: String?) -> Installation? {
        // A launcher installed inside a game belongs to that copy. Standalone
        // launchers can keep using the player's last selected installation.
        var roots = [beside, beside.file("fable-tlc"), beside.file("build/Fable Current/fable-tlc")]
        if let saved { roots.insert(URL(fileURLWithPath: saved), at: 1) }
        return roots.lazy.compactMap { try? Installation($0) }.first
    }

    func catalog(extra: URL) throws -> [LanguagePack] {
        var result = [try LanguagePack(english, data)]
        for base in [root.file("Language Packs"), root.deletingLastPathComponent().file("Language Packs"), extra] {
            let names = (try? fm.contentsOfDirectory(atPath: base.path)) ?? []
            for name in names.sorted() where !name.hasPrefix(".") && !result.contains(where: { $0.id == name }) {
                if let pack = try? LanguagePack(name, base.file(name)) { result.append(pack) }
            }
        }
        return result
    }
}

struct Session {
    let installation: Installation
    let app: URL
    let profile: URL
    let text: LanguagePack
    let audio: LanguagePack

    // The pinned Steam executable always asks for the English slot. An assets-only
    // layer redirects reads of individual banks while leaving saves in the chosen profile.
    func environment(in sessions: URL, filteredShadows: Bool = true,
                     quietPlayback: Bool = false) throws -> [String: String] {
        guard !text.text.isEmpty, !audio.audio.isEmpty else { throw Problem(L10n.unavailableLanguage) }
        guard fm.isExecutableFile(atPath: app.file(appBinary).path),
              try installation.exe.digest() == originalHash else { throw Problem(L10n.checkFolder) }
        try profile.makeDirectory()
        var env = ["RECOMP_PROFILE_DIR": profile.path,
                   "RECOMP_REGISTRY": profile.file("registry.json").path, "RECOMP_INTERP": "off"]
        env["FABLE_SHADOW_MODE"] = filteredShadows ? "pcf" : "off"
        if quietPlayback { env["FABLE_QA_QUIET"] = "1" }
        if app.real != installation.game.real {
            env["RECOMP_GAME_DIR"] = installation.data.path
            env["RECOMP_EXE"] = installation.exe.path
        }
        if text.id == english && audio.id == english { return env }
        let dir = sessions.file(UUID().uuidString)
        let mod = dir.file("fable.languages")
        do {
            for (id, entries) in [(text.id, text.text), (audio.id, audio.audio)] where id != english {
                for (relative, source) in entries {
                    try LanguagePack.validate(source)
                    let link = mod.file("assets/data/" + relative)
                    try link.deletingLastPathComponent().makeDirectory()
                    try fm.createSymbolicLink(at: link, withDestinationURL: source.real)
                }
            }
            let manifest = """
            id="fable.languages"
            name="Fable Language Pack"
            version="1.0.0"
            api=2
            game="\(originalHash)"
            [assets]
            path="assets"

            """
            try manifest.write(to: mod.file("mod.toml"), atomically: true, encoding: .utf8)
        } catch {
            try? fm.removeItem(at: dir)
            throw error
        }
        env["RECOMP_MODS_DIR"] = dir.path
        return env
    }
}
