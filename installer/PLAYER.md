# Fable: The Lost Chapters on Mac

## Play

Select **Open Fable** in the installer or open **Fable Launcher** in the installation folder. Finder may show it as `Configure Fable The Lost Chapters.app`. Press **Play** and read the game's agreement on first launch. Keep both apps, `Game Data` and `.recomp-toolkit` together. The launcher follows the Mac's preferred language (English or Russian).

* **Text** and **Voices** select game languages separately. English comes from your Steam copy. **Add language pack…** imports an unpacked, compatible language pack that you provide. Name it, then choose its text or voices. This does not overwrite your Steam data.
* **Test profile** keeps test saves separate.
* Press **⌘,** for settings. Create a player in Fable and quit once to enable that player's resolution, quality, sound and camera settings. Choose the correct player before saving. Changing the selection here does not switch players in Fable.
* Choose **Display → Resolution** to change the scene resolution. Use **Interface size** to enlarge the map, menus and text. **Like Full HD** sets 200% at 3840 × 2160. **Original size** restores 100%.
* In **Graphics**, **Smooth character shadows** is on by default. For more detail, combine high shadows with **Shadow map → Detailed · 2048 × 2048**. Choose **Game setting** to restore the usual map size.
* In **Controls**, enable **Use F1–F3 without Fn** for on-screen actions. Hold Fn for brightness and Mission Control. If asked, allow Accessibility for **Fable Launcher**, then reopen it. The launcher switches only these three keys while its game is active. The 1–9 quick slots still work. With this option off, your Mac settings apply.
* **Sound & language → Quiet mode · 10%** reduces game volume without changing your Mac volume. It starts enabled for a new test profile.
* Choose **Performance** to display a graph. Its 60/120 FPS setting changes the warning threshold. **NEW** counts game frames, **FG** counts generated frames, **DSP** counts all presentations including repeats.
* For **MetalFX** upscaling select a resolution smaller than the window in pixels. Spatial scales one frame at a time. Temporal can leave trails. Experimental **MetalFX frame generation** targets 60 game frames plus 60 intermediate frames on a supported 120 Hz display. Disable it if you see distortions or feel input lag.

The game prepares graphics effects in the background during startup. You can play immediately. If you see `Fable-graphics-v1.bin` in your profile, it is an optional cache of render settings. Your saves work without it.

## Saves and updates

Use the saves folder button to find saves. **World Save** records world progress when available. **Hero Save** during a quest may only save your character. Quit the game before backing up the whole `Documents/My Games/Fable/Saves/` directory, including hero files, inside the selected profile.

* Main profile — `~/Library/Application Support/Fable TLC/`
* Test profile — `~/Library/Application Support/Fable TLC Launcher/Test Profile/`

Open the installer and select **Update** or **Rebuild**. Confirm the installation folder. If you moved it, use **Find installed game…** and select the folder containing both Mac apps. For a paused job choose **Resume installation**. Some steps will run again. Logs in `.recomp-toolkit/logs/` can contain local paths. Remove personal data before sharing a short excerpt.

---

## Как играть

Нажмите **Открыть Fable** в установщике или откройте **Fable Launcher** в папке установки. В Finder он может называться `Configure Fable The Lost Chapters.app`. Нажмите **Играть**. При первом запуске прочтите соглашение из своей Steam-копии. Держите оба приложения, `Game Data` и `.recomp-toolkit` вместе.

* Для перевода нажмите **Добавить перевод…** и выберите папку с распакованными файлами для английской версии игры. Выберите **Текст** и **Озвучку** по отдельности. В списках доступны только установленные компоненты. В установщик переводы не входят. Оригинальные файлы сохраняются.
* **Тестовый профиль** позволяет проверить настройки без изменения основных сохранений.
* Чтобы открыть настройки, нажмите **⌘,**. Создайте игрока в Fable и выйдите из игры. Тогда в лаунчере станут доступны его разрешение, качество графики, звук и камера. Перед сохранением проверьте имя игрока. В самой Fable игрок выбирается отдельно.
* В разделе **Экран** выберите **Разрешение**. Ползунок **Размер интерфейса** увеличивает карту, текст и меню. В разрешении 3840 × 2160 кнопка **Как в Full HD** выставит 200%. Вернуть 100% можно кнопкой **Исходный размер**.
* В разделе **Графика** по умолчанию включены **Мягкие тени на персонажах**. Для большей детализации выберите высокое качество теней и **Карта теней → Детально · 2048 × 2048**. Вернуть обычный размер можно через **Как в игре**.
* В разделе **Управление** включите **Игровые действия F1–F3 без Fn**. С Fn останутся яркость и Mission Control. Если macOS запросит разрешение, предоставьте универсальный доступ приложению **Fable Launcher** и откройте его заново. Переключение затрагивает только три клавиши в активном окне запущенной лаунчером игры. Цифры 1–9 сохраняют быстрые слоты. При выключенной настройке клавиши работают как в macOS.
* В разделе **Звук и язык** есть **Тихий режим · 10%**. Он сохраняет громкость Mac и включается по умолчанию для нового тестового профиля.
* В разделе **Счётчики** можно вывести график. Цель 60 или 120 FPS меняет порог предупреждения. **NEW** показывает кадры игры, **FG** — сгенерированные кадры, **DSP** — все показы, включая повторы.
* Для увеличения изображения в **MetalFX** задайте разрешение ниже размера окна в пикселях. В режиме Temporal возможны шлейфы. Экспериментальная **Генерация кадров MetalFX** рассчитана на 60 кадров игры и 60 промежуточных кадров при 120 Гц. Отключите её при искажениях или задержке управления.

Сразу после запуска игра начинает готовить графические эффекты в фоне. Дожидаться окончания не нужно. Если в профиле появился файл `Fable-graphics-v1.bin`, это кэш настроек отрисовки. Сохранения работают и без него.

## Сохранения и обновление

Кнопка «Папка сохранений» открывает сохранения. В свободном мире используйте **World Save**. Во время некоторых заданий **Hero Save** сохраняет только героя. Выйдите из игры и скопируйте папку `Documents/My Games/Fable/Saves/` целиком, включая файлы героя. Пути к обоим профилям указаны выше.

В установщике нажмите **Обновить** или **Пересобрать**. Проверьте папку игры. Если вы перенесли игру, нажмите **Найти установленную игру…** и укажите папку с обоими приложениями. После паузы нажмите **Продолжить установку**. Часть этапов выполнится заново. В журналах `.recomp-toolkit/logs/` встречаются личные пути. Перед отправкой удалите их из нужного отрывка.
