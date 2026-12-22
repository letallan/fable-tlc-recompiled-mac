import SwiftUI
import UniformTypeIdentifiers

private let successColor = Color(red: 0.62, green: 0.83, blue: 0.68)
private let warningColor = Color(red: 1.0, green: 0.69, blue: 0.50)

private final class PanelState: ObservableObject {
    @Published var dropping = false
    @Published var hovering = false
    @Published var showingDetails = false
    @Published var confirmingReset = false
}

struct InstallerView: View {
    @ObservedObject var model: InstallModel
    @StateObject private var panel = PanelState()
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    static let size = CGSize(width: 862, height: 552)
    private var l: InstallerCopy { model.copy }
    private var issue: InstallProblem? { model.toolIssue ?? model.problem }

    private var heading: String {
        switch model.page {
        case .source: return model.isUpgrade ? (model.installed?.updateAvailable == true
            ? l("Update Fable", "Обновление Fable") : l("Rebuild Fable", "Сборка Fable")) : l.sourceTitle
        case .working:
            return model.pausing ? l("Pausing…", "Останавливаем…") : l("Installing Fable", "Устанавливаем Fable")
        case .ready: return l("Fable is ready", "Игра готова")
        case .interrupted:
            return model.problem?.kind == .interrupted
                ? l("Installation paused", "Установка на паузе")
                : l("Installation stopped", "Установка прервана")
        }
    }

    private var languageMenu: some View {
        Menu {
            ForEach(["en", "ru"], id: \.self) { code in
                Button { model.chooseLanguage(code) } label: {
                    let name = code == "en" ? "English" : "Русский"
                    if model.language == code { Label(name, systemImage: "checkmark") }
                    else { Text(name) }
                }
            }
        } label: {
            HStack(spacing: 5) {
                Image(systemName: "globe").font(.system(size: 14))
                Text(model.language.uppercased()).font(.system(size: 12, weight: .medium))
                Image(systemName: "chevron.down").font(.system(size: 9))
            }.foregroundStyle(muted).padding(.vertical, 7).contentShape(Rectangle())
        }.menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
            .help(l("Installer language", "Язык установщика"))
            .accessibilityLabel(l("Installer language", "Язык установщика"))
    }

    var body: some View {
        HStack(spacing: 0) {
            Cover(image: nil).frame(width: 398)
            VStack(alignment: .leading, spacing: 0) {
                HStack(spacing: 4) {
                    Text(heading).font(.system(size: 26, weight: .semibold, design: .serif))
                        .lineLimit(1).minimumScaleFactor(0.82).accessibilityAddTraits(.isHeader)
                    Spacer(minLength: 4)
                    languageMenu
                }.frame(height: 34)
                Group {
                    switch model.page {
                    case .source: selection
                    case .working: installing
                    case .interrupted: interrupted
                    case .ready: ready
                    }
                }
            }.padding(.horizontal, 38).padding(.top, 39).padding(.bottom, 25)
                .foregroundStyle(ivory).frame(maxWidth: .infinity)
        }.frame(width: Self.size.width, height: Self.size.height)
            .background(forest).tint(gold).preferredColorScheme(.dark)
            .animation(reduceMotion ? nil : .easeInOut(duration: 0.18), value: model.page)
            .alert("Fable TLC Installer", isPresented: Binding(get: { model.alert != nil },
                set: { if !$0 { model.alert = nil } })) {
                    Button("OK") { model.alert = nil }
                } message: { Text(model.alert ?? "") }
            .sheet(isPresented: $panel.showingDetails) { details }
            .sheet(isPresented: $model.showGuide) { PlayerGuide(language: l) }
            .alert(l("Discard this unfinished build?", "Удалить незавершённую сборку?"),
                   isPresented: $panel.confirmingReset) {
                Button(l("Keep it", "Оставить"), role: .cancel) {}
                Button(l("Start over", "Начать заново"), role: .destructive) {
                    Task { await model.startOver() }
                }
            } message: {
                Text(l("Only the temporary files of this job will be removed. Your Steam files, installed game and saves will stay in place.",
                       "Будут удалены только временные файлы этой задачи. Копия Steam, установленная игра и сохранения останутся на месте."))
            }
    }

