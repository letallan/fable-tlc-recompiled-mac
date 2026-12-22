import Foundation

// The macOS interface language is independent of the installed text and voice packs.
// The launcher works both inside an app and as a standalone Swift test binary.
enum L10n {
    static func usesRussian(_ preferences: [String]) -> Bool {
        Bundle.preferredLocalizations(from: ["en", "ru"], forPreferences: preferences).first == "ru"
    }

    static let russian = usesRussian(Locale.preferredLanguages)

    private static func label(_ english: String, _ russianText: String) -> String {
        russian ? russianText : english
    }

    static let scale133 = label("1.33×", "1,33×")
    static let scale150 = label("1.5×", "1,5×")

    static let windowMode = label("Window mode", "Режим окна")
    static let windowed = label("Windowed", "Оконный")
    static let borderless = label("Borderless", "Без рамки")
    static let fullscreen = label("Full screen", "Полноэкранный")
    static let performance = label("Performance overlay", "Показатели производительности")
    static let hide = label("Off", "Скрыть")
    static let counters = label("Counters", "Счётчики")
    static let graphMode = label("With graph", "С графиком")
    static let graphTarget = label("Graph target", "Цель графика")
    static let graphHelp = label(
        "Changes the threshold for red bars only. The game frame rate stays the same.",
        "Меняет только порог красных столбиков. Частота кадров игры остаётся прежней.")
    static func graphLegend(_ threshold: Int) -> String {
        label("NEW counts game frames, FG generated frames and DSP all presentations. Red bars mark intervals over \(threshold) ms.",
              "NEW — кадры игры, FG — промежуточные, DSP — все показы на экране. Красный столбик отмечает интервал дольше \(threshold) мс.")
    }
    static let gpuHelp = label(
        "GPU shows how much time Metal spent on this game. AGE measures the delay from frame submission to display.",
        "GPU показывает долю времени, занятого командами игры в Metal. AGE — задержка от передачи кадра до показа.")
    static let legacyGraph = label(
        "This build measures command execution time. Red bars mark intervals over 20 ms.",
        "В этой сборке счётчики используют время выполнения команд. Красные столбики отмечают интервалы дольше 20 мс.")
    static let imageFilter = label("Image filter", "Фильтр изображения")
    static let filterHelp = label("MetalFX handles upscaling. Disable it in MetalFX to select a filter.",
                                  "Изображение увеличивает MetalFX. Для выбора фильтра отключите масштабирование в разделе MetalFX.")
    static let shadowMap = label("Shadow map", "Карта теней")
    static let shadowDefault = label("Game setting", "Как в игре")
    static let shadowMore = label("Detailed · 2048 × 2048", "Детально · 2048 × 2048")
    static let shadowMapHelp = label(
        "With high shadows in Fable, doubles the map resolution to sharpen fine details. May lower frame rates. Doesn't turn disabled shadows back on.",
        "При высоком качестве теней в Fable удваивает разрешение карты. Мелкие детали становятся чётче, но FPS может снизиться. Если тени выключены в игре, они останутся выключенными.")
    static let nearest = label("Nearest neighbor", "Ближайший пиксель")
    static let bilinear = label("Bilinear", "Билинейный")
    static let adapter = label("In-game graphics card", "Видеокарта в игре")
    static let automatic = label("Automatic", "Автоматически")
    static let adapterHelp = label(
        "Changes the adapter reported to Direct3D. Your Mac still renders the game on its GPU.",
        "Меняет сведения, которые получает Direct3D. Для рендеринга всегда используется GPU Mac.")

    static let updateForFX = label(
        "This version of the game does not support MetalFX.",
        "Для MetalFX нужна сборка игры с поддержкой этой функции.")
    static let scaler = label("Upscaling", "Масштабирование")
    static let normalFilter = label("Standard filter", "Обычный фильтр")
    static let scaleLimit = label("Scale limit", "Предел увеличения")
    static let auto = label("Auto", "Авто")
    static let temporalHelp = label(
        "Temporal uses several frames to scale the scene up to 2×. Moving objects or text may leave trails.",
        "Temporal использует несколько кадров и увеличивает сцену до 2×. На движущихся объектах и буквах могут оставаться следы.")
    static let spatialHelp = label(
        "Choose a game resolution below the window size in pixels. Spatial sharpens each frame independently.",
        "Выберите в игре разрешение ниже размера окна. Spatial повышает чёткость каждого кадра отдельно.")
    static let frameGeneration = label("MetalFX frame generation", "Генерация кадров MetalFX")
    static let frameHelp = label(
        "Experimental on displays of 90 Hz or faster. At 120 Hz the target is 60 game frames plus 60 generated frames. Artifacts and input lag are possible.",
        "Экспериментально для экранов от 90 Гц. При 120 Гц цель — 60 кадров игры и 60 промежуточных. Возможны артефакты в движении и задержка управления.")
    static let noFrames = label(
        "Frame generation is unavailable on this device or build.",
        "Генерация кадров недоступна на этом устройстве или в этой сборке.")

