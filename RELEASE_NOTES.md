# Fable TLC Recompiled for Mac · Preview 3

[Download the installer](https://github.com/letallan/fable-tlc-recompiled-mac/releases/download/v0.1.0-preview.3/Fable-TLC-Recompiler-0.1.0-preview.3-macOS-arm64.zip) · [Watch the trailer](https://fable-tlc-mac.knobbyghat128.chatgpt.site/#trailer) · [Скачать и установить по-русски](https://fable-tlc-mac.knobbyghat128.chatgpt.site/?lang=ru#install)

**For players** — Choose the ZIP ending in **macOS-arm64.zip**. The **source.zip** file is for developers. Bring an Apple Silicon Mac, about 15 GB of free space and the unmodified English Windows files for [Fable: The Lost Chapters on Steam](https://store.steampowered.com/app/204030/). Game files, recompiled game code and translations stay on your Mac.

> [!IMPORTANT]
> The installer uses an **ad hoc signature** and **has no Apple notarization**. Download from the project release and check [SHA256SUMS](https://github.com/letallan/fable-tlc-recompiled-mac/releases/download/v0.1.0-preview.3/SHA256SUMS). To check a single ZIP, type `shasum -a 256` followed by a space in Terminal, drag the ZIP in and press Return. If the result differs, stop. For a macOS warning, see [Apple's advice](https://support.apple.com/en-us/102445).

### First visit

1. Unzip and open **Fable TLC Installer.app**. If Apple Command Line Tools are missing, run `xcode-select --install` in Terminal. Choose **Check again** after they finish installing.
2. Drop in the Steam folder containing `Fable.exe` and `data`. Confirm a separate destination and select **Install Fable**. The build takes a few minutes. You can pause and resume it.
3. Choose **Open Fable → Play**. Review the agreement, create a player and quit once to unlock that player's settings in **Fable Launcher**.

**Returning Heroes** — Quit, back up your entire saves folder and choose **Update** or **Rebuild** in the new installer. Launcher-only updates leave the old game executable in place. If you moved the game, choose **Find installed game…**.

### What's new

* One native launcher covers display, graphics, MetalFX, sound, text, voices, controls, interface and performance. It backs up the previous settings file. A separate **Test profile** keeps experimental saves apart.
* Five new resolutions bring the maximum to **3840 × 2400**. At 3840 × 2160 choose **Like Full HD** to enlarge the interface to 200%. Smooth character shadows are on by default. High shadow quality unlocks a detailed **2048 × 2048** map.
* **Use F1–F3 without Fn** gives in-game prompts the top row while the game is active. Hold Fn for system controls. macOS may request Accessibility permission for the launcher. Number keys 1–9 keep their original slots.
* **Quiet mode · 10%** reduces game volume while preserving the Mac's volume setting. The mixer can refill the audio buffer while the window minimizes. Movies, music, speech and looping skill previews have been tested.
* A second CPU thread prepares selected Direct3D 9 draws. MetalFX prepares motion processing at startup. Frame generation now separates the HUD from the scene on its direct path.

### Field notes

On **M1 Max with macOS 27.3**, a two-minute Bowerstone market walk averaged **115.68 game FPS**, up from **111.07** on an earlier build of this port. Gaps above 20 ms fell from 26 to 17. The longest rose from 25 to 33.33 ms. The two-minute Twinblade fight averaged **119.00 FPS**. These runs used 1920 × 1200, 120 Hz, VSync off, a warm shader cache and no frame generation. [See the measurements](https://fable-tlc-mac.knobbyghat128.chatgpt.site/#benchmarks).

Frame generation is experimental and off by default. It can add latency and distort fast movement. Temporal scaling can leave trails. Shadow quality hasn't been matched side by side against Windows. Rare reports of audio crackle remain open. Testing covers selected saves on one Mac. The full campaign and earlier macOS versions remain unverified.

---

## По-русски · Preview 3

[Скачать установщик](https://github.com/letallan/fable-tlc-recompiled-mac/releases/download/v0.1.0-preview.3/Fable-TLC-Recompiler-0.1.0-preview.3-macOS-arm64.zip) · [Трейлер](https://fable-tlc-mac.knobbyghat128.chatgpt.site/?lang=ru#trailer) · [Замеры](https://fable-tlc-mac.knobbyghat128.chatgpt.site/?lang=ru#benchmarks)

**Для игры** нужен архив **macOS-arm64.zip**. Архив **source.zip** предназначен для разработчиков. Подготовьте Mac с Apple Silicon, около 15 ГБ свободного места и оригинальную папку английской Windows-версии [Fable: The Lost Chapters из Steam](https://store.steampowered.com/app/204030/). Игра, сгенерированный код и переводы в комплект не входят.

> [!IMPORTANT]
> Установщик **подписан локально (ad hoc)**. Он **не проходил нотарификацию Apple**. Скачайте архив со страницы выпуска и сверьтесь с [SHA256SUMS](https://github.com/letallan/fable-tlc-recompiled-mac/releases/download/v0.1.0-preview.3/SHA256SUMS). В Терминале введите `shasum -a 256`, поставьте пробел, перетащите ZIP в окно и нажмите Return. Если сумма отличается, остановитесь. При предупреждении macOS см. [рекомендации Apple](https://support.apple.com/ru-ru/102445).

### Первая установка

1. Распакуйте архив и откройте **Fable TLC Installer.app**. Если не хватает Apple Command Line Tools, выполните `xcode-select --install` в Терминале. После установки нажмите **Проверить ещё раз**.
2. Перетащите в окно папку с `Fable.exe` и `data`. Проверьте, что для установки выбрано отдельное место. Нажмите **Установить Fable**. Сборка займёт несколько минут. Её можно приостановить и продолжить позже.
3. Нажмите **Открыть Fable → Играть**. Прочтите соглашение, создайте игрока и выйдите из игры. В **Fable Launcher** откроются настройки этого игрока.

**Если вы уже играли**, закройте игру, сделайте копию всей папки сохранений и выберите **Обновить** или **Пересобрать** в новом установщике. Замена одного лаунчера оставит старую версию игры. Если вы перенесли игру, нажмите **Найти установленную игру…**.

### Что изменилось

* В одном лаунчере собраны настройки экрана, графики, MetalFX, звука, языка, озвучки, управления, интерфейса и счётчиков. Он сохраняет копию прежних настроек. У **тестового профиля** отдельные сохранения.
* Добавили пять разрешений вплоть до **3840 × 2400**. При 3840 × 2160 кнопка **Как в Full HD** увеличит интерфейс до 200%. Мягкие тени на персонажах включены по умолчанию. При высоком качестве теней доступна карта **2048 × 2048**.
* Включите **Игровые действия F1–F3 без Fn**, чтобы пользоваться подсказками в активном окне игры. Удерживайте Fn для функций macOS. Система может запросить универсальный доступ для лаунчера. Цифры 1–9 сохраняют быстрые слоты.
* **Тихий режим · 10%** снижает только громкость игры. Микшер может пополнять буфер звука при сворачивании окна. Проверены ролики, музыка, речь и зацикленные превью способностей.
* Часть команд Direct3D 9 обрабатывает второй поток процессора. MetalFX готовит обработку движения при запуске. В режиме прямой генерации кадров игровой интерфейс отделяется от сцены.

### Как идёт игра

На **M1 Max с macOS 27.3** за две минуты на рынке Бауэрстоуна получили **115,68 FPS** против **111,07** в более ранней сборке этого порта. Интервалов дольше 20 мс стало 17 вместо 26. Самый длинный вырос с 25 до 33,33 мс. В двухминутном бою с Твинблейдом получили **119,00 FPS**. Замеры проводились при 1920 × 1200 на экране 120 Гц с выключенной VSync, прогретым кэшем шейдеров и без генерации кадров.

Экспериментальная генерация кадров выключена по умолчанию. Она может добавлять задержку и искажения при резких движениях. В режиме Temporal возможны шлейфы. Качество теней ещё не сравнивали напрямую с оригиналом на Windows. Редкий хрип при обычной игре остаётся открытой проблемой. Проверены отдельные сохранения на одном Mac. Всю кампанию и более ранние системы не тестировали.

---

Independent fan project · Независимый фанатский проект. Project contributions are MIT licensed. Third-party components retain their own licenses. The game and its locally generated code are outside the MIT grant.
