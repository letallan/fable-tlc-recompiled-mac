import AppKit
import SwiftUI

@main
struct CheckInstallerPanels {
    @MainActor static func main() throws {
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        app.appearance = NSAppearance(named: .darkAqua)
        let out = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
        let model = InstallModel()
        precondition(model.language == out.lastPathComponent && Cover.woodland != nil)
        model.busy = false

        @MainActor func render(_ name: String) throws {
            let window = installerWindow(model: model)
            if name == "guide" {
                let guide = NSHostingView(rootView: PlayerGuide(language: model.copy))
                guide.safeAreaRegions = []
                guide.sizingOptions = []
                window.contentView = guide
                window.setFrame(NSRect(x: 0, y: 0, width: 520, height: 482), display: false)
            }
            let view = window.contentView!
            let size = window.frame.size
            precondition(size == (name == "guide" ? NSSize(width: 520, height: 482) : InstallerView.size))
            window.setFrameOrigin(NSPoint(x: -6000, y: -6000))
            window.orderBack(nil)
            RunLoop.main.run(until: Date().addingTimeInterval(0.17))
            precondition(view.bounds.size == size)
            view.layoutSubtreeIfNeeded()
            view.displayIfNeeded()
            let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds)!
            view.cacheDisplay(in: view.bounds, to: bitmap)
            let data = bitmap.representation(using: .png, properties: [:])!
            try data.write(to: out.appendingPathComponent(name + ".png"))
            print(name, Int(size.width), Int(size.height))
            window.orderOut(nil)
            window.close()
        }
        try render("welcome")
        let path = "/Volumes/Steam Library/SteamApps/common/Fable The Lost Chapters"
        model.source = URL(fileURLWithPath: path)
        model.destination = URL(fileURLWithPath: "/Volumes/Games/Apple Silicon/English Games/Fable The Lost Chapters/fable-tlc")
        model.problem = .init(kind: .missing, detail: "data/Video/lionhead_logo.wmv")
        precondition(!model.canStart)
        try render("missing")
        model.problem = nil
        model.validated = true
        model.toolIssue = .init(kind: .tools, detail: "C compiler")
        try render("tools")
        model.toolIssue = nil
        model.space = DiskSpace(freeBytes: 6900000000, requiredBytes: 14752943274, enough: false)
        model.problem = .init(kind: .space)
        precondition(!model.canStart)
        try render("space")
        model.problem = nil
        model.space = DiskSpace(freeBytes: 95510000000, requiredBytes: 14752943274, enough: true)
        precondition(model.canStart)
        try render("verified")
        model.page = .working
        model.busy = true
        model.progress.started = Date().addingTimeInterval(-284)
        model.progress.receive(InstallEvent(kind: "stage", stage: "copying", jobId: "job"))
        precondition(model.progress.step == .check)
        model.progress.receive(InstallEvent(kind: "stage", stage: "copying"))
        model.progress.receive(InstallEvent(kind: "progress", fraction: 0.62))
        precondition(model.progress.step == .copy && model.progress.fraction == 0.62)
        try render("copying")
        model.progress.receive(InstallEvent(kind: "stage", stage: "fingerprinting"))
        precondition(model.progress.step == .copy && model.progress.fraction == nil)
        model.progress.receive(InstallEvent(kind: "stage", stage: "building"))
        model.progress.receive(InstallEvent(kind: "log", text: "  [phase] global     42.38s"))
        precondition(model.progress.lastPhase == "global" && model.progress.count == nil)
        try render("analyze")
        model.progress.receive(InstallEvent(kind: "log", text: "  [phase] write      2.98s"))
        precondition(model.progress.translatedModules == 1)
        model.progress.receive(InstallEvent(kind: "log", text: "[324/783] Building C object"))
        precondition(model.progress.step == .build && model.progress.count?.0 == 324)
        try render("building")
        model.progress.receive(InstallEvent(kind: "stage", stage: "packaging"))
        precondition(!model.progress.allowPause)
        try render("finishing")
        model.page = .interrupted
        model.busy = false
        model.problem = .init(kind: .interrupted)
        model.pending = PendingJob(jobId: "job", source: InstallSource(path: out.path), destination: model.destination.path,
                                   stage: "cancelled", canResume: true, log: "job.log")
        precondition(model.canResume)
        try render("paused")
        model.problem = .init(kind: .failure, detail: String(repeating: "Build error in game directory. ", count: 10))
        try render("retry")
        model.page = .ready
        model.installed = CatalogGame(id: "fable-tlc", state: "ready", installation: model.destination.path,
                                      managedSource: path, updateAvailable: true)
        try render("ready")
        model.page = .source
        model.isUpgrade = true
        model.problem = nil
        model.source = model.destination.appendingPathComponent("Game Data")
        try render("upgrade")
        try render("guide")
    }
}