    static let sensitivity = label("Mouse sensitivity", "Чувствительность мыши")
    static let acceleration = label("macOS mouse acceleration", "Ускорение мыши macOS")
    static let contextSummary = label("F1–F3 without Fn", "F1–F3 без Fn")
    static let contextKeys = label("Use F1–F3 without Fn", "Игровые действия F1–F3 без Fn")
    static let contextHelp = label(
        "In Fable, F1–F3 trigger the actions shown on screen. Hold Fn for brightness and Mission Control. Number keys keep their quick slots.",
        "F1–F3 выполняют действия из подсказок. С Fn они управляют яркостью и Mission Control. Цифры отвечают за быстрые слоты.")
    static let contextStandard = label(
        "Your Mac already uses standard function keys. No extra access is needed.",
        "На Mac уже включены обычные F-клавиши. Дополнительный доступ не нужен.")
    static let contextAccess = label(
        "Allow Fable Launcher in Accessibility. Only active in Fable.",
        "Разрешите универсальный доступ для Fable Launcher. Замена действует только в Fable.")
    static let contextReady = label(
        "Access granted. Keep the launcher open during play.",
        "Доступ разрешён. Оставьте лаунчер открытым во время игры.")
    static let contextGrant = label("Open Accessibility…", "Открыть универсальный доступ…")
    static let contextSkip = label("Play with Mac defaults", "Играть с клавишами macOS")
    static let contextFail = label(
        "macOS did not allow the F1–F3 switch. Check Accessibility for Fable Launcher. The game used your Mac defaults.",
        "macOS не разрешила переключение F1–F3. Проверьте универсальный доступ для Fable Launcher. В игре действовали настройки клавиатуры Mac.")
    static let keyNames = label("Key labels", "Подписи клавиш")
    static let systemLayout = label("System layout", "Системная раскладка")
    static let usLayout = label("English (US)", "Английские (US)")
    static let keyHelp = label(
        "Change key bindings in the game's control settings.",
        "Привязки действий Fable меняются в настройках управления самой игры.")
    static let controller = label("Configure controller…", "Настроить геймпад…")
    static let controllerHelp = label(
        "Save these settings and open controller setup.",
        "Сохранить параметры и открыть редактор геймпада.")
    static let quitFirst = label("Quit the game first.", "Сначала закройте игру.")

    static let settings = label("Game settings", "Параметры игры")
    static let testProfile = label("Test profile", "Тестовый профиль")
    static let mainProfile = label("Main profile", "Основной профиль")
    static let section = label("Section", "Раздел")
    static let screen = label("Display & FPS", "Экран и FPS")
    static let controls = label("Controls", "Управление")
    static let reset = label("Restore defaults", "По умолчанию")
    static let cancel = label("Cancel", "Отмена")
    static let save = label("Save", "Сохранить")
    static let failedSave = label("Couldn't save settings", "Не удалось сохранить")
    static let ok = label("OK", "ОК")

    static let noMetal = label("Metal unavailable", "Metal недоступен")
    static let settingsReadError = label(
        "Couldn't read mod-settings.json. The file is unchanged.",
        "Не удалось прочитать mod-settings.json. Файл оставлен без изменений.")
    static let checkProfile = label(
        "Check the settings file for the selected profile.",
        "Проверьте файл настроек выбранного профиля.")
    static let settingsChanged = label(
        "The settings have changed. Reopen this panel to see the latest values.",
        "Настройки уже изменились. Откройте их ещё раз, чтобы увидеть актуальные значения.")
    static let frameSummary = label("Frame generation", "Генерация кадров")
    static let graph = label("Graph", "График")
    static let graph120 = label("120 FPS graph", "График 120")
    static let graph60 = label("60 FPS graph", "График 60")

