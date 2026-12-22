import AppKit
import SwiftUI

@main
struct CheckLauncherPanels {
    @MainActor static func main() throws {
        let choices = standaloneChoices(["text": "Texts", "voice": "Voices",
                                         "editor.player": "One", "editor.testPlayer": "Two",
                                         "separateProfile": true, "edition": "stale",
                                         "installation": "wrong folder", "other": 1])
        precondition(Set(choices.keys) == ["text", "voice", "editor.player", "editor.testPlayer", "separateProfile"])
        precondition(choices["separateProfile"] as? Bool == true)
        precondition(standaloneChoices(["text": false, "voice": 4, "separateProfile": "yes"]).isEmpty)
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        app.appearance = NSAppearance(named: .darkAqua)
        let root = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
        precondition(L10n.russian == (root.lastPathComponent == "ru"))
        let game = try Installation(URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true))
        let isolated = root.file("isolated")
        let fixture = try ProfileFixture.seed(isolated)
        var profile = try GameProfile(root: isolated, file: fixture)
        profile[.resolution] = 18
        try profile.save()
        let model = Launcher(nearby: root, testRoot: isolated)
        model.select(game)
        model.testing = false
        model.text = english
        model.voice = english
        model.refreshSummary()
        precondition(model.install?.game == game.game && model.resolution == "2560 × 1440")

        @MainActor func render<V: View>(_ name: String, _ panel: V) throws {
            let view = NSHostingView(rootView: panel)
            let size = view.fittingSize
            view.setFrameSize(size)
            let window = NSWindow(contentRect: view.bounds, styleMask: [.borderless], backing: .buffered, defer: false)
            window.isReleasedWhenClosed = false
            window.contentView = view
            window.setFrameOrigin(NSPoint(x: -6000, y: -6000))
            window.orderBack(nil)
            RunLoop.main.run(until: Date().addingTimeInterval(0.18))
            view.layoutSubtreeIfNeeded()
            view.displayIfNeeded()
            guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { throw Problem("No bitmap") }
            view.cacheDisplay(in: view.bounds, to: bitmap)
            guard let data = bitmap.representation(using: .png, properties: [:]) else { throw Problem("No PNG") }
            try data.write(to: root.file(name + ".png"))
            print(name, Int(size.width), Int(size.height))
            window.orderOut(nil)
            window.close()
        }
        let capability = FXSupport(device: "Apple M1 Max", spatial: true, temporal: true, interpolation: true,
                                   version: 3, highResolutionShadows: true, interfaceSizing: true)
        var prefs = try EngineSettings(profile: isolated, support: capability)
        prefs[.overlay] = 2
        prefs[.mode] = 2
        prefs[.contextKeys] = 1
        prefs[.uiScale] = 133
        try prefs.save()
        try render("main", MainPanel(model: model))
        let installed = Launcher(nearby: game.root, testRoot: isolated)
        installed.select(game)
        precondition(installed.install?.game == game.game)
        installed.testing = true
        installed.text = english
        installed.voice = english
        try render("installed", MainPanel(model: installed))
        let clean = Launcher(nearby: root, testRoot: root.file("first-launch"))
        clean.select(game)
        clean.showSettings()
        if let empty = clean.settings {
            precondition(empty.player == nil)
            try render("empty", EnginePanel(model: clean, editor: empty))
        }
        let edit = EngineEdit(try EngineSettings(profile: isolated, support: capability), root: isolated,
                              player: "", text: english, voice: english, page: .screen)
        precondition(edit.player?.mode?.fullHDScale == 133)
        edit.preferences[.shadowMap] = 1
        edit.preferences[.scaler] = 1
        edit.preferences[.factor] = 2
        edit.preferences[.quiet] = 1
        for page in SettingsPage.allCases {
            edit.page = page
            try render(page.rawValue, EnginePanel(model: model, editor: edit))
        }
        edit.page = .controls
        edit.contextStatus = .available
        try render("keys-authorized", EnginePanel(model: model, editor: edit))
        edit.contextStatus = .standard
        try render("keys-standard", EnginePanel(model: model, editor: edit))
        edit.preferences[.contextKeys] = 0
        try render("keys-off", EnginePanel(model: model, editor: edit))
        edit.page = .metal
        edit.preferences[.scaler] = 2
        edit.preferences[.interpolate] = 1
        try render("temporal", EnginePanel(model: model, editor: edit))
        edit.preferences = try EngineSettings(profile: isolated, support:
            FXSupport(device: "Apple M1 Max", spatial: false, temporal: false, interpolation: false, version: 0))
        try render("old", EnginePanel(model: model, editor: edit))
        try ProfileFixture.seed(isolated, name: "Player 2")
        let multi = EngineEdit(try EngineSettings(profile: isolated, support: capability), root: isolated,
                               player: "", text: english, voice: english, page: .screen)
        precondition(multi.choices.count == 2 && multi.player == nil)
        try render("choose-player", EnginePanel(model: model, editor: multi))
        multi.choose(fixture)
        multi.player?[.resolution] = 19
        multi.preferences[.uiScale] = 148
        multi.choose(multi.choices[1])
        precondition(multi.player?.name == "Default")
        try model.apply(multi)
        precondition(model.resolution == "2560 × 1600")
        let saved = try EngineSettings(profile: isolated, support: capability)
        precondition(saved.environment()["FABLE_UI_SCALE"] == "148")
        precondition(saved[.contextKeys] == 1)
    }
}
