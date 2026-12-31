<p align="center">
  <img src="assets/marketing/readme-header.png" alt="dev-disk-cleanup-pro: find the gigabytes your dev tools left behind. Audit first; nothing moves until you approve it." width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-10b981"></a>
  <img alt="Version 1.5.0" src="https://img.shields.io/badge/version-1.5.0-6366f1">
  <a href="https://github.com/furkanvijapura/dev-disk-cleanup-pro/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/furkanvijapura/dev-disk-cleanup-pro/actions/workflows/tests.yml/badge.svg"></a>
  <a href="CONTRIBUTING.md"><img alt="PRs welcome" src="https://img.shields.io/badge/PRs-welcome-10b981"></a>
  <img alt="Platform: macOS" src="https://img.shields.io/badge/platform-macOS-0f172a">
  <img alt="Works with Claude Code, Codex, Cursor, Gemini CLI, Antigravity, Copilot" src="https://img.shields.io/badge/works%20with-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20Cursor%20%C2%B7%20Gemini%20%C2%B7%20Antigravity%20%C2%B7%20Copilot-d97757">
</p>

**dev-disk-cleanup-pro** is an agent skill that finds what is eating your disk on a developer machine and cleans it up safely. It works in Claude Code, OpenAI Codex, Cursor, Gemini CLI, Google Antigravity and GitHub Copilot. Ask your agent to "clean up my disk" and it runs a read-only audit first, shows you every item with its size, risk and the reason it's stale, and only touches the items you approve. Approved items go to the Trash, so you can still change your mind until you empty it.

It's free and open source under the MIT license, for developers, engineers and researchers alike: app and game developers, frontend and backend engineers, and anyone whose disk fills up with virtualenvs, build folders and package caches. [Pull requests are welcome](CONTRIBUTING.md).

