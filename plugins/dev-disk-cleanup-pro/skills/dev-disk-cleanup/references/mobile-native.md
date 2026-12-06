# Mobile & native: Xcode, Android/Gradle/Kotlin, Flutter/Dart, React Native

## Xcode (`ecosystem: "xcode"`)

| Candidate ID prefix | What | Risk | Notes |
|---|---|---|---|
| `xcode:derived-missing:*` | DerivedData whose recorded workspace no longer exists | regenerable | Read from `info.plist`'s `WorkspacePath` via `plutil`, never `plistlib` |
| `xcode:derived-nometa:*` | DerivedData with no `info.plist` at all | regenerable | Usually a package-only cache from a project that was removed before it ever built |
| `device-support:<platform>:*` | Older-than-newest symbol set per device model | destructive | Grouped by the model token (`iPhone15,5`), ranked by **parsed** version, not folder-name string order — `27.0.1` correctly ranks below `27.2.1` |
| `runtime-stale:*` | A simulator runtime with zero devices on it and a newer runtime on the same platform | **irreversible** | Deleted only via `xcrun simctl runtime delete`; needs the separate irreversible confirmation |
| `device-unavailable:*` | A simulator device whose runtime is gone/incompatible | destructive | Deleted via `xcrun simctl delete <udid>`; its app data is gone, not just rebuilt |
| `xctest-device:*` | `~/Library/Developer/XCTestDevices/*` clones | regenerable | Re-cloned by the next parallel test run |
| `xcode:swiftpm-cache` | `~/Library/Caches/org.swift.swiftpm` | expensive | Equivalent to Xcode's own "Reset Package Caches" |
| `xcode:carthage-cache` | `~/Library/Caches/org.carthage.CarthageKit` | expensive | Carthage's own docs call this safe to delete |
| `xcode:cocoapods-cache` | `~/Library/Caches/CocoaPods` | expensive | `pod cache clean --all` is the supported equivalent |
| `xcode:coresimulator-caches` | `~/Library/Developer/CoreSimulator/Caches` | regenerable | Per-runtime dyld shared caches; rebuilt on next boot |
| `archive-orphan:*` | An `.xcarchive` with no `Distributions` record *and* a newer archive of the same app | destructive | **Never** proposed for a distributed archive — see below |

**Archives are not an ordinary cache.** A distributed archive's dSYMs are
the only thing that can symbolicate a crash report from that exact shipped
build; rebuilding the same source does not recreate a matching dSYM. The
recognizer reads each archive's `Info.plist` and only proposes one when
**both** are true: it has no `Distributions` record (never uploaded or
exported from this Mac) and a newer archive of the same `CFBundleIdentifier`
already exists. The newest archive of an app, and anything with a
`Distributions` record, are always `preserve`/report-only. That
`Distributions` record only reflects *this* Mac — confirm before approving
an orphan if the developer might have distributed the same archive from
another machine or CI.

**Project-level artifacts** (`ios/Pods`, `ios/.symlinks`,
`ios/Flutter/ephemeral`, `.build`, `.swiftpm`) are handled by the shared
`rec_project_artifacts` recognizer, not here — see its own section below.

Blocking processes for anything Xcode-related: `xcodebuild`, `Xcode.app`,
`Simulator.app`, `xctest`.

## Android / Gradle / Kotlin (`ecosystem: "android"`)

