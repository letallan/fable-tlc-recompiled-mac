# Credits and third-party notices

This is an independent compatibility project. It is not affiliated with or endorsed by Microsoft, Xbox, Lionhead Studios, Valve or Apple. Fable and its game content belong to their respective owners. You need your own supported copy. Please keep game files, local translations of executable code, saved games, language packs and recordings out of public releases.

## What the project changes

The original contributions in this repository are available under the [MIT License](LICENSE). Upstream material, including context in patches, remains under its original terms. No project license is granted in the game or its locally generated code.

* [Recomp Toolkit](https://github.com/wraitii/recomp-toolkit/tree/05392effc17c354a7315fd0102d2a304925be80d) supplies the static translator, compatibility runtime, renderer and installation backend. The port adds the TLC profile and code maps, patches the runtime and supplies native SwiftUI interfaces for both the installer and launcher. See [MIT license](LICENSES/recomp-toolkit/LICENSE) and [upstream notices](LICENSES/recomp-toolkit/NOTICE).
* [FableDecomp](https://github.com/BuffJesus/FableDecomp/tree/3a03a83e406951c6c3d87b0ba03946b02676ad71) documents startup, the video player and function addresses used to guide analysis. The external catalog and proprietary executables are not included. [Fable2RecompMac](https://github.com/itar3/Fable2RecompMac) was a reference for the local build approach.

The woodland cover was generated for this project. The vector book icons are drawn by [Emblem.swift](installer/Assets/Emblem.swift). The documentation previews show isolated test windows. No in-game artwork is bundled with those previews.

## Inside the installer

Paths below are relative to `Fable TLC Installer.app/Contents/Resources/`. Keep the dependency notices and source archives with the installer.

| Component | Where to find its terms and source |
| --- | --- |
| Recomp Toolkit | `kit/LICENSE`, `kit/NOTICE` and the patched files under `kit/` |
| SDL3 | `dependencies/sdl/LICENSE.txt` and `dependencies/sdl/share/licenses/` |
| Rust components, including wgpu | Individual notices in `licenses/cargo/` and version information in Cargo lockfiles |
| Lua, minimp3, miniz, stb, TinySoundFont, fonts, sound bank and other bundled resources | `kit/third_party/` and `kit/NOTICE` |
| Wine D3D headers | `kit/third_party/wine-d3d8/` and `kit/third_party/wine-d3d9/`, including COPYING.LIB |
| FFmpeg 7.1.1 | LGPL 2.1 or later. See `dependencies/ffmpeg/NOTICE.md` and `sources/ffmpeg-7.1.1.tar.xz` |
| vkd3d 2.1 shader library | LGPL 2.1 or later. See `dependencies/vkd3d/COPYING`, `dependencies/vkd3d/LICENSE`, `sources/vkd3d-2.1.tar.xz` and `sources/spirv-headers/` |
| Other tools | `licenses/extractors/` and notices within the bundled Python distribution |

The installer builds the game locally. The player supplies the source game files. FFmpeg shared libraries can be replaced with compatible builds. To relink the host with a modified shader library, rebuild the dependency from its included source, replace the local `libvkd3d_shader.a` in your build inputs, then rebuild the host. See the upstream build scripts for the dependency configuration. Nothing in the project terms limits rights under the third-party licenses.