Why I built it, and the rules it never breaks: [I built an audit-first disk cleaner for developer Macs](https://dev.to/furkanvijapura/i-built-an-audit-first-disk-cleaner-for-developer-macs-50f1) on DEV.

<p align="center">
  <img src="assets/example-session.svg" alt="Example session: audit, approve, move to Trash" width="90%">
</p>

## Contents

- [What it cleans](#what-it-cleans)
- [Safety](#safety)
- [Installation](#installation)
- [Use with other AI agents](#use-with-other-ai-agents)
- [Usage](#usage)
- [Example](#example)
- [Running it without Claude](#running-it-without-claude)
- [Updating and uninstalling](#updating-and-uninstalling)
- [Development](#development)
- [Contributing](#contributing)
- [License](#license)
- [Support the project](#-support-the-project)

## What it cleans

| Area | Examples |
|---|---|
| **Xcode** | DerivedData, iOS DeviceSupport, simulator runtimes and devices, archives, SwiftPM / CocoaPods / Carthage caches |
| **Android** | NDKs, AVDs, system images, emulator, Gradle caches and wrappers, old Android Studio caches, Kotlin/Native |
| **Flutter / Dart, React Native** | `.dart_tool`, old Flutter build caches (even in projects you are working on), pub cache, Metro / Expo / Watchman caches |
| **Web / JS** | stale `node_modules` and framework build caches (Next, Nuxt, Vite, Turbo, Angular, Gatsby, Docusaurus…), npm / yarn / pnpm / bun / deno stores, TypeScript and Prisma caches, Playwright / Puppeteer / Cypress browsers, nvm Node versions no project uses |
| **Python and research** | project virtualenvs, `.tox`, pytest / mypy / ruff caches, Jupyter checkpoints, pip / uv / Poetry / Pipenv / PDM / pre-commit caches, the Conda package cache (through `conda clean`) |
| **Backend** | Ruby `vendor/bundle` and oversized Rails logs, Composer cache and Laravel logs, Elixir `_build` / `deps`, Scala `target` / Metals / Bloop and Coursier, Rust `target`, Go, JVM, .NET and CMake build output |
| **Infra and cloud** | Docker (never volumes), Terraform providers, `.terragrunt-cache`, AWS CDK `cdk.out`, Serverless and SAM builds, Minikube downloads |
| **Claude** | app, browser-pane and CLI caches, simulator builds, logs, and (with its own yes) old chat history |
| **Codex, Cursor, Gemini, Antigravity** | rebuildable caches and logs, and (with its own yes) old chats and Cursor's spare chat database |
| **Editors, git, OS** | VS Code / Cursor / JetBrains caches, `git gc` candidates, Homebrew, logs and crash reports |

Project-level artifacts such as `node_modules`, `build` or `Pods` are only looked for inside the project folders you name.

## Safety

The plugin is built to fail towards keeping your files.

- **Audit first, always.** "Clean my machine" only starts a read-only audit. Nothing changes until you've seen the list and approved items from it.
- **Trash, not `rm -rf`.** Approved files are moved to the Trash. The only exceptions are vendor clean commands such as `brew cleanup`, `docker system prune` and `go clean -cache`, which are shown to you as commands before they run.
- **Checked again right before each change.** Each item is re-checked just before it's touched. If it has changed since the audit, or a running process (Xcode, Gradle, Simulator…) is using it, that item is skipped and reported, and the rest of the batch carries on.
- **Some things are never offered.** Files tracked in git, Docker volumes, provisioning profiles, lockfiles, credentials that sit next to a cache, and SDK versions your projects pin are never offered for cleanup. A folder with a common name like `build` or `vendor` is only offered when git ignores it or the tool that made it marked it as a cache.
- **Your own data is listed but never swept.** AI tool history (`~/.claude`, `~/.cursor`, `~/.codex`, `~/.gemini`) and downloaded model weights (Ollama, Hugging Face) are shown with their size so you know they're there, but the cleanup script refuses to touch them.
- **"Tidy my project" is a separate mode.** It lists files in one project that look unused (old docs, JSON, images, logs, backup copies), each with a reason and a confidence. Approved files go to the Trash, or, if git keeps them, are removed on a new branch for review.
- **AI tool caches and old chats are the exception**, for Claude, Codex, Cursor, Gemini CLI and Antigravity. Caches the apps rebuild are offered like any other cache. Chats untouched for 30 days are listed separately and move to the Trash only after their own yes. Memory, sign-ins and settings are never offered.
- **Permanent deletions need their own yes.** Deleting a simulator runtime has no undo, so it needs a separate, explicit approval. Emptying the Trash does too.

The full rules are in [`safety-model.md`](plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/references/safety-model.md).

## Installation

**Requirements**

- macOS. The Trash handling and Xcode / simulator support are macOS-specific. Linux is untested.
- One of: [Claude Code](https://claude.com/claude-code), [OpenAI Codex](https://developers.openai.com/codex), [Cursor](https://cursor.com), [Gemini CLI](https://geminicli.com), [Google Antigravity](https://antigravity.google), or [GitHub Copilot](https://github.com/features/copilot) (agent mode or CLI).
- Python 3.9 or later. The plugin uses the system Python at `/usr/bin/python3`, which comes with the Xcode Command Line Tools (`xcode-select --install`). It has no third-party dependencies.

### Claude Code: install from the marketplace (recommended)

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

### Any agent: the installer

```bash
git clone https://github.com/furkanvijapura/dev-disk-cleanup-pro.git
```

```bash
cd dev-disk-cleanup-pro && ./install.sh
```

The installer finds the agents on your machine and copies the skill into each one's skills folder. See [Use with other AI agents](#use-with-other-ai-agents) for the options.

### Check that it's installed

Start a new session in your agent and ask:

```text
What can the dev-disk-cleanup skill do?
```

## Use with other AI agents

The plugin is built on the open [Agent Skills](https://agentskills.io) format: one folder with a `SKILL.md` file, plus the scripts it runs. Claude Code, Codex, Cursor, Gemini CLI, Antigravity and Copilot all read that format, so the same skill works in each. Only the folder they load it from differs.

| Agent | Skills folder the installer uses | How to trigger it |
|---|---|---|
| **Claude Code** | `~/.claude/skills/` (or install as a plugin, above) | Ask in plain language |
| **OpenAI Codex** | `~/.agents/skills/` | Ask in plain language, or type `$dev-disk-cleanup` |
| **Cursor** | `~/.cursor/skills/` | Ask in Agent mode |
| **Gemini CLI** | `~/.agents/skills/` (shared with Codex) | Ask in plain language |
| **Google Antigravity** | `~/.gemini/config/skills/` (app and CLI) | Ask in the agent panel |
| **GitHub Copilot** | `~/.copilot/skills/` | Ask in agent mode or Copilot CLI |

**Installer options**

```bash
./install.sh --list                     # supported agents, and which are on this machine
./install.sh --tool codex,cursor        # only these agents
./install.sh --all                      # every supported agent
./install.sh --link                     # symlink instead of copy, so a git pull updates it
./install.sh --dry-run                  # show what would happen
./install.sh --uninstall                # remove what the installer added
```

The installer only writes a folder named `dev-disk-cleanup`, and it won't replace one it didn't create. To update, `git pull` and run it again.

**Gemini CLI alternative.** Gemini CLI can install the skill straight from GitHub:

```bash
gemini skills install https://github.com/furkanvijapura/dev-disk-cleanup-pro.git --path plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup --consent
```

**Project-only install.** To use the skill in one project rather than everywhere, copy `plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup` into that project's `.agents/skills/` (Codex, Gemini CLI, Antigravity), `.cursor/skills/` (Cursor) or `.github/skills/` (Copilot).

**Good to know**

- Restart the agent, or start a new session, after installing.
- Some agents read more than one folder. Cursor and Copilot also read `~/.claude/skills`, so if you install for Claude Code too you may see the skill listed twice. That's harmless.
- Agents that ask before running shell commands will ask before the audit. The audit only reads, so it's safe to approve. Approve the `apply` step only for the items you chose.
- The skill is developed and tested in Claude Code. The other agents load it from their documented skills folders; if something behaves differently in yours, please [open an issue](https://github.com/furkanvijapura/dev-disk-cleanup-pro/issues).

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

Replace `~/.claude/skills/dev-disk-cleanup` with your agent's skills folder from the table above. If you installed through the Claude Code marketplace, the scripts are inside Claude Code's plugin folder instead. The paths in this repo are under `plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/scripts/`.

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

If you used the installer, `git pull` and run `./install.sh` again to update, or `./install.sh --uninstall` to remove it.

## Development

```text
.claude-plugin/marketplace.json          Claude Code marketplace listing
install.sh                               installer for every supported agent
plugins/dev-disk-cleanup-pro/
  .claude-plugin/plugin.json             plugin manifest
  skills/dev-disk-cleanup/
    SKILL.md                             instructions the agent follows
    agents/openai.yaml                   optional Codex display metadata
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

See [CHANGELOG.md](CHANGELOG.md) for release history.

## Contributing

Pull requests are welcome, from one-line fixes to whole new ecosystems. The easiest start is a cache the audit missed on your machine: [open a "New cleanup area" issue](https://github.com/furkanvijapura/dev-disk-cleanup-pro/issues/new/choose) with the path and how it's rebuilt, or add it yourself. Most new areas are a single line in a rules table.

[CONTRIBUTING.md](CONTRIBUTING.md) has the safety rules every change keeps, how to add a cleanup area, and how to run the tests. Tests run automatically on every pull request.

## License

[MIT](LICENSE) © 2026 Furkan Vijapura

This tool moves files on your machine. It's careful, but read what it proposes before you approve it, and keep backups of anything that matters.

## 💖 Support the project

Got some gigabytes back? Here is how to pass it on:

- ⭐ **[Star this repository](https://github.com/furkanvijapura/dev-disk-cleanup-pro)** so other developers can find it
- 🍴 **[Fork it](https://github.com/furkanvijapura/dev-disk-cleanup-pro/fork)** and add the cache the audit missed on your machine
- 🐛 **[Report a bug or suggest a feature](https://github.com/furkanvijapura/dev-disk-cleanup-pro/issues/new/choose)**
- 💬 **Spread the word**: send it to a friend whose disk is always full

---

<p align="center">
  <b>Made with 💜 by Furkan Vijapura</b>
</p>

<p align="center">
  <a href="https://dev.to/furkanvijapura/i-built-an-audit-first-disk-cleaner-for-developer-macs-50f1">Read the story</a> ·
  <a href="https://github.com/furkanvijapura/dev-disk-cleanup-pro/releases">Releases</a> ·
  <a href="https://github.com/furkanvijapura/dev-disk-cleanup-pro/issues">Report an issue</a>
</p>
