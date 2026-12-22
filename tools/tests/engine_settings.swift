import Foundation

@main
struct CheckGameSettings {
    static func main() throws {
        let root = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
        try ProfileFixture.exercise(root)
        let profile = root.file("Test")
        let path = profile.file("mod-settings.json")
        let full = FXSupport(device: "Unit test", spatial: true, temporal: true, interpolation: true,
                             version: 3, highResolutionShadows: true, interfaceSizing: true)
        let older = FXSupport(device: "Legacy", spatial: false, temporal: false, interpolation: false, version: 0)
        let clean = try EngineSettings(profile: root.file("Absent"), support: full)
        precondition(clean[.softShadows] == 1 && clean[.quiet] == 0)
        let dual = root.file("Combined")
        let playerFile = try ProfileFixture.seed(dual)
        var editor = try EngineSettings(profile: dual, support: full)
        var player = try GameProfile(root: dual, file: playerFile)
        player[.resolution] = 18
        editor[.softShadows] = 0
        editor[.quiet] = 1
        try editor.save(player: player)
        let combined = try EngineSettings(profile: dual, support: full)
        var otherPlayer = try GameProfile(root: dual, file: playerFile)
        precondition(combined[.softShadows] == 0 && combined[.quiet] == 1 && otherPlayer[.resolution] == 18)
        otherPlayer[.recenter] = 0
        do { try editor.save(player: otherPlayer); fatalError("stale engine wrote hero") } catch is Problem {}
        try otherPlayer.validate()
        do { try clean.save(player: otherPlayer); fatalError("mixed profiles") } catch is Problem {}
        try otherPlayer.validate()
        let modFile = dual.file("mod-settings.json")
        let snapshot = try Data(contentsOf: modFile)
        try otherPlayer.save()
        do { try combined.save(player: otherPlayer); fatalError("stale hero wrote engine") } catch is Problem {}
        let again = try Data(contentsOf: modFile)
        precondition(snapshot == again)
        try otherPlayer.rollback()
        try otherPlayer.validate()
        precondition(clean[.sensitivity] == 100 && clean[.mode] == 0 && clean[.filter] == 1)
        precondition(clean[.contextKeys] == 0 && clean[.quiet] == 0)
        var quiet = try EngineSettings(profile: root.file("PrivateQA"), support: full, testing: true)
        precondition(quiet[.quiet] == 1)
        quiet[.quiet] = 0
        try quiet.save()
        var explicit = try EngineSettings(profile: root.file("PrivateQA"), support: full, testing: true)
        precondition(explicit[.quiet] == 0)
        explicit.reset()
        precondition(explicit[.quiet] == 1)
        precondition(clean.environment().isEmpty && !root.file("Absent").exists)
        try profile.makeDirectory()
        let original = #"{"host.display/window":2,"host.display/performance_overlay":2,"other/unrelated":-9,"host.input/mouse_sensitivity":173}"#
        try Data(original.utf8).write(to: path)
        var settings = try EngineSettings(profile: profile, support: full)
        precondition(settings[.mode] == 2 && settings[.overlay] == 2 && settings[.sensitivity] == 150)
        for option in GameOption.allCases {
            settings[option] = Int.max
            precondition(settings[option] == option.accepted.upperBound)
            settings[option] = Int.min
            precondition(settings[option] == option.accepted.lowerBound)
            settings[option] = option.accepted.upperBound
        }
        try settings.save()
        let contents = try Data(contentsOf: path)
        precondition(!contents.contains(92))
        let dict = try JSONDecoder().decode([String:Int].self, from: contents)
        precondition(dict["other/unrelated"] == -9 && dict["host.input/mouse_sensitivity"] == 400)
        let legacy = try EngineSettings(profile: profile, support: older)
        precondition(legacy.environment().isEmpty)
        precondition(legacy.activeScaler == 0 && !legacy.generatesFrames)
        precondition(L10n.usesRussian(["ru-RU", "en"]))
        precondition(!L10n.usesRussian(["en-GB", "ru"]))
        precondition(!L10n.usesRussian(["ja"]))
        let ru = CommandLine.arguments.last == "(ru)"
        precondition(ru == L10n.russian)
        precondition(legacy.launchSummary == (ru ? "График" : "Graph"))
        precondition(legacy[.scaler] == 2 && legacy[.interpolate] == 1)
        let spatialOnly = FXSupport(device: "Unit test", spatial: true, temporal: false,
                                    interpolation: false, version: 1)
        let partial = try EngineSettings(profile: profile, support: spatialOnly)
        precondition(partial.activeScaler == 0 && !partial.generatesFrames)
        var restored = try EngineSettings(profile: profile, support: full)
        precondition(restored.launchSummary == (ru ? "Temporal 2×  ·  Генерация кадров  ·  График 120"
                                                 : "Temporal 2×  ·  Frame generation  ·  120 FPS graph"))
        precondition(restored.environment()["FABLE_SHADOW_SIZE"] == "2048")
        restored[.shadowMap] = 0
        precondition(restored[.contextKeys] == 1)
        precondition(restored.environment()["FABLE_UI_SCALE"] == "300")
        restored[.uiScale] = 133
        precondition(restored.environment()["FABLE_UI_SCALE"] == "133")
        restored[.uiScale] = 100
        precondition(restored.environment() == ["FABLE_FX_SCALER":"temporal", "FABLE_FX_LIMIT":"200",
                                                "FABLE_FX_INTERPOLATE":"1", "FABLE_HUD_HZ":"120"])
        restored[.target] = 0
        precondition(restored.environment()["FABLE_HUD_HZ"] == "60")
        restored[.overlay] = 1
        precondition(restored.environment()["FABLE_HUD_HZ"] == nil)
        restored[.scaler] = 1
        restored[.factor] = 1
        precondition(restored.environment()["FABLE_FX_SCALER"] == "spatial" && restored.environment()["FABLE_FX_LIMIT"] == "133")
        restored.reset()
        precondition(restored.environment().isEmpty)
        precondition(restored.launchSummary.isEmpty)
        try restored.save()
        do { try settings.save(); fatalError("stale preferences replaced") } catch is Problem {}
        for malformed in ["[]", #"{"a/b":true}"#, #"{"a":1,"a":2}"#, #"{"a":1,}"#, #"{"a\/b":1}"#, #"{"a":2.5}"#, #"{"a":1.0}"#, "{"] {
            let bytes = Data(malformed.utf8)
            try bytes.write(to: path)
            do { _ = try EngineSettings(profile: profile, support: full); fatalError("accepted \(malformed)") }
            catch is Problem {}
            let after = try Data(contentsOf: path)
            precondition(after == bytes)
        }
        print("PASS 7 legacy controls, 3 MetalFX options, 2K shadows, 60/120 Hz graph, profiles, ranges, stale writes and 8 malformed inputs")
    }
}
