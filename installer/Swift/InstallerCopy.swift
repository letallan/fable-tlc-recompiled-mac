import Foundation

struct InstallerCopy {
    let russian: Bool

    func callAsFunction(_ english: String, _ russian: String) -> String {
        self.russian ? russian : english
    }

    var sourceTitle: String { self("Install Fable", "Установка Fable") }
    var chooseSource: String { self("Choose Steam folder", "Выбрать папку Steam") }
    var chooseTarget: String { self("Choose location", "Выбрать место установки") }
    var change: String { self("Change…", "Изменить…") }
    var location: String { self("Install location", "Место установки") }
    var steam: String { self("Steam copy", "Копия из Steam") }
    var existing: String { self("Find installed game…", "Найти установленную игру…") }
    var rebuild: String { self("Rebuild", "Пересобрать") }
    var update: String { self("Update", "Обновить") }
    var resume: String { self("Resume installation", "Продолжить установку") }
    var install: String { self("Install Fable", "Установить Fable") }
    var pause: String { self("Pause installation", "Приостановить") }
    var keepGoing: String { self("Keep installing", "Продолжить установку") }
    var retry: String { self("Try again", "Повторить") }
    var startOver: String { self("Start over…", "Начать заново…") }
    var guide: String { self("Player guide", "Памятка игроку") }
    var showLog: String { self("Show log", "Журнал") }
    var folder: String { self("Show in Finder", "Показать в Finder") }
    var launch: String { self("Open Fable", "Открыть Fable") }
    var back: String { self("Back", "Назад") }
    var checkAgain: String { self("Check again", "Проверить ещё раз") }
    var pauseText: String {
        self("You can resume from this installer. Some build steps will run again.",
             "Возобновить установку можно здесь же. Часть этапов сборки выполнится заново.")
    }

    func title(_ step: WorkStep) -> String {
        switch step {
        case .check: return self("Check game files", "Проверка файлов")
        case .copy: return self("Copy Steam data", "Копирование данных")
        case .build: return self("Build for Apple Silicon", "Сборка для Apple Silicon")
        case .finish: return self("Prepare the game and launcher", "Подготовка игры и лаунчера")
        }
    }

    func describe(_ issue: InstallProblem) -> String {
        let detail = abbreviated(issue.detail)
        switch issue.kind {
        case .noGame:
            return self("Choose the game folder containing Fable.exe and data.",
                        "Выберите папку игры с Fable.exe и каталогом data.")
        case .unsupported:
            return self("This copy is unsupported. Verify the English edition in Steam.",
                        "Сборка не подходит. Проверьте файлы английской версии в Steam.") + (detail.isEmpty ? "" : " \(detail)")
        case .multiple:
            return self("Several copies found. Select just one game folder.",
                        "Найдено несколько копий. Выберите папку одной игры.")
        case .missing:
            return self("Restore the missing file in Steam.", "Восстановите файл через Steam.") + " \(detail)"
        case .overlap:
            return self("Choose a location outside the Steam game folder.",
                        "Выберите место установки за пределами папки игры из Steam.")
        case .otherFiles:
            return self("This folder is in use. Choose another location or find the installed game.",
                        "Эта папка занята. Выберите другую или найдите установленную игру.")
        case .locked:
            return self("The game folder is busy. Close the game or other installer and check again.",
                        "Папка занята. Закройте игру или второй установщик и повторите проверку.")
        case .tools:
            if detail == "C compiler" || detail.contains("compiler") || detail.contains("Xcode") {
                return self("Install Apple Command Line Tools in Terminal.", "Установите инструменты Apple в Терминале.")
                    + "\nxcode-select --install"
            }
            return self("Check the installed tools.", "Проверьте инструменты сборки.") + " \(detail)"
        case .damaged:
            return self("Check the installer and the installation folder.", "Проверьте установщик и папку игры.") + " \(detail)"
        case .space:
            return self("Free up disk space or choose another volume.", "Освободите место или выберите другой диск.")
        case .interrupted: return pauseText
        case .missingSource:
            return self("Reconnect your Steam folder or choose a new copy.",
                        "Подключите диск с игрой или выберите другую копию.") + " \(detail)"
        case .inaccessible:
            return self("Check that you can write to this location.", "Проверьте доступ к выбранной папке.")
        case .invalidInstall:
            return self("Select the folder with both Mac apps and Game Data.", "Укажите папку с обоими приложениями Mac и Game Data.")
        case .permission:
            return self("Check whether the installer can read your game and write to the selected volume.",
                        "Проверьте доступ установщика к файлам игры и запись на выбранный диск.")
        case .build:
            return self("The compiler stopped. Check the log for details, then try again.",
                        "Компилятор остановился. Проверьте журнал и повторите попытку.")
        case .changed:
            return self("The source files or build tools have changed. Start over with a verified Steam copy.",
                        "Файлы игры или инструменты изменились. Начните заново с проверенной копией Steam.")
        case .failure:
            return self("Could not complete the operation.", "Не удалось завершить операцию.") + " \(detail)"
        }
    }

    func abbreviated(_ path: String) -> String {
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        return path.replacingOccurrences(of: home + "/", with: "~/")
    }

    func bytes(_ value: Int64) -> String {
        let format = NumberFormatter()
        format.locale = Locale(identifier: russian ? "ru_RU" : "en_US")
        format.numberStyle = .decimal
        format.maximumFractionDigits = 1
        let formatted = format.string(from: NSNumber(value: Double(value) / 1e9)) ?? "–"
        return formatted + self(" GB", " ГБ")
    }
}

extension InstallModel {
    var copy: InstallerCopy { InstallerCopy(russian: language == "ru") }
}