    private func hint(_ string: String) -> some View {
        Text(string).font(.system(size: 14)).foregroundStyle(muted).lineSpacing(3)
            .fixedSize(horizontal: false, vertical: true).padding(.top, 9)
    }

    private func link(_ title: String, _ symbol: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 7) {
                Image(systemName: symbol).frame(width: 15)
                Text(title).lineLimit(1).minimumScaleFactor(0.88)
            }.font(.system(size: 13, weight: .medium)).foregroundStyle(gold)
                .padding(.vertical, 6).contentShape(Rectangle())
        }.buttonStyle(.plain)
    }

    private func primary(_ title: String, _ symbol: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 9) {
                Image(systemName: symbol).font(.system(size: 15, weight: .medium))
                Text(title)
            }
        }.buttonStyle(FableButton()).keyboardShortcut(.defaultAction)
    }

    @ViewBuilder private var selection: some View {
        hint(model.isUpgrade
            ? l("Rebuild from the installed game data. Your profiles and saves will stay in place.",
                "Соберём игру из установленных данных. Профили и сохранения останутся на месте.")
            : l("Build a native Mac app from your English Steam copy. The original files stay untouched.",
                "Соберём приложение для Mac из английской версии игры в Steam. Исходные файлы останутся на месте."))
        sourceButton.padding(.top, 21)
        destinationRow.padding(.top, 19)
        Divider().padding(.vertical, 13)
        status
        Spacer(minLength: 4)
        if model.toolIssue != nil || model.problem?.kind == .locked || model.problem?.kind == .damaged {
            primary(l.checkAgain, "arrow.clockwise") { Task { await model.refresh() } }.disabled(model.busy)
        } else if !model.isUpgrade && !model.validated {
            primary(l.chooseSource, "folder") { model.findSource() }.disabled(model.busy)
        } else if !model.isUpgrade && (model.problem?.kind == .space || model.problem?.kind == .otherFiles
                                       || model.problem?.kind == .overlap) {
            primary(l.chooseTarget, "internaldrive") { model.findLocation() }.disabled(model.busy)
        } else {
            let action = model.isUpgrade ? (model.installed?.updateAvailable == true ? l.update : l.rebuild) : l.install
            primary(action, "arrow.down.to.line") { Task { await model.install() } }
                .disabled(!model.canStart)
        }
        HStack {
            Spacer()
            if model.installed != nil {
                link(l.back, "chevron.left") { model.page = .ready }
            } else {
                link(l.existing, "folder") { model.findExisting() }
            }
            Spacer()
        }.disabled(model.busy).padding(.top, 8)
    }

    private var sourceButton: some View {
        let over = (panel.dropping || panel.hovering) && !model.isUpgrade && !model.busy
        let color = model.validated ? successColor : gold
        let shape = RoundedRectangle(cornerRadius: 13, style: .continuous)
        return Button {
            model.findSource()
        } label: {
            VStack(spacing: 8) {
                if model.busy {
                    ProgressView().controlSize(.regular).frame(height: 31)
                } else {
                    Image(systemName: model.validated ? "checkmark.circle" : "folder.badge.plus")
                        .font(.system(size: 29, weight: .regular)).foregroundStyle(color).frame(height: 31)
                }
                Text(model.source?.lastPathComponent ?? l("Drop your game folder here", "Перетащите папку игры сюда"))
                    .font(.system(size: 16, weight: .semibold)).foregroundStyle(ivory)
                    .lineLimit(1).truncationMode(.middle)
                Text(sourceHint).font(.system(size: 13)).foregroundStyle(model.source == nil ? muted : color)
                    .lineLimit(1).minimumScaleFactor(0.88)
            }.frame(maxWidth: .infinity).padding(.horizontal, 16).frame(height: 126)
                .background(over ? gold.opacity(0.10) : Color.white.opacity(0.04), in: shape)
                .overlay {
                    shape.strokeBorder(color.opacity(over ? 0.96 : 0.45),
                        style: StrokeStyle(lineWidth: over ? 1.6 : 1, dash: model.validated ? [] : [5, 4]))
                }.contentShape(shape)
        }.buttonStyle(.plain).disabled(model.isUpgrade || model.busy)
            .onHover { panel.hovering = $0 }
            .onDrop(of: [UTType.fileURL], isTargeted: $panel.dropping, perform: model.acceptDrop)
            .help(model.source.map { l.abbreviated($0.path) } ?? l.chooseSource)
    }

    private var sourceHint: String {
        if model.busy { return l("Checking files and tools…", "Проверка файлов и инструментов…") }
        if model.isUpgrade { return l("Installed Steam files", "Данные установленной игры") }
        if model.validated { return l("Steam · English   ·   Change folder…", "Steam · English   ·   Изменить папку…") }
        if model.source != nil { return l("Choose another folder…", "Выбрать другую папку…") }
        return l("Look for Fable.exe and the data folder", "В ней должны быть Fable.exe и папка data")
    }

    private var destinationRow: some View {
        HStack(spacing: 11) {
            Image(systemName: "internaldrive").font(.system(size: 19)).foregroundStyle(gold).frame(width: 26)
            VStack(alignment: .leading, spacing: 5) {
                Text(l.location).font(.system(size: 14, weight: .medium))
                Text(l.abbreviated(model.destination.path)).font(.system(size: 13)).foregroundStyle(muted)
                    .lineLimit(1).truncationMode(.middle).help(model.destination.path)
            }
            Spacer(minLength: 0)
            if !model.isUpgrade && model.page == .source {
                Button(l.change) { model.findLocation() }
                    .buttonStyle(.plain).foregroundStyle(gold).disabled(model.busy)
            }
        }.frame(height: 41)
    }

    @ViewBuilder private var status: some View {
        if let issue {
            notice(issue, lines: 3)
        } else {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 9) {
                    Image(systemName: model.busy ? "clock" : "checkmark.circle.fill")
                        .foregroundStyle(model.busy ? muted : successColor).frame(width: 17)
                    Text("Apple Command Line Tools")
                }
                HStack(spacing: 9) {
                    Image(systemName: model.space == nil ? "info.circle" : "checkmark.circle.fill")
                        .foregroundStyle(model.space == nil ? muted : successColor).frame(width: 17)
                    if let space = model.space {
                        let needed = l.bytes(space.requiredBytes), free = l.bytes(space.freeBytes)
                        Text(l("\(needed) required · \(free) free", "Нужно \(needed) · Свободно \(free)"))
                    } else {
                        Text(l("Allow about 15 GB of free space", "Понадобится около 15 ГБ свободного места"))
                    }
                }
            }.font(.system(size: 13)).foregroundStyle(muted).lineLimit(1).minimumScaleFactor(0.88)
        }
    }

    private func notice(_ issue: InstallProblem, lines: Int) -> some View {
        let disk = issue.kind == .space ? model.space : nil
        let message = l.describe(issue) + (disk.map {
            let needed = l.bytes($0.requiredBytes), free = l.bytes($0.freeBytes)
            return l(" Need \(needed), have \(free).", " Нужно \(needed), свободно \(free).")
        } ?? "")
        return HStack(alignment: .firstTextBaseline, spacing: 8) {
            Image(systemName: "exclamationmark.triangle").frame(width: 17)
            Text(message).font(.system(size: 13)).lineSpacing(2).lineLimit(lines)
                .truncationMode(.middle).textSelection(.enabled).help(message)
        }.foregroundStyle(warningColor)
    }

    @ViewBuilder private var installing: some View {
        let p = model.progress
        hint(model.pausing ? l("Waiting for the current step to stop safely.",
                                 "Ждём безопасной остановки текущего этапа.")
             : l("The first build takes several minutes. You can use your Mac while it runs.",
                 "Первая сборка займёт несколько минут. В это время можно пользоваться компьютером."))
        VStack(alignment: .leading, spacing: 0) {
            ForEach(WorkStep.allCases, id: \.rawValue) { step in
                let finished = step.rawValue < p.step.rawValue
                let current = step == p.step
                HStack(spacing: 12) {
                    ZStack {
                        if finished {
                            Image(systemName: "checkmark.circle.fill").foregroundStyle(successColor)
                        } else if current {
                            ProgressView().controlSize(.small)
                        } else {
                            Image(systemName: "circle").foregroundStyle(muted.opacity(0.55))
                        }
                    }.frame(width: 20)
                    Text(l.title(step)).lineLimit(1).minimumScaleFactor(0.88)
                        .font(.system(size: 15, weight: current ? .semibold : .regular))
                        .foregroundStyle(current ? ivory : muted)
                    Spacer(minLength: 3)
                    if current, let (index, total) = p.count {
                        Text("\(index) / \(total)").font(.system(size: 13)).monospacedDigit().foregroundStyle(gold)
                    } else if current, let amount = p.fraction {
                        Text("\(Int(amount * 100))%").font(.system(size: 13)).monospacedDigit().foregroundStyle(gold)
                    }
                }.frame(height: 40)
            }
        }.font(.system(size: 17)).padding(.top, 18)
        if let fraction = p.fraction {
            ProgressView(value: fraction).progressViewStyle(.linear).tint(gold)
                .accessibilityLabel(l.title(p.step)).padding(.top, 14)
        } else {
            ProgressView().progressViewStyle(.linear).tint(gold)
                .accessibilityLabel(l.title(p.step)).padding(.top, 14)
        }
        HStack(spacing: 9) {
            Text(progressDescription).lineLimit(1).truncationMode(.middle)
            Spacer()
            Text(p.started, style: .timer).monospacedDigit().multilineTextAlignment(.trailing).frame(width: 75)
        }.font(.system(size: 13)).foregroundStyle(muted).padding(.top, 9)
        Spacer()
        if p.allowPause {
            Button { model.pause() } label: {
                Label(model.pausing ? l("Pausing…", "Останавливаем…") : l.pause, systemImage: "pause.fill")
                    .font(.system(size: 15, weight: .medium)).frame(maxWidth: .infinity).frame(height: 46)
                    .background(Color.white.opacity(0.07), in: RoundedRectangle(cornerRadius: 9))
                    .overlay { RoundedRectangle(cornerRadius: 9).strokeBorder(gold.opacity(0.32)) }
                    .contentShape(Rectangle())
            }.buttonStyle(.plain).disabled(model.pausing)
        }
        HStack {
            Spacer()
            link(l("Build details", "Ход сборки"), "text.alignleft") { panel.showingDetails = true }
            Spacer()
        }.padding(.top, 8)
    }

    private var progressDescription: String {
        switch model.progress.step {
        case .check: return l("Verifying Steam files", "Сверяем файлы Steam")
        case .copy: return model.progress.task == "fingerprinting"
                ? l("Verifying the copy", "Проверяем копию") : l("Copying game files", "Копируем файлы игры")
        case .build:
            if model.progress.count != nil { return l("Compiling for ARM64", "Компилируем для ARM64") }
            let n = model.progress.translatedModules
            if n >= 6 { return l("Preparing the compiler", "Готовим компилятор") }
            if n > 0 { return l("Translating module \(n + 1) of 6", "Переводим модуль \(n + 1) из 6") }
            switch model.progress.lastPhase {
            case "load": return l("Finding functions in Fable.exe", "Ищем функции в Fable.exe")
            case "discover", "lift", "facts": return l("Analyzing x86 instructions", "Анализируем инструкции x86")
            case "global": return l("Generating C code for Fable.exe", "Генерируем код C для Fable.exe")
            default: return l("Translating the x86 code", "Преобразуем код x86")
            }
        case .finish: return l("Finalizing installation", "Завершаем установку")
        }
    }

    private func badge(_ symbol: String, _ color: Color) -> some View {
        HStack(spacing: 16) {
            Rectangle().frame(height: 1).foregroundStyle(
                LinearGradient(colors: [.clear, color.opacity(0.45)], startPoint: .leading, endPoint: .trailing))
            Image(systemName: symbol).font(.system(size: 38, weight: .light)).foregroundStyle(color)
                .frame(width: 62, height: 62).background(color.opacity(0.09), in: Circle())
            Rectangle().frame(height: 1).foregroundStyle(
                LinearGradient(colors: [color.opacity(0.45), .clear], startPoint: .leading, endPoint: .trailing))
        }.padding(.vertical, 19).accessibilityHidden(true)
    }

    @ViewBuilder private var ready: some View {
        let updating = model.installed?.updateAvailable == true
        hint(l("Choose your language, graphics and controls in Fable Launcher, then press Play.",
               "В лаунчере выберите язык, графику и управление, затем нажмите «Играть»."))
        badge("checkmark", successColor)
        destinationRow
        HStack {
            link(l.folder, "folder") { model.showLocation() }
            Spacer()
            link(l.showLog, "doc.text") { model.revealLog() }
        }.padding(.top, 9)
        Divider().padding(.vertical, 13)
        HStack {
            Text(updating ? l("Update available", "Доступно обновление")
                 : "Apple Silicon  ·  Metal")
                .foregroundStyle(muted).font(.system(size: 13))
            Spacer()
            link(updating ? l.update : l.rebuild, "arrow.clockwise") {
                Task { await model.prepareUpgrade() }
            }.disabled(model.busy || model.installed?.managedSource == nil)
        }
        Spacer()
        primary(l.launch, "play.fill") { Task { await model.play() } }.disabled(model.busy)
        HStack {
            Spacer()
            link(l("Find another installation…", "Найти другую установку…"), "folder.badge.gearshape") {
                model.findExisting()
            }.disabled(model.busy)
            Spacer()
        }.padding(.top, 8)
    }

    @ViewBuilder private var interrupted: some View {
        let paused = model.problem?.kind == .interrupted
        hint(model.installed != nil
             ? l("The previous installation is still available.", "Предыдущую сборку по-прежнему можно открыть.")
             : l("The original Steam files are safe.", "Исходная копия в Steam осталась без изменений."))
        badge(paused ? "pause.fill" : "exclamationmark.triangle", paused ? gold : warningColor)
        if paused && model.toolIssue == nil {
            Text(model.pending == nil ? l("Start again when you’re ready.", "Можно запустить установку заново.") : l.pauseText)
                .font(.system(size: 14)).foregroundStyle(muted).lineSpacing(3)
        } else if let issue {
            notice(issue, lines: 5)
        }
        Divider().padding(.vertical, 17)
        destinationRow
        HStack {
            if model.pending?.log != nil || model.progress.jobID != nil {
                link(l.showLog, "doc.text") { model.revealLog() }
            }
            Spacer()
            if model.installed != nil {
                link(l.launch, "play.fill") { Task { await model.play() } }.disabled(model.busy)
            }
        }.padding(.top, 8)
        Spacer(minLength: 4)
        if model.toolIssue != nil {
            primary(l.checkAgain, "arrow.clockwise") { Task { await model.refresh() } }.disabled(model.busy)
        } else if model.canResume {
            primary(paused ? l.resume : l.retry, paused ? "play.fill" : "arrow.clockwise") {
                Task { await model.install(resume: true) }
            }
        } else if model.pending != nil {
            primary(l.startOver, "arrow.counterclockwise") { panel.confirmingReset = true }.disabled(model.busy)
        } else {
            primary(l("Back to setup", "К выбору файлов"), "chevron.left") {
                Task { await model.startOver() }
            }.disabled(model.busy)
        }
        HStack {
            Spacer()
            if model.canResume || (model.toolIssue != nil && model.pending != nil) {
                link(l.startOver, "arrow.counterclockwise") { panel.confirmingReset = true }.disabled(model.busy)
            } else {
                link(l.checkAgain, "arrow.clockwise") { Task { await model.refresh() } }.disabled(model.busy)
            }
            Spacer()
        }.padding(.top, 8)
    }

    private var details: some View {
        VStack(alignment: .leading, spacing: 15) {
            Text(l("Build details", "Ход сборки")).font(.system(size: 21, weight: .semibold, design: .serif))
            ScrollViewReader { reader in
                ScrollView {
                    Text(model.progress.lastLines.isEmpty ? progressDescription
                         : l.abbreviated(model.progress.lastLines.joined(separator: "\n")))
                        .font(.system(size: 12, design: .monospaced)).textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading).padding(10)
                    Color.clear.frame(height: 1).id("tail")
                }.background(Color.black.opacity(0.25), in: RoundedRectangle(cornerRadius: 8))
                    .onAppear { reader.scrollTo("tail") }
                    .onChange(of: model.progress.lastLines.last) { _, _ in reader.scrollTo("tail") }
            }
            HStack {
                link(l.showLog, "doc.text") { model.revealLog() }
                Spacer()
                Button(l("Close", "Закрыть")) { panel.showingDetails = false }.keyboardShortcut(.defaultAction)
            }
        }.padding(24).frame(width: 550, height: 375).foregroundStyle(ivory)
            .background(forest).preferredColorScheme(.dark)
    }
}
