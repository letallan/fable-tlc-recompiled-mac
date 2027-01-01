<p align="center">
  <a href="https://fable-tlc-mac.comfortingwatermelon512.chatgpt.site/?lang=en"><img src="docs/images/albion.svg" width="100%" alt="Fable: The Lost Chapters · Recompiled for Mac"></a>
</p>

<p align="center">
  <strong><a href="https://github.com/letallan/fable-tlc-recompiled-mac/releases/download/v0.1.0-preview.4/Fable-TLC-Recompiler-0.1.0-preview.4-macOS-arm64.zip">Download the Mac installer</a></strong> ·
  <a href="https://fable-tlc-mac.comfortingwatermelon512.chatgpt.site/?lang=en#trailer">Watch the trailer</a> ·
  <a href="https://fable-tlc-mac.comfortingwatermelon512.chatgpt.site/?lang=en#press">Press kit</a> ·
  <a href="README.ru.md">По-русски</a>
</p>

# Fable TLC Recompiled for Mac

Turn your own Steam copy of **Fable: The Lost Chapters** into a native Apple Silicon game. Drop the game folder into the installer, give your Mac a few minutes to compile it and launch straight into Albion. The original files stay untouched.

**Preview 4** runs on ARM64 with Metal graphics. The installer includes the recompiler. You can play without Windows, CrossOver or a separate toolkit. This independent fan project requires your own game files.

**New in Preview 4** · Larger UI settings now keep the Hero in place on the bridge, the save confirmation on screen and the maps and skill previews round. Coming from Preview 3? Select **Update** or **Rebuild** in the new installer. [Release notes](RELEASE_NOTES.md)

## Your first trip to Oakvale

You'll need about **15 GB** of free space on an Apple Silicon Mac and the unmodified English Windows files for [Fable: The Lost Chapters on Steam](https://store.steampowered.com/app/204030/). Fable Anniversary won't work. If your game is on a PC, copy the **whole folder** containing `Fable.exe` and `data` to your Mac. Apple's free Command Line Tools are enough to build the game. No paid developer account is required.

