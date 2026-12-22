import SwiftUI

struct PlayerGuide: View {
    let language: InstallerCopy
    private var l: InstallerCopy { language }
    @Environment(\.dismiss) private var dismiss

    private func section(_ title: String, _ symbol: String, _ text: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Label(title, systemImage: symbol).font(.system(size: 15, weight: .semibold)).foregroundStyle(gold)
            Text(text).font(.system(size: 13)).lineSpacing(3).foregroundStyle(ivory)
                .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
        }.frame(maxWidth: .infinity, alignment: .leading)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(l.guide).font(.system(size: 23, weight: .semibold, design: .serif))
            ScrollView {
                VStack(alignment: .leading, spacing: 17) {
                    section(l("Game files", "Файлы игры"), "folder",
                            l("Choose the original English Windows edition of Fable: The Lost Chapters from Steam. The folder should contain Fable.exe and data. A modified copy may fail verification.",
                              "Укажите папку английской Windows-версии Fable: The Lost Chapters из Steam. В ней должны быть Fable.exe и каталог data. Если проверка не проходит, восстановите оригинальные файлы через Steam."))
                    section(l("Before installing", "Перед установкой"), "internaldrive",
                            l("Allow about 15 GB on the destination disk. If Apple Command Line Tools are missing, run this command in Terminal and check again when it finishes.",
                              "На диске назначения понадобится около 15 ГБ. Если нет Apple Command Line Tools, выполните эту команду в Терминале и повторите проверку после установки."))
                    Text("xcode-select --install").font(.system(size: 13, design: .monospaced))
                        .textSelection(.enabled).padding(.horizontal, 12).padding(.vertical, 8)
                        .background(Color.white.opacity(0.06), in: RoundedRectangle(cornerRadius: 7))
                    section(l("Pause or update", "Пауза и обновление"), "arrow.clockwise",
                            l("Keep your Steam files connected during the build. After a pause, reopen the installer to resume. To update, quit the game, back up your saves and choose Update or Rebuild. For a moved installation select the folder with both Mac apps and Game Data.",
                              "Не отключайте диск с игрой во время установки. Чтобы продолжить после паузы, снова откройте установщик. Перед обновлением выйдите из игры и сделайте резервную копию сохранений. Если перенесли игру, укажите папку с обоими приложениями и Game Data."))
                    section(l("Play", "Запуск игры"), "play.circle",
                            l("Open Fable Launcher. The folder button shows your saves. To use another language, import an unpacked language pack you own, then select Text and Voices separately. Press ⌘, to open settings. Create a player in Fable and quit once to change resolution, graphics and sound in the launcher.",
                              "Откройте Fable Launcher. Кнопка с папкой ведёт к сохранениям. Для другого языка добавьте свой распакованный перевод и выберите текст и озвучку по отдельности. Нажмите ⌘, для настроек. Создайте игрока в Fable и выйдите из игры, чтобы менять разрешение, графику и звук в лаунчере."))
                    section(l("Interface and keys", "Интерфейс и клавиши"), "keyboard",
                            l("Choose Display → Like Full HD to keep the HUD readable at high resolutions. Controls lets you use F1–F3 without Fn in Fable. If prompted, allow Accessibility for Fable Launcher. Hold Fn for brightness and Mission Control.",
                              "В разделе «Экран» нажмите «Как в Full HD», чтобы увеличить интерфейс при высоком разрешении. В «Управлении» можно включить F1–F3 без Fn в игре. Если потребуется, разрешите универсальный доступ для Fable Launcher. С Fn останутся яркость и Mission Control."))
                }.padding(.trailing, 10)
            }
            HStack {
                Text("Fable TLC Recompiler").font(.caption).foregroundStyle(muted)
                Spacer()
                Button(l("Close", "Закрыть")) { dismiss() }.keyboardShortcut(.defaultAction)
            }
        }.padding(25).frame(width: 520, height: 482).foregroundStyle(ivory)
            .background(forest).preferredColorScheme(.dark)
    }
}