    static let chooseInstall = label(
        "Select the fable-tlc folder containing Fable TLC.app",
        "Папка fable-tlc с установленной Fable TLC.app")
    static let choose = label("Choose", "Выбрать")
    static let choosePack = label(
        "Select the language folder with .big or .lut files for the English game",
        "Папка перевода с файлами .big и/или .lut для английской версии игры")
    static let add = label("Add", "Добавить")
    static let packName = label("Language pack name", "Название перевода")
    static let packInstructions = label(
        "Choose a name for the language list. The original files stay in place.",
        "Укажите язык, который появится в списке. Исходные файлы останутся на месте.")
    static let russianLabel = label("Russian", "Русский")
    static let duplicateName = label(
        "That language already exists. Choose a new name for this version.",
        "Этот язык уже добавлен. Для другой версии укажите новое название.")

    static let title = label("Launch game", "Запуск игры")
    static let gameFolder = label("Game folder", "Папка игры")
    static let showInFinder = label("Show game in Finder", "Показать игру в Finder")
    static let changeFolder = label("Choose game folder…", "Выбрать папку игры…")
    static let locateHint = label(
        "Select the fable-tlc folder containing the installed game.",
        "Укажите папку fable-tlc с установленной игрой.")
    static let locate = label("Find game…", "Найти игру…")
    static let textLabel = label("Text", "Текст")
    static let voiceLabel = label("Voices", "Озвучка")
    static let importLanguage = label("Add language pack…", "Добавить перевод…")
    static let filterShadows = label("Smooth character shadows", "Мягкие тени на персонажах")
    static let shadowHelp = label(
        "Blends the edges of shadows on character models.",
        "Сглаживает края теней, которые падают на героя и других персонажей.")
    static let separateHelp = label(
        "Use separate settings and saves",
        "Использовать отдельные настройки и сохранения")
    static let saveFolder = label("Saves folder", "Папка сохранений")
    static let returnToGame = label("Return to game", "Вернуться в игру")
    static let play = label("Play", "Играть")