> [!IMPORTANT]
> This preview is **ad hoc signed** and **has no Apple notarization**. Download it from [the project release](https://github.com/letallan/fable-tlc-recompiled-mac/releases/tag/v0.1.0-preview.4) and check the archive against `SHA256SUMS`. If macOS blocks an unverified developer, follow [Apple's instructions](https://support.apple.com/en-us/102445) only if you trust the source and the checksum matches. Leave Gatekeeper enabled.

1. **Open the installer.** Unzip the **macOS-arm64.zip** file and open **Fable TLC Installer.app**. If the check for Apple Command Line Tools fails, open Terminal, run `xcode-select --install` and follow the prompt. Then choose **Check again**.
2. **Drop in your Steam folder.** Leave the destination at `~/Applications/fable-tlc` or pick a separate folder. Select **Install Fable**. You can pause and resume from this installer.
3. **Select Open Fable, then Play.** Read the game's agreement and create a player. Quit once to unlock that player's settings in **Fable Launcher**. Open the launcher directly for future visits.

![The Mac installer checks the game folder, disk space and Apple tools](docs/images/installer-en.png)

<details>
<summary><strong>Checking the download, updating or moving the game</strong></summary>

For the installer ZIP, type `shasum -a 256` in Terminal, add a space, drag the ZIP into the window and press Return. Compare the long string with the line ending in `macOS-arm64.zip` in the release's [SHA256SUMS](https://github.com/letallan/fable-tlc-recompiled-mac/releases/download/v0.1.0-preview.4/SHA256SUMS). If it differs, stop. A matching checksum confirms the downloaded bytes match that release. It does not replace Apple's review.

**Updating** — Quit the game, back up your whole saves folder and choose **Update** or **Rebuild** in the new installer. Replacing only the launcher leaves the old game executable in place.

**Moving** — Keep the entire installation folder together. Use **Find installed game…** if you move it. Finder may show the launcher as `Configure Fable The Lost Chapters.app`.

**Validation failed?** Restore the original English Steam files first. The installer checks [one supported executable and five DLLs](game.toml). Import translations after installation.

</details>

## A little more room for adventure

![The launcher with a test profile, display options, controls and separate text and voice selections](docs/images/launcher-en.png)

Open a section in **Fable Launcher** or press **⌘,**. The launcher and installer speak English and Russian. Available MetalFX options depend on your hardware and macOS version.

| What you'd like to do | Where to start |
| --- | --- |
| Read the map from the sofa | **Display → Interface size**. At 3840 × 2160, **Like Full HD** sets the interface to 200% while the world keeps its full resolution. The highest available mode is 3840 × 2400. |
| Soften jagged shadows | **Graphics**. Character shadow smoothing is on by default. Try high shadows with **Shadow map → Detailed · 2048 × 2048**. |
| Fight with quick reactions | Start at **1920 × 1200** with frame generation off. In **Controls**, enable **Use F1–F3 without Fn** for in-game prompts. Hold Fn for system actions. Your 1–9 quick slots stay put. |
| Pick text and voices separately | **Sound & language → Add language pack…**. Select a compatible unpacked pack you own, then choose **Text** and **Voices**. English comes from Steam. Extra languages are supplied by the player. |
| Sneak past the rest of the house | **Quiet mode · 10%** turns down the game and leaves Mac volume alone. You can also adjust speech, effects and music independently. |
| Start a less respectable Hero | The **Test profile** has its own saves. Use the folder button to locate and back up your usual Hero before experimenting. |

F1–F3 switching applies only while the game launched by **Fable Launcher** is in front. macOS may request Accessibility permission for the launcher. If you grant it, reopen the launcher. For save locations, **Hero Save** versus **World Save**, and more settings, see the [player guide](installer/PLAYER.md).

## How smooth is the ride?

On the walk through Bowerstone's market, the slowest second went from **93 to 106 game frames**. The earlier build spent 24 seconds below 100 FPS. Preview 3 stayed above 100 in this run.

![Two 120-second market walks. The earlier build averaged 111.07 FPS and Preview 3 averaged 115.68.](docs/images/benchmark-en.svg)

| Two-minute route | Earlier build · FPS | Preview 3 · FPS | Preview 3 · intervals near 8.33 ms |
| --- | ---: | ---: | ---: |
| Bowerstone Quay | 119.99 | **119.96** | 99.97% |
| Twinblade fight | 118.04 | **119.00** | 99.16% |
| Oakvale | — | **117.63** | 98.05% |
| Bowerstone market | 111.07 | **115.68** | 96.39% |

Measured on **M1 Max · macOS 27.3 · 120 Hz**, fullscreen at **1920 × 1200**, VSync off, high detail, smoothed shadows and a warm shader cache. The in-game refresh option was 100 Hz. Each result is one run. The earlier build of this port predates moving selected Direct3D 9 work to a second thread. Oakvale has no matching earlier run. The percentage counts intervals between distinct game frames within 0.5 ms of one display refresh. Repeated and generated frames are excluded.

The market still has occasional hitches. Intervals above 20 ms fell from 26 to 17, while the longest grew from 25 to 33.33 ms. **120 FPS isn't guaranteed** across the game.

<details>
<summary><strong>More pixels or more frames? See 4K and MetalFX results</strong></summary>

![Bowerstone at 1920 × 1200 scored 115.68 new FPS, 3840 × 2400 scored 113.06. Spatial 1.5× with frame generation produced 59.94 game and 59.92 intermediate FPS.](docs/images/modes.svg)

At **3840 × 2400** with a 200% interface, the market averaged **113.06 FPS**. With **MetalFX Spatial 1.5×** and experimental frame generation at 1920 × 1200, the display showed **119.86 distinct images per second**. About half came from the game. Median time between handing a game frame to the renderer and seeing it rose from 39.3 to 51.1 ms. This measures only part of input latency.

In **Performance**, **NEW** means game frames shown for the first time, **FG** means generated frames and **DSP** counts all presentations including repeats. The graph's 60/120 setting changes its warning threshold. For upscaling, choose a game resolution below the window's pixel dimensions. Rapid movements can distort generated frames. Temporal scaling can leave trails.

</details>

## Before you set out

Testing covered selected saves and scenes on one Mac. **The full campaign and older versions of macOS remain unverified.** Movies, looping skill previews, music and speech have been tested. Rare audio crackle reported during play didn't recur in a 30-minute test. Keep a backup of your saves.

[Report a bug](https://github.com/letallan/fable-tlc-recompiled-mac/issues/new/choose) with your chip, macOS version, build, region, settings and steps to reproduce it. Remove identifying details from any short log excerpt. Keep game files, local builds, profiles, full logs and saves private.

<details>
<summary><strong>Behind the scenes · What gets recompiled?</strong></summary>

The installer translates x86 instructions from `Fable.exe` and five DLLs into C, then Apple's compiler builds a local ARM64 app. The game code runs with the interpreter off. SwiftUI powers the installer and launcher. Direct3D 9 calls go through wgpu to Metal, SDL handles windowing and input, and FFmpeg decodes movies.

During startup the renderer prepares common effects from your `shaders.big` in the background. You can play right away. A new combination of lighting and materials may briefly stall on first use. The optional `Fable-graphics-v1.bin` cache records graphics settings and identifiers. Your saves work without it.

[Build from source](CONTRIBUTING.md) · [Release notes](RELEASE_NOTES.md) · [Project license](LICENSE) · [Third-party notices](THIRD_PARTY.md)

</details>

## Why I came back

*Fable* was my favourite game as a kid. I wanted to take that first walk through Oakvale again on my Mac. Find a teddy bear. Earn enough for a box of chocolates. Be left alone for a few seconds with a perfectly innocent collection of barrels.

**To everyone at Big Blue Box and Lionhead Studios, and everyone who worked on The Lost Chapters, thank you.** You made a place where a little errand for your sister could stay with someone for decades. Wanting to go back is the reason I built this.

Three projects gave me a starting point.

* [wraitii's Recomp Toolkit](https://github.com/wraitii/recomp-toolkit/tree/05392effc17c354a7315fd0102d2a304925be80d) provided the translator, runtime, renderer and installer backend.
* [BuffJesus's FableDecomp](https://github.com/BuffJesus/FableDecomp/tree/3a03a83e406951c6c3d87b0ba03946b02676ad71) mapped functions and documented how the game starts and plays its movies.
* [itar3's Fable2RecompMac](https://github.com/itar3/Fable2RecompMac) inspired the approach of building locally from the player's copy.

Thank you to their authors, contributors and the people behind [wgpu](https://github.com/gfx-rs/wgpu), [SDL](https://github.com/libsdl-org/SDL) and [FFmpeg](https://ffmpeg.org/).

---

Original project contributions are available under the [MIT License](LICENSE). The game, translations and locally generated code remain outside that license. This unofficial project is independent of Microsoft, Xbox, Lionhead Studios, Valve and Apple. [Full credits and notices](THIRD_PARTY.md).