Ported from the predecessor `android-disk-cleanup` skill essentially
unchanged in logic — NDK pin scanning (including the "pinned via a
variable" conservative fallback React Native and multi-module builds use),
system-image-vs-AVD cross-checking, the emulator package with zero AVDs,
Android Studio caches/logs/old-version-settings, and Gradle's own
caches/wrapper dists/daemon logs with a per-subdirectory size breakdown.

New in this plugin: `~/.android/cache` and `~/.android/build-cache`
(scratch space and an old AGP cache, both regenerable), and `~/.konan`
(Kotlin/Native compiler and klib cache for Kotlin Multiplatform — large,
re-downloadable, no official "safe to delete" statement exists so it's
tagged `expensive` rather than `regenerable`).

**AVD snapshots** (`~/.android/avd/<name>.avd/snapshots`) are not a
separate candidate in this version: distinguishing a disposable Quick Boot
snapshot from a named snapshot a developer deliberately saved needs
parsing snapshot metadata this plugin doesn't yet do confidently. If asked,
point at `emulator @<name> -no-snapshot-save` and the AVD Manager's own
snapshot list instead of proposing a path to delete.

**Project-level artifacts** (`android/build`, `android/.gradle`,
`android/app/.cxx`) are handled by `rec_project_artifacts`'s `jvm-gradle`
and `react-native` rules, not here.

Blocking processes: `GradleDaemon`, `KotlinCompileDaemon`,
`gradle-launcher`, `aapt2` for anything Gradle-related;
`Android Studio.app` for Studio caches; `qemu-system-` for AVDs/system
images.

## Flutter / Dart tool state (`ecosystem: "flutter-dart"`)

Ported from the predecessor `flutter-clean` skill: `~/.dartServer`
(analyzer re-indexes on next open), the Flutter SDK's own `bin/cache`
(re-downloaded by `flutter precache`), `~/.pub-cache` (every project
re-downloads; offline work breaks until refilled), and the small
`~/.dart-tool`/`~/.flutter-devtools`/`~/.dart`/Application-Support-dart
leftovers.

**Project-level artifacts** (`.dart_tool`, `build`, `ios/Pods`,
`ios/.symlinks`, `ios/Flutter/ephemeral`, the macOS/Windows/Linux
equivalents, `.flutter-plugins*`) are handled by `rec_project_artifacts`'s
`flutter-dart` rule.

This plugin does **not** attempt the `flutter-uninstall` skill's job
(removing the SDK itself, or resolving a shadowed-install conflict where
more than one `flutter`/`dart` answers on `PATH`). If a scan turns up more
than one Flutter SDK, say so and hand off to that skill rather than
guessing which one to clean.

## React Native / Expo (`ecosystem: "react-native"`)

Metro's transform cache and haste file map live under the OS temp
directory (`$TMPDIR/metro-*`, `$TMPDIR/haste-map-*`) and are swept by
pattern match there — stop Metro first, since deleting its cache out from
under a running bundler produces confusing errors rather than a clean
rebuild. Watchman's own state cache
(`~/Library/Caches/watchman`) re-crawls watched directories on next use.
Expo's per-purpose download caches under `~/.expo/*-cache` are
re-downloaded on demand; `~/.expo/state.json` (auth state) sits right next
to them and is never touched.

**Project-level artifacts** (`android/build`, `android/app/.cxx`,
`ios/build`, `ios/Pods`, `ios/DerivedData`, `.expo`, `.metro`) are handled
by `rec_project_artifacts`'s `react-native` rule — which runs *in addition
to* the `node` rule for the same project (a React Native project has both
a `package.json` and native build directories), so don't be surprised to
see both `node_modules` and `ios/Pods` candidates for the same project
under two different `ecosystem` values.

EAS local build directories clean themselves up by default
(`EAS_LOCAL_BUILD_SKIP_CLEANUP=1` is the only way they're left behind) and
are not separately recognized here; if one turns up, it's a plain
leftover temp directory and safe to point out by hand.

## Shared project-artifact engine (`rec_project_artifacts.py`)

Every marker-file-based ecosystem above (`node`, `flutter-dart`,
`react-native`, `rust`, `swift-spm`, `jvm-gradle`, `jvm-maven`, `dotnet`,
`composer`, `terraform`, `unity`, `unreal`, `godot`) goes through one
engine: find a marker file, look only at a fixed artifact list relative to
it, require every one of {git doesn't track it, a generic name is also
git-ignored, the project has no uncommitted/unpushed git state, the
project's non-artifact files haven't changed in the ecosystem's stale-day
window}. See `safety-model.md` for exactly how that walk avoids ever
descending into an artifact directory it already matched (so nothing
inside `node_modules`, `Pods`, `target`, etc. is ever treated as its own
project).

Unity/Unreal/Godot/Carthage/NuGet/Composer are deliberately the thinner
end of this list — real, but not independently validated the way Xcode and
Android were (those had three turns of real-session bug fixing behind
them before this plugin existed). Treat a Unity/Unreal candidate with a
little more scrutiny before approving: `Saved/Logs` is listed, but the
wider `Saved/` folder (which can hold config and save data, not just logs)
deliberately is not.
