import AppKit
import SwiftUI
import UniformTypeIdentifiers

extension InstallModel {
    private func folderPicker(_ title: String, prompt: String, message: String, at initial: URL? = nil,
                              canCreate: Bool = false) -> URL? {
        let picker = NSOpenPanel()
        picker.title = title
        picker.prompt = prompt
        picker.message = message
        picker.directoryURL = initial
        picker.canChooseFiles = false
        picker.canChooseDirectories = true
        picker.canCreateDirectories = canCreate
        picker.allowsMultipleSelection = false
        picker.resolvesAliases = true
        return picker.runModal() == .OK ? picker.url : nil
    }

    func findSource() {
        let base = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Steam/steamapps/common")
        let initial = source?.deletingLastPathComponent()
            ?? (FileManager.default.fileExists(atPath: base.path) ? base : nil)
        if let folder = folderPicker(copy.chooseSource, prompt: copy("Choose", "Выбрать"),
                                     message: copy.describe(.init(kind: .noGame)), at: initial) {
            Task { await select(folder) }
        }
    }

    func findLocation() {
        if let folder = folderPicker(copy.chooseTarget, prompt: copy("Choose", "Выбрать"),
            message: copy("The installer will use a folder named fable-tlc here.",
                          "Установщик поместит игру в папку fable-tlc в выбранном месте."),
            at: destination.deletingLastPathComponent(), canCreate: true) {
            Task { await changeDestination(folder) }
        }
    }

    func findExisting() {
        if let folder = folderPicker(copy.existing, prompt: copy("Open", "Открыть"),
            message: copy.describe(.init(kind: .invalidInstall)), at: destination.deletingLastPathComponent()) {
            Task { await adopt(folder) }
        }
    }

    func acceptDrop(_ items: [NSItemProvider]) -> Bool {
        guard page == .source, !busy, !isUpgrade, items.count == 1, let provider = items.first,
              provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) else { return false }
        provider.loadDataRepresentation(forTypeIdentifier: UTType.fileURL.identifier) { [weak self] data, _ in
            Task { @MainActor in
                guard let self, let data, let url = URL(dataRepresentation: data, relativeTo: nil), url.isFileURL else {
                    return
                }
                await self.select(url)
            }
        }
        return true
    }

    func showLocation() {
        guard let installed else { return }
        let folder = URL(fileURLWithPath: installed.installation)
        NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: folder.path)
    }

    var logURL: URL? {
        let current = page == .ready ? installed?.installation : destination.path
        guard let current else { return nil }
        let folder = URL(fileURLWithPath: current, isDirectory: true)
            .appendingPathComponent(".recomp-toolkit/logs", isDirectory: true)
        let fm = FileManager.default
        if let name = page == .ready ? installed?.buildLog : pending?.log {
            let path = folder.appendingPathComponent(URL(fileURLWithPath: name).lastPathComponent)
            if path.pathExtension == "log" && fm.fileExists(atPath: path.path) { return path }
        }
        if let id = progress.jobID, UUID(uuidString: id) != nil,
           let matches = try? fm.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil) {
            return matches.filter { $0.lastPathComponent.hasPrefix(id + "-") && $0.pathExtension == "log" }
                .max { $0.lastPathComponent.localizedStandardCompare($1.lastPathComponent) == .orderedAscending }
        }
        return nil
    }

    func revealLog() {
        if let url = logURL { NSWorkspace.shared.activateFileViewerSelecting([url]) }
        else { alert = copy("The log is not available yet.", "Журнал пока недоступен.") }
    }
}
