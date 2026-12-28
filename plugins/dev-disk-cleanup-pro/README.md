# Dev Disk Cleanup Pro

Find what is eating the disk on your developer Mac, and clean it up safely.

Ask Claude to "clean up my disk". It runs a read-only audit first and shows you every item with its size, its risk, why it looks stale and what it would cost to get back. Nothing changes until you approve items from that list. Approved items go to the Trash, so you can still change your mind until you empty it.

It's free and open source under the MIT license.

## What it cleans

| Area | Examples |
|---|---|
| **Xcode** | DerivedData, iOS DeviceSupport, simulator runtimes and devices, archives, SwiftPM / CocoaPods / Carthage caches |
| **Android** | NDKs, AVDs, system images, Gradle caches and wrappers, old Android Studio caches |
| **Flutter / Dart, React Native** | `.dart_tool`, pub cache, Metro / Expo / Watchman caches |
| **Web / JS** | stale `node_modules` and framework build caches, npm / yarn / pnpm / bun / deno stores, Playwright / Puppeteer / Cypress browsers |
| **Python and research** | project virtualenvs, pytest / mypy / ruff caches, pip / uv / Poetry caches, the Conda package cache |
| **Backend** | Ruby, PHP, Elixir, Scala, Rust, Go, JVM, .NET and CMake build output and caches |
| **Infra and cloud** | Docker (never volumes), Terraform providers, AWS CDK output, Minikube downloads |
| **Editors, git, OS** | VS Code / Cursor / JetBrains caches, Homebrew, logs and crash reports |

Project folders such as `node_modules`, `build` or `Pods` are only looked for inside the project folders you name.

## How it keeps your files safe

- **Audit first, always.** "Clean my machine" only starts a read-only audit.
- **Trash, not `rm -rf`.** Approved files move to the Trash. The only exceptions are a tool's own clean commands, such as `brew cleanup` or `go clean -cache`, which you see before they run.
- **Checked again before each change.** If an item changed since the audit, or a running app is using it, that item is skipped and reported.
- **Some things are never offered.** Files tracked in git, Docker volumes, lockfiles, credentials that sit next to a cache, and SDK versions your projects pin.
- **Your own data is listed but never cleaned.** AI tool history and downloaded model weights are shown with their size, and that's all. The exception is AI tool clutter: rebuildable caches are offered, and old chats from Claude, Codex, Cursor, Gemini CLI and Antigravity can be moved to the Trash with a separate yes.
- **Permanent deletions need their own yes.** Deleting a simulator runtime has no undo, so it needs separate approval. Emptying the Trash does too.

Everything runs on your Mac. The plugin's scripts make no network requests and send nothing anywhere.

## Requirements

- macOS. Linux is untested.
- Python 3.9 or later. It uses the system Python at `/usr/bin/python3`, which comes with the Xcode Command Line Tools, and has no third-party dependencies.

## Install

Ask it to "tidy my project" and it lists files that look unused (old docs, JSON, images, logs, backup copies) with a reason and a confidence. Approved files go to the Trash, or, if git keeps them, are removed on a new branch for you to review.

In Claude Code:

```text
/plugin install dev-disk-cleanup-pro --marketplace furkanvijapura/dev-disk-cleanup-pro
```

## Try it

- "My disk is almost full, clean up my dev machine. My projects are in ~/Projects."
- "Xcode is taking a lot of space, what can I remove?"
- "Find stale node_modules folders in ~/code."

Naming your project folders matters. Without them, the plugin can't tell which SDK, NDK or Node versions your projects still use, so it keeps them all.

## More

Source, changelog and issues: [github.com/furkanvijapura/dev-disk-cleanup-pro](https://github.com/furkanvijapura/dev-disk-cleanup-pro). Found a cache it misses? Open an issue or a pull request.
