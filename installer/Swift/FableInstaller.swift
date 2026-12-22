import AppKit
import Combine
import SwiftUI

@MainActor
func installerWindow(model: InstallModel) -> NSWindow {
    let window = NSWindow(contentRect: NSRect(origin: .zero, size: InstallerView.size),
                      styleMask: [.titled, .closable, .miniaturizable, .fullSizeContentView],
                      backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.title = "Fable TLC Installer"
    window.titleVisibility = .hidden
    window.titlebarAppearsTransparent = true
    window.isMovableByWindowBackground = true
    window.backgroundColor = NSColor(forest)
    let view = NSHostingView(rootView: InstallerView(model: model))
    // Match the composited artwork to the outer frame. A full-size
    // AppKit content view otherwise adds the title bar's safe area.
    view.safeAreaRegions = []
    view.sizingOptions = []
    window.contentView = view
    window.setFrame(NSRect(origin: .zero, size: InstallerView.size), display: false)
    return window
}

#if !INSTALLER_UI_TEST
@main
@MainActor
final class FableInstaller: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private let model = InstallModel()
    private var window: NSWindow!
    private var updates = Set<AnyCancellable>()
    private var waitingToQuit = false

    static func main() {
        let app = NSApplication.shared
        let delegate = FableInstaller()
        app.setActivationPolicy(.regular)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }

    func applicationDidFinishLaunching(_ note: Notification) {
        NSApp.appearance = NSAppearance(named: .darkAqua)
        window = installerWindow(model: model)
        window.delegate = self
        window.center()
        model.$language.sink { [weak self] code in self?.menu(InstallerCopy(russian: code == "ru")) }
            .store(in: &updates)
        model.$busy.sink { [weak self] busy in
            if !busy && self?.waitingToQuit == true {
                DispatchQueue.main.async {
                    self?.waitingToQuit = false
                    NSApp.reply(toApplicationShouldTerminate: true)
                }
            }
        }.store(in: &updates)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate()
        Task { await model.start() }
    }

    private func menu(_ l: InstallerCopy) {
        let bar = NSMenu()
        func submenu(_ title: String) -> NSMenu {
            let item = NSMenuItem(title: title, action: nil, keyEquivalent: "")
            let sub = NSMenu(title: title)
            item.submenu = sub
            bar.addItem(item)
            return sub
        }
        let app = submenu("Fable TLC Installer")
        app.addItem(withTitle: l("About Fable TLC Installer", "Об установщике Fable"),
                    action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        app.addItem(.separator())
        app.addItem(withTitle: l("Hide Installer", "Скрыть установщик"),
                    action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: l("Quit Installer", "Закрыть установщик"),
                    action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let edit = submenu(l("Edit", "Правка"))
        edit.addItem(withTitle: l("Copy", "Скопировать"), action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: l("Select All", "Выбрать всё"), action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        let windows = submenu(l("Window", "Окно"))
        windows.addItem(withTitle: l("Minimize", "Свернуть"), action: #selector(NSWindow.performMiniaturize(_:)),
                        keyEquivalent: "m")
        windows.addItem(withTitle: l("Close", "Закрыть"), action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        NSApp.windowsMenu = windows
        let help = submenu(l("Help", "Справка"))
        help.addItem(withTitle: l("Player guide", "Памятка игроку"), action: #selector(playerGuide),
                     keyEquivalent: "?").target = self
        NSApp.mainMenu = bar
    }

    @objc private func playerGuide() {
        window.makeKeyAndOrderFront(nil)
        model.showGuide = true
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        window.makeKeyAndOrderFront(nil)
        return true
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        NSApp.terminate(nil)
        return false
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard model.page == .working else { return .terminateNow }
        let l = model.copy
        if !model.pausing && model.progress.allowPause {
            let dialog = NSAlert()
            dialog.messageText = l("Pause installation and quit?", "Приостановить установку и выйти?")
            dialog.informativeText = l.pauseText
            dialog.addButton(withTitle: l.keepGoing)
            dialog.addButton(withTitle: l("Pause and quit", "Приостановить и выйти"))
            guard dialog.runModal() == .alertSecondButtonReturn else { return .terminateCancel }
            guard model.page == .working else { return .terminateNow }
            if model.progress.allowPause {
                model.pause()
                if !model.pausing { return .terminateCancel }
            }
        }
        // During publication there is no safe cancellation point. The backend
        // finishes the atomic swap, then we release the system quit request.
        waitingToQuit = true
        return .terminateLater
    }
}
#endif
