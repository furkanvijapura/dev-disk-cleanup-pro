<p align="center">
  <img src="assets/header.svg" alt="dev-disk-cleanup-pro: audit-first disk cleanup for developers" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-10b981"></a>
  <img alt="Version 1.0.1" src="https://img.shields.io/badge/version-1.0.1-6366f1">
  <img alt="Platform: macOS" src="https://img.shields.io/badge/platform-macOS-0f172a">
  <img alt="Claude Code plugin" src="https://img.shields.io/badge/Claude%20Code-plugin-d97757">
</p>

**dev-disk-cleanup-pro** is a [Claude Code](https://claude.com/claude-code) plugin that finds what is eating your disk on a developer machine and cleans it up safely. Ask Claude to "clean up my disk" and it runs a read-only audit first, shows you every item with its size, risk and the reason it's stale, and only touches the items you approve. Approved items go to the Trash, so you can still change your mind until you empty it.

<p align="center">
  <img src="assets/example-session.svg" alt="Example session: audit, approve, move to Trash" width="90%">
</p>

## Contents

- [What it cleans](#what-it-cleans)
- [Safety](#safety)
- [Installation](#installation)
- [Usage](#usage)
- [Example](#example)
- [Running it without Claude](#running-it-without-claude)
- [Updating and uninstalling](#updating-and-uninstalling)
- [Development](#development)
- [License](#license)

## What it cleans

| Area | Examples |
|---|---|
| **Xcode** | DerivedData, iOS DeviceSupport, simulator runtimes and devices, archives, SwiftPM / CocoaPods / Carthage caches |
| **Android** | NDKs, AVDs, system images, emulator, Gradle caches and wrappers, old Android Studio caches, Kotlin/Native |
| **Flutter / Dart, React Native** | `.dart_tool`, pub cache, Metro / Expo / Watchman caches |
| **Web / JS** | stale `node_modules` and framework build caches, npm / yarn / pnpm / bun / deno stores, Playwright / Puppeteer / Cypress browsers, nvm Node versions no project uses |
| **Toolchains** | Docker (never volumes), Homebrew, Python / Rust / Go / JVM / .NET / Composer / Terraform caches |
| **Editors, git, OS** | VS Code / Cursor / JetBrains caches, `git gc` candidates, logs and crash reports |

Project-level artifacts such as `node_modules`, `build` or `Pods` are only looked for inside the project folders you name.

## Safety

The plugin is built to fail towards keeping your files.

- **Audit first, always.** "Clean my machine" only starts a read-only audit. Nothing changes until you've seen the list and approved items from it.
- **Trash, not `rm -rf`.** Approved files are moved to the Trash. The only exceptions are vendor clean commands such as `brew cleanup`, `docker system prune` and `go clean -cache`, which are shown to you as commands before they run.
- **Checked again right before each change.** Each item is re-checked just before it's touched. If it has changed since the audit, or a running process (Xcode, Gradle, Simulator…) is using it, that item is skipped and reported, and the rest of the batch carries on.
- **Some things are never offered.** Files tracked in git, Docker volumes, provisioning profiles, lockfiles and SDK versions your projects pin are never offered for cleanup.
- **Your own data is listed but never swept.** AI tool history (`~/.claude`, `~/.cursor`, `~/.codex`, `~/.gemini`) and downloaded model weights (Ollama, Hugging Face) are shown with their size so you know they're there, but the cleanup script refuses to touch them.
- **Permanent deletions need their own yes.** Deleting a simulator runtime has no undo, so it needs a separate, explicit approval. Emptying the Trash does too.

The full rules are in [`safety-model.md`](plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/references/safety-model.md).

## Installation

**Requirements**

- macOS. The Trash handling and Xcode / simulator support are macOS-specific. Linux is untested.
- [Claude Code](https://claude.com/claude-code).
- Python 3.9 or later. The plugin uses the system Python at `/usr/bin/python3`, which comes with the Xcode Command Line Tools (`xcode-select --install`). It has no third-party dependencies.

### Option 1: install from the marketplace (recommended)

Inside Claude Code:

```text
/plugin marketplace add furkanvijapura/dev-disk-cleanup-pro
/plugin install dev-disk-cleanup-pro@dev-disk-cleanup-pro
```

Or from your terminal:

```bash
claude plugin marketplace add furkanvijapura/dev-disk-cleanup-pro
```

```bash
claude plugin install dev-disk-cleanup-pro@dev-disk-cleanup-pro
```

Restart Claude Code (or start a new session) so the skill loads.

### Option 2: install the skill by hand

```bash
git clone https://github.com/furkanvijapura/dev-disk-cleanup-pro.git
```

```bash
cp -R dev-disk-cleanup-pro/plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup ~/.claude/skills/
```

Claude Code loads skills from `~/.claude/skills` automatically in new sessions.

### Check that it's installed

Start a new Claude Code session and ask:

```text
What can the dev-disk-cleanup skill do?
```

## Usage

Just ask in plain language. For example:

- "My disk is almost full, clean up my dev machine. My projects are in ~/Projects."
- "Xcode is taking a lot of space, what can I remove?"
- "Find stale node_modules folders in ~/code."
- "Docker Desktop is eating my storage."

What happens next:

1. **Audit.** Claude runs the read-only audit and reads its report.
2. **Proposal.** You get a list grouped by area, with sizes, risk, why each item is stale and what it would cost to get it back.
3. **Approve.** Say what to remove: "all of it", "only the Xcode items", "everything except the Android images". Your approval covers exactly the items you were shown.
4. **Apply.** Approved items move to the Trash. Any skipped items are reported with the reason.
5. **Verify.** Claude checks free space per volume and offers to empty the Trash. That step is permanent, so it asks first.

Naming your project folders matters. Without them, the plugin can't tell which SDK, NDK or Node versions your projects still use, so it keeps them all.

## Example

See **[docs/example-cleanup.md](docs/example-cleanup.md)** for a full walkthrough: the prompt, the audit report, the approval, the apply result, and what a skipped item looks like.

## Running it without Claude

The scripts work on their own too.

```bash
/usr/bin/python3 ~/.claude/skills/dev-disk-cleanup/scripts/dev_disk_cleanup.py audit \
  --output-dir .dev-disk-cleanup-audit \
  --scan-root ~/Projects
```

Read `.dev-disk-cleanup-audit/report.md`, then apply only the IDs you want:

```bash
/usr/bin/python3 ~/.claude/skills/dev-disk-cleanup/scripts/dev_disk_cleanup.py apply \
  --audit-file .dev-disk-cleanup-audit/audit.json \
  --ids "npm:cacache" "xcode:swiftpm-cache" \
  --confirm I_APPROVED_THE_SELECTED_ITEMS \
  --output .dev-disk-cleanup-audit/cleanup-result.json
```

If you installed through the marketplace, the scripts are inside Claude Code's plugin folder rather than `~/.claude/skills`. The paths in this repo are under `plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/scripts/`.

## Updating and uninstalling

```bash
claude plugin marketplace update dev-disk-cleanup-pro
```

```bash
claude plugin update dev-disk-cleanup-pro@dev-disk-cleanup-pro
```

```bash
claude plugin uninstall dev-disk-cleanup-pro@dev-disk-cleanup-pro
```

If you installed the skill by hand, delete `~/.claude/skills/dev-disk-cleanup` to remove it.

## Development

```text
.claude-plugin/marketplace.json          marketplace listing
plugins/dev-disk-cleanup-pro/
  .claude-plugin/plugin.json             plugin manifest
  skills/dev-disk-cleanup/
    SKILL.md                             instructions Claude follows
    references/                          per-area guidance and the safety model
    scripts/                             audit / apply engine (stdlib only)
    tests/                               unit tests
```

Run the tests and validate the manifests:

```bash
/usr/bin/python3 -m unittest discover -s plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/tests -v
```

```bash
claude plugin validate .
```

Issues and pull requests are welcome. If you add a new cleanup area, include its risk tier and what it costs to regenerate, and add a test for anything that moves files. See [CHANGELOG.md](CHANGELOG.md) for release history.

## License

[MIT](LICENSE) © 2026 Furkan Vijapura

This tool moves files on your machine. It's careful, but read what it proposes before you approve it, and keep backups of anything that matters.