    static let display = label("Display", "Экран")
    static let graphics = label("Graphics", "Графика")
    static let soundLanguages = label("Sound & language", "Звук и язык")
    static let hud = label("Interface", "Интерфейс")
    static let metrics = label("Performance", "Счётчики")
    static let screenAndGraphics = label("Display & graphics", "Экран и графика")
    static let controlsAndHUD = label("Interface & controls", "Интерфейс и управление")
    static let displayFilters = label("Scaling & frames", "Масштаб и кадры")
    static let player = label("Player", "Игрок")
    static let playerOptions = label("Player settings", "Настройки игрока")
    static let profileChoice = label("Save location", "Где хранить сохранения")
    static let saves = label("Saves", "Сохранения")
    static let createFirst = label("Create a profile in Fable, then quit the game to edit these settings here.",
                                   "Создайте профиль в Fable и выйдите из игры. Здесь появятся его настройки.")
    static let switchHelp = label("Save the current changes before editing another player.",
                                  "Сохраните изменения, чтобы перейти к другому игроку.")
    static let playerHelp = label("Select whose settings to edit. Choose the active player in Fable.",
                                  "Выберите, чьи настройки менять. Активный игрок выбирается в самой Fable.")
    static let otherMode = label("Custom value in Fable", "Своё значение в Fable")
    static let needsPlayer = label("Choose a player to edit their settings.", "Выберите игрока для настройки.")
    static let resolution = label("Resolution", "Разрешение")
    static let refresh = label("In-game refresh rate", "Частота в игре")
    static let vsync = label("Vertical sync", "Вертикальная синхронизация")
    static let rateNote = label("Fable offers up to 100 Hz. macOS controls the actual display refresh rate.",
                                "В Fable можно выбрать до 100 Гц. Фактическую частоту экрана задаёт macOS.")
    static let hz = label("Hz", "Гц")
    static let quality = label("Detail", "Детализация")
    static let textures = label("Textures", "Текстуры")
    static let shadowQuality = label("Shadows", "Тени")
    static let effects = label("Effects", "Эффекты")
    static let meshes = label("Models", "Модели")
    static let levels = [label("Minimum", "Минимум"), label("Low", "Низкая"),
                         label("Medium", "Средняя"), label("High", "Высокая")]
    static let maxDetail = label("Maximize detail", "Всё на максимум")
    static let pcf = label("Soft shadows", "Мягкие тени")
    static let nativeGame = label("Game resolution", "Разрешение игры")
    static let noScaler = label("No upscaling", "Без увеличения")
    static let noGeneration = label("No generation", "Без генерации")
    static let pixel = label("Pixel filter", "Фильтр пикселей")
    static let quiet = label("Quiet mode · 10%", "Тихий режим · 10%")
    static let quietNote = label("Reduces all game audio without changing your Mac volume or mixer levels.",
                                 "Делает игру в 10 раз тише. Громкость Mac и уровни микшера сохраняются.")
    static let audio = label("Sound", "Звук")
    static let volume = label("Sound effects", "Звуки игры")
    static let music = label("Music", "Музыка")
    static let voices = label("Dialogue", "Речь")
    static let headphones = label("Headphones", "Наушники")
    static let subtitles = label("Subtitles", "Субтитры")
    static let opacity = label("HUD opacity", "Непрозрачность")
    static let scaleUI = label("Interface size", "Размер интерфейса")
    static let at1080 = label("Like Full HD", "Как в Full HD")
    static let nativeUI = label("Original size", "Исходный размер")
    static let hudHelp = label("Enlarges the HUD, menus and text while keeping the game resolution. The upper limit keeps menus on screen.",
                               "Увеличивает карту, меню и текст без изменения разрешения игры. Верхний предел нужен, чтобы меню помещались на экране.")
    static let smallMode = label("Select a higher resolution to enlarge the interface.",
                                 "Для увеличения интерфейса выберите разрешение выше.")
    static func likeFullHD(_ value: Int) -> String { at1080 + " · " + String(value) + "%" }
    static func fits(_ request: Int, _ current: Int) -> String {
        label("The saved size is \(request)%. This resolution allows up to \(current)%.",
              "Сохранён размер \(request)%. При этом разрешении доступно до \(current)%.")
    }
    static let tips = label("Tooltips", "Всплывающие подсказки")
    static let tutorial = label("Tutorials", "Обучение")
    static let guide = label("Guildmaster advice", "Советы Мастера Гильдии")
    static let target = label("Target indicator", "Индикатор цели")
    static let camera = label("Camera sensitivity", "Чувствительность камеры")
    static let invert = label("Invert axes", "Инверсия осей")
    static let mainCamera = label("Camera", "Камера")
    static let firstBow = label("First-person bow", "Лук от первого лица")
    static let bow = label("Bow aim", "Прицеливание из лука")
    static let heroView = label("Hero view", "Осмотр героя")
    static let vibration = label("Vibration", "Вибрация")
    static let recenter = label("Recenter camera", "Возврат камеры")
    static let more = label("More options", "Дополнительно")
    static let resetPort = label("Reset port settings", "Сбросить настройки порта")
    static let resetDetail = label("Restore display, MetalFX, input and overlay defaults? Player settings and saves stay unchanged.",
                                   "Сбросить параметры порта, MetalFX, ввода и счётчиков? Настройки игрока и сохранения останутся прежними.")
    static let folderActions = label("Game and saves folders", "Папки игры и сохранений")
    static let noOverlay = label("Counters off", "Счётчики выключены")
    static let graphShort = label("Frame graph", "График кадров")
    static let off = label("Off", "Выкл.")
    static let on = label("On", "Вкл.")

    static let englishLabel = label("English", "Английский")
    static func unreadable(_ filename: String) -> String {
        label("Can't access \(filename).",
              "Недоступен файл \(filename).")
    }
    static func invalidFile(_ filename: String) -> String {
        label("Invalid format for \(filename). Use data from the PC version of Fable TLC.",
              "Неверный формат \(filename). Нужны данные Fable TLC для ПК.")
    }
    static let unpack = label(
        "Choose an unpacked folder with text.big and fonts.big or .lut voice files.",
        "Выберите распакованную папку с text.big и fonts.big или файлами озвучки .lut.")
    static func duplicateFile(_ filename: String) -> String {
        label("Found two files named \(filename).",
              "Два файла с именем \(filename).")
    }
    static let incomplete = label(
        "Incomplete pack. Text requires text.big and fonts.big. Voices require dialogue.big and four .lut banks.",
        "Пакет неполный. Для текста нужны text.big и fonts.big, для озвучки — dialogue.big и четыре банка .lut.")
    static let uniqueName = label(
        "Choose a unique name. English is reserved for the original game.",
        "Задайте уникальное название перевода. English зарезервирован для оригинала.")
    static let wrongInstall = label(
        "Choose the installed fable-tlc folder containing Fable TLC.app and Game Data.",
        "Выберите установленную папку fable-tlc с Fable TLC.app и Game Data.")
    static let unavailableLanguage = label("The language files are unavailable.", "Языковые файлы недоступны.")
    static let checkFolder = label("Check the game folder.", "Проверьте папку игры.")
}
