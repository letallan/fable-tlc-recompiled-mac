# Fable TLC Recompiled for Mac · Preview 4

[Download the installer](https://github.com/letallan/fable-tlc-recompiled-mac/releases/download/v0.1.0-preview.4/Fable-TLC-Recompiler-0.1.0-preview.4-macOS-arm64.zip) · [Watch the trailer](https://fable-tlc-mac.comfortingwatermelon512.chatgpt.site/?lang=en#trailer) · [Скачать и установить по-русски](https://fable-tlc-mac.comfortingwatermelon512.chatgpt.site/?lang=ru#install)

**For players** — Choose the ZIP ending in **macOS-arm64.zip**. The **source.zip** file is for developers. Bring an Apple Silicon Mac, about 15 GB of free space and the unmodified English Windows files for [Fable: The Lost Chapters on Steam](https://store.steampowered.com/app/204030/). Game files, recompiled game code and translations stay on your Mac.

> [!IMPORTANT]
> The installer uses an **ad hoc signature** and **has no Apple notarization**. Download from the project release and check [SHA256SUMS](https://github.com/letallan/fable-tlc-recompiled-mac/releases/download/v0.1.0-preview.4/SHA256SUMS). To check a single ZIP, type `shasum -a 256` followed by a space in Terminal, drag the ZIP in and press Return. If the result differs, stop. For a macOS warning, see [Apple's advice](https://support.apple.com/en-us/102445).

### First visit

1. Unzip and open **Fable TLC Installer.app**. If Apple Command Line Tools are missing, run `xcode-select --install` in Terminal. Choose **Check again** after they finish installing.
2. Drop in the Steam folder containing `Fable.exe` and `data`. Confirm a separate destination and select **Install Fable**. The build takes a few minutes. You can pause and resume it.
3. Choose **Open Fable → Play**. Review the agreement, create a player and quit once to unlock that player's settings in **Fable Launcher**.

**Returning Heroes** — Quit, back up your entire saves folder and choose **Update** or **Rebuild** in the new installer. Launcher-only updates leave the old game executable in place. If you moved the game, choose **Find installed game…**.

### What changed

* **Maps and skills** keep their circular frames even at 300% UI scale. The same fix applies to weapon previews.
* **Saving** keeps the confirmation button on screen. Clicking it works on the first try after moving the pointer.
* **Travelling** keeps the Hero in position on the Guild bridge. Region names and autosave messages line up with their backgrounds.
* **Installation** uses APFS clones for eligible temporary files to save space during the build.

For a Full HD layout at 3840 × 2160, choose **Like Full HD** in the launcher. Try 300% for a larger interface.

### Tested on M1 Max

We checked eight resolution and scale combinations across 16∶9, 16∶10, 4∶3 and 5∶4 on one Mac running macOS 27.3. We also checked trading, inventory, quests and spell videos. Photo album contents, the full campaign and earlier macOS versions remain unverified. Frame generation remains experimental and off by default. The performance charts in the README show Preview 3.

---

## По-русски · Preview 4

[Скачать установщик](https://github.com/letallan/fable-tlc-recompiled-mac/releases/download/v0.1.0-preview.4/Fable-TLC-Recompiler-0.1.0-preview.4-macOS-arm64.zip) · [Трейлер](https://fable-tlc-mac.comfortingwatermelon512.chatgpt.site/?lang=ru#trailer) · [Замеры](https://fable-tlc-mac.comfortingwatermelon512.chatgpt.site/?lang=ru#benchmarks)

**Для игры** нужен архив **macOS-arm64.zip**. Архив **source.zip** предназначен для разработчиков. Подготовьте Mac с Apple Silicon, около 15 ГБ свободного места и оригинальную папку английской Windows-версии [Fable: The Lost Chapters из Steam](https://store.steampowered.com/app/204030/). Игра, сгенерированный код и переводы в комплект не входят.

> [!IMPORTANT]
> Установщик **подписан локально (ad hoc)**. Он **не проходил нотарификацию Apple**. Скачайте архив со страницы выпуска и сверьтесь с [SHA256SUMS](https://github.com/letallan/fable-tlc-recompiled-mac/releases/download/v0.1.0-preview.4/SHA256SUMS). В Терминале введите `shasum -a 256`, поставьте пробел, перетащите ZIP в окно и нажмите Return. Если сумма отличается, остановитесь. При предупреждении macOS см. [рекомендации Apple](https://support.apple.com/ru-ru/102445).

### Первая установка

1. Распакуйте архив и откройте **Fable TLC Installer.app**. Если не хватает Apple Command Line Tools, выполните `xcode-select --install` в Терминале. После установки нажмите **Проверить ещё раз**.
2. Перетащите в окно папку с `Fable.exe` и `data`. Проверьте, что для установки выбрано отдельное место. Нажмите **Установить Fable**. Сборка займёт несколько минут. Её можно приостановить и продолжить позже.
3. Нажмите **Открыть Fable → Играть**. Прочтите соглашение, создайте игрока и выйдите из игры. В **Fable Launcher** откроются настройки этого игрока.

**Если вы уже играли**, закройте игру, сделайте копию всей папки сохранений и выберите **Обновить** или **Пересобрать** в новом установщике. Замена одного лаунчера оставит старую версию игры. Если вы перенесли игру, нажмите **Найти установленную игру…**.

### Что изменилось

* **Карты и способности.** Круглые рамки сохраняют форму даже при масштабе интерфейса 300%. Исправление действует и при просмотре оружия.
* **Сохранение.** Кнопка «ОК» остаётся на экране и срабатывает с первого щелчка после перемещения курсора.
* **Переходы между локациями.** На мосту у Гильдии герой остаётся на месте. Названия областей и надпись об автосохранении совпадают с фоном.
* **Установка.** Для экономии места при сборке установщик по возможности клонирует временные файлы на APFS.

Чтобы при 3840 × 2160 интерфейс выглядел как в 1920 × 1080, нажмите **Как в Full HD** в лаунчере. Для более крупного интерфейса попробуйте 300%.

### Проверка на M1 Max

На одном Mac с macOS 27.3 проверили восемь сочетаний разрешения и масштаба при 16∶9, 16∶10, 4∶3 и 5∶4. Также проверили торговлю, инвентарь, задания и ролики заклинаний. Содержимое фотоальбома, всю кампанию и более ранние версии macOS не проверяли. Генерация кадров экспериментальная и по умолчанию выключена. Графики производительности в README относятся к Preview 3.

---

Independent fan project · Независимый фанатский проект. Project contributions are MIT licensed. Third-party components retain their own licenses. The game and its locally generated code are outside the MIT grant.
