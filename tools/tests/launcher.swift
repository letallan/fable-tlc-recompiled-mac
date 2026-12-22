import Foundation

@main
struct CheckLanguage {
    static func main() throws {
        let args = CommandLine.arguments
        let game = try Installation(URL(fileURLWithPath: args[1]))
        let base = URL(fileURLWithPath: args[2], isDirectory: true)
        try base.makeDirectory()
        let root = base.file(UUID().uuidString)
        try root.makeDirectory()
        let original = try LanguagePack(english, game.data)
        precondition(original.text.count == 3 && original.audio.count >= 5)
        precondition(Installation.locate(beside: game.root, saved: nil) != nil)
        let packs = root.file("Packs")
        let fixture = try LanguagePack("Fixture", game.data)
        try fixture.install(in: packs)
        let catalog = try game.catalog(extra: packs)
        let alt = catalog.first { $0.id == "Fixture" }!
        precondition(alt.text.count == original.text.count && alt.audio.count == original.audio.count)
        let profile = root.file("Profile")
        let sessions = root.file("Sessions")
        let baseSession = Session(installation: game, app: game.game, profile: profile, text: original, audio: original)
        let shadowEnv = try baseSession.environment(in: sessions)
        let originalEnv = try baseSession.environment(in: sessions, filteredShadows: false)
        precondition(originalEnv["FABLE_SHADOW_MODE"] == "off")
        precondition(shadowEnv["FABLE_SHADOW_MODE"] == "pcf" && shadowEnv["RECOMP_MODS_DIR"] == nil)
        precondition(shadowEnv["FABLE_QA_QUIET"] == nil)
        let quietEnv = try baseSession.environment(in: sessions, filteredShadows: true, quietPlayback: true)
        precondition(quietEnv["FABLE_QA_QUIET"] == "1" && quietEnv["FABLE_SHADOW_MODE"] == "pcf")
        // A side-by-side renderer still uses the installation's data with the selected profile.
        let variant = root.file("Upstream wgpu/Fable TLC.app")
        try variant.file("Contents/MacOS").makeDirectory()
        try fm.createSymbolicLink(at: variant.file(appBinary), withDestinationURL: game.game.file(appBinary))
        let side = Session(installation: game, app: variant, profile: profile, text: alt, audio: alt)
        let sideEnv = try side.environment(in: sessions)
        precondition(sideEnv["RECOMP_EXE"] == game.exe.path && sideEnv["RECOMP_GAME_DIR"] == game.data.path)
        precondition(sideEnv["RECOMP_PROFILE_DIR"] == profile.path && sideEnv["RECOMP_INTERP"] == "off")
        precondition(sideEnv["RECOMP_MODS_DIR"] != nil && sideEnv["FABLE_SHADOW_MODE"] == "pcf")
        for words in [original, alt] {
            for voice in [original, alt] {
                let s = Session(installation: game, app: game.game, profile: profile, text: words, audio: voice)
                let env = try s.environment(in: sessions)
                precondition(env["FABLE_SHADOW_MODE"] == "pcf")
                precondition(env["RECOMP_PROFILE_DIR"] == profile.path && env["RECOMP_INTERP"] == "off")
                if let redirect = env["RECOMP_MODS_DIR"] {
                    let mod = URL(fileURLWithPath: redirect).file("fable.languages")
                    precondition(mod.file("mod.toml").exists)
                    for (id, entries) in [(words.id, words.text), (voice.id, voice.audio)] {
                        for (name, source) in entries {
                            let link = mod.file("assets/data/" + name)
                            if id != english { precondition(link.real.path == source.real.path) }
                            else { precondition(!link.exists) }
                        }
                    }
                } else { precondition(words.id == english && voice.id == english) }
            }
        }
        let corrupt = root.file("corrupt")
        try corrupt.makeDirectory()
        try Data("invalid".utf8).write(to: corrupt.file("text.big"))
        precondition((try? LanguagePack("bad", corrupt)) == nil)
        precondition((try? fixture.install(in: packs)) == nil)
        try fm.removeItem(at: root)
        print("PASS 4 text/voice combinations, isolated profile, invalid and duplicate packs")
        if args.count >= 5 {
            guard let words = catalog.first(where: { $0.id == args[3] }),
                  let voice = catalog.first(where: { $0.id == args[4] }) else { throw Problem("Missing language") }
            let chosen = Session(installation: game, app: game.game, profile: base.file("QAProfile"),
                                 text: words, audio: voice)
            let env = try chosen.environment(in: base.file("QAOverlays"))
            try JSONEncoder().encode(env).write(to: base.file("environment.json"))
            print("Ready", words.id, voice.id)
        }
    }
}
