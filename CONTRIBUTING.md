# Building and testing the port

## Choose the build you need

The player package already contains the translation tools. To play, follow the [installation instructions](README.md). To change the port, use the public source tree and the following developer inputs.

* Apple Silicon Mac with recent Apple Command Line Tools, including Clang and Swift. The packaging and Metal tests run on macOS. The binary deployment target is 14.0. Only macOS 27.3 was exercised for this preview.
* Python 3.11 or newer and Rust 1.99.1 with the native Apple Silicon target. If using rustup, run `rustup toolchain install 1.99.1`. Cargo needs access to locked crates on first build.
* [Recomp Toolkit](https://github.com/wraitii/recomp-toolkit/tree/05392effc17c354a7315fd0102d2a304925be80d) for macOS. Use a clean distribution at revision `05392effc17c354a7315fd0102d2a304925be80d`. Its resource manifest must have that exact source and `sourceDirty=false`. The scripts look for `/Applications/Recomp Toolkit.app` or accept `--toolkit` pointing to the bundle.
* For a local game build, place an unmodified English Steam copy in `Fable The Lost Chapters/` or pass its path via `--install`. Keep that directory outside any public tree. The installer package itself can be built without game files.

From the repository root, build the installer with

```sh
python3 tools/package_installer.py
```

The result is `dist/Fable TLC Installer.app`. Patches are applied in sorted order to a private copy of the pinned toolkit. The renderer is built from its locked Rust workspace with a small patch to Metal presentation. The app includes the static translator, the TLC recipe and Swift sources. Its signature is ad hoc.

The renderer keeps separate Cargo outputs and static libraries for each macOS SDK and Clang version. After an update, the next developer build recompiles those dependencies. Compare installer bytes using the same toolchain on both sides.

For direct development builds, use

```sh
python3 tools/verify_steam.py "Fable The Lost Chapters"
python3 tools/build_game.py --target app
```

The direct build produces `build/Fable TLC.app`. Use the installer to create a movable installation with a native launcher and its own copy of the data. A normal build regenerates the translation. For host-only work, `--host-only` reuses it after verifying the fingerprints and generated source counts. Rebuild normally when those checks fail.

## Structure

| Location | Role |
| --- | --- |
| `game.toml`, `metadata*/` | Steam image identities, code ranges, entries and branch tables |
| `native/microthread.*` | Guest stack transitions and runtime hooks |
| `native/d3d9-methods.json` | Observed method signatures and guarded call information |
| `native/launcher/` | SwiftUI application, language overlays, controls and MetalFX capabilities |
| `native/fable_*.h` and `patches/` | HUD, MetalFX, audio, input, video and compatibility changes |
| `installer/Swift/`, `installer/Assets/` | Native app, artwork and icon generator. Both apps use `native/launcher/Theme.swift` |
| `installer/steam-files.tsv` | Relative resource names and expected sizes for the English copy |
| `tools/` | Build, analysis, tests and packaging |

The normal build uses the checked-in maps. For local map research, obtain Ghidra 12.1.3 with a native decompiler and the pinned [FableDecomp function catalog](https://github.com/BuffJesus/FableDecomp/blob/3a03a83e406951c6c3d87b0ba03946b02676ad71/rebuild/manifest/functions.tsv). The generator verifies the catalog hash. Generate into a new directory and review the diff before replacing any map.

```sh
python3 tools/generate_code_maps.py --ghidra "$GHIDRA_INSTALL_DIR" \
    --catalog "$FABLEDECOMP/rebuild/manifest/functions.tsv" --output build/review-maps
```

The graphics build stages the generated `bridge.rs.h` as `d3d8/d3d_bridge.h` together with the Rust archive. Rebuild both sides of this interface after changing a bridge signature. The cached dependency manifest includes their hashes.

## Verification

The source snapshot includes unit tests that need no game files. From the public source tree, run

```sh
python3 -B -m unittest discover -s tools/tests -p 'test_*.py'
sh tools/tests/engine_settings.sh
sh tools/tests/function_keys.sh
sh tools/tests/hud.sh
sh tools/tests/installer_ui.sh
sh tools/tests/metal_fx.sh
```

The keyboard tests use local event objects. They do not request Accessibility or deliver system key presses. To compare the recompiled CRT with its original translation after a local build, run `python3 -B tools/tests/compare_crt.py --build-root build` with your own build directory. This checks registers, stack bytes, exception state and import accounting on the fast path. The native checks below use the developer build root. Set `ROOT` to that directory. The test runner finds the Python interpreter through the toolkit sources link. You can override this with `RECOMP_PYTHON`.

```sh
ROOT=build
TOOLS="/Applications/Recomp Toolkit.app/Contents/Resources/python/bin"
PATH="$TOOLS:$PATH" ninja -C "$ROOT/cmake/macos" \
    runtime_tests mods_tests platform_tests seh_tests entry_dispatch_tests \
    entry_dispatch_nohooks_tests call_trace_tests interp_tests gdi_tests \
    profile_tests input_script_tests input_touch_tests controls_tests \
    ui_layer_tests gpu_fake_tests gpu_wgpu_tests dx_tests host_tests d3d9_guest_tests
sh tools/tests/toolkit_suites.sh "$ROOT" --full
sh tools/tests/metal.sh "$ROOT"
```

Omit `--full` for the runtime and mods suites alone. The broader suite also checks the renderer on Metal and isolates mock installed paths from the real project directory.

The MetalFX test needs a supported Mac and an active graphics session. The renderer tests use the locked crate cache populated by the build. They can be run with `sh tools/tests/renderer.sh`.

The D3D9 integration checks include six indexed scenes. They compare the rendered pixels, occlusion results and actual dispatch counts across the immediate and queued paths. Use `FABLE_DRAW_QUEUE=0` for a synchronous comparison and `FABLE_TRACE_DRAW_QUEUE=1` for queue statistics. The general D3D9 trace and statistics modes also force synchronous rendering.

For a local MetalFX comparison, `sh tools/tests/metal_fx.sh --score NAME` reads an existing reference recording in `build/qa-next/NAME`. It checks three sets of seven withheld midpoints. Lower mean RGB errors are better. The `sharp` metric samples high-contrast foreground detail. The `black` metric samples black pixels shared by all three images near the top and bottom. Use `--replay` instead to save example frames as well. Keep all recordings and images private.

For an installer regression, use an APFS volume and fresh test directories. These tests run the packaged installation backend with isolated storage. The protocol test uses the bundled interpreter and needs no Steam files. The Swift flow pauses during copying, resumes from a relocated installer and checks that the original installer recognizes the result. The Python test interrupts compilation and resumes it with the standalone Command Line Tools. The upgrade test clones that test installation and verifies that the profile and unrelated files survive.

```sh
sh tools/tests/installer_flow.sh "dist/Fable TLC Installer.app" "" --protocol
sh tools/tests/installer_flow.sh "dist/Fable TLC Installer.app" "Fable The Lost Chapters" --full
python3 tools/check_installer.py --full --work build/clean-test
python3 tools/check_installer.py --upgrade-from build/clean-test --work build/upgrade-test
FABLE_TEST_INSTALL=build/clean-test/installed sh tools/tests/launcher.sh
sh tools/tests/launcher_ui.sh build/clean-test/installed
```

The Swift flow test drives the same state model as the installer and uses its own temporary home. The UI test renders English and Russian windows under `build/qa/installer/`. Documentation images are pinned in `tools/release.py`. Only refresh their hashes after reviewing the pixels and removing metadata.

For a headless startup trace, run `python3 tools/build_game.py --target headless` and `python3 tools/check_boot.py`. Never share a local build, game binaries, traces, raw frame captures or the original data. Use short, redacted failure summaries.

## Prepare a local release

The release script never pushes a repository, tags a commit or uploads a file. It copies only the reviewed paths in [the source manifest](release/source-files.txt). Add any new public files explicitly and keep the list sorted. The source-only path skips the installer.

```sh
python3 tools/release.py --source-only --output build/source-check
python3 tools/release.py --steam "Fable The Lost Chapters"
python3 tools/release.py --verify dist/github/v0.1.0-preview.4 --steam "Fable The Lost Chapters"
(cd dist/github/v0.1.0-preview.4/assets && shasum -a 256 -c SHA256SUMS)
```

Use a new empty destination name for a second export. For verification, use the same release inputs. Only the generated `repository/` directory is intended for a fresh public repository. Attach the files in `assets/` to a release and use `RELEASE_NOTES.md` for the description. Review author and email settings before making a public commit. Keep private repository history separate.

The audit checks the compressed deliverables, including filenames, link targets, contents, nested source archives and embedded binaries. Use `--private-stdin` to supply extra local identifiers line by line without putting them on the command line. The report contains counts only. Unchanged upstream artifacts with public build paths are recognized by exact hashes, which must be reviewed again if the toolkit changes. The approved MIT attribution is identified by the digest of the complete license. Review and update that digest deliberately if the copyright line changes.

## Contributions

Please use small, testable changes and include steps to reproduce the issue. Submit only material you are entitled to share under the [MIT license](LICENSE). Keep third-party notices and identify any changed dependencies. For rendering reports, include the GPU, resolution, refresh rate, VSync, NEW and FG separately. For audio reports, include the output device type and when the problem began.
