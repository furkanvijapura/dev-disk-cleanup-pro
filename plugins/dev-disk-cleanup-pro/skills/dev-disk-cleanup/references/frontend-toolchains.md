# Frontend/web and general toolchains

## JS/web package managers and binaries (`ecosystem: "node"` / `"browser-automation"`)

| Candidate ID | Path | Risk | Notes |
|---|---|---|---|
| `npm:cacache` | `~/.npm/_cacache` | expensive | npm's docs: self-healing, only ever needed to reclaim space |
| `npm:npx` | `~/.npm/_npx` | regenerable | |
| `npm:logs` | `~/.npm/_logs` | regenerable | |
| `yarn:classic-cache` | `~/Library/Caches/Yarn` | expensive | Yarn **classic** only — see Yarn Berry below |
| `bun:install-cache` | `~/.bun/install/cache` | expensive | |
| `deno:cache` | `~/Library/Caches/deno` | expensive | |
| `corepack:cache` | `~/.cache/node/corepack` | expensive | Breaks offline `packageManager` pins until refilled |
| `node-gyp:cache` | `~/Library/Caches/node-gyp` | regenerable | |
| `node-version:<v>` | `~/.nvm/versions/node/<v>` | expensive | Only proposed when `--scan-root` found **no** `.nvmrc`/`.node-version`/`.tool-versions` referencing it; with no scan roots, every version is preserved |
| `pnpm:store-prune` | `~/Library/pnpm/store` | expensive | **Never** a raw delete — always `pnpm store prune`, which pnpm's own docs call "not harmful". The store is hardlinked/cloned into every project's `node_modules`; deleting it directly can break every project that still references it |
| `yarn-berry:<project>` | `<project>/.yarn/cache` | expensive | Only when git does **not** track it — a zero-install repo commits this cache on purpose, and that's checked per project, not assumed |
| `playwright:cache` | `~/Library/Caches/ms-playwright` | expensive | |
| `puppeteer:cache` | `~/.cache/puppeteer` | expensive | Chrome for Testing since Puppeteer v19 |
| `cypress:cache` | `~/Library/Caches/Cypress` | expensive | `cypress cache prune` keeps the current version; this plugin trashes the whole cache instead — mention that `prune` is the gentler option if the developer only wants old versions gone |
| `selenium:cache` | `~/.cache/selenium` | expensive | |
| `electron:cache` / `electron-builder:cache` | `~/Library/Caches/electron*` | expensive | |

Project-level JS artifacts (`node_modules`, `.next`, `.nuxt`, `.turbo`,
`.vite`, `dist`, `build`, `out`, test-output directories, …) are handled by
`rec_project_artifacts`'s `node` rule. A monorepo's hoisted root
`node_modules` is handled correctly *by construction*: a workspace
package's own `package.json` only produces a candidate if that package
actually has its own `node_modules` on disk — if dependencies are hoisted
to the root, there's nothing there to find, and only the root's
`node_modules` becomes a candidate.

Blocking processes for anything `node`-tagged: a running
Metro/Next/Vite/webpack/tsserver process, or `npm`/`yarn`/`pnpm` itself.

## Python, Rust, Go, JVM (`ecosystem: "python"` / `"rust"` / `"go"` / `"jvm"`)

| Candidate ID | Path | Action | Notes |
|---|---|---|---|
| `pip:cache` | `~/Library/Caches/pip` | trash | |
| `uv:cache` | `~/.cache/uv` | **`uv cache prune`** if `uv` is installed, else trash | uv's docs explicitly say this cache is never safe to touch by hand otherwise |
| `poetry:cache` | `~/Library/Caches/pypoetry` | trash | Also holds the **default virtualenv location** — deleting it recreates envs on next use, not just re-downloads packages |
| `cargo:registry-src` / `cargo:registry-cache` / `cargo:git-checkouts` | `~/.cargo/{registry,git}/...` | trash | Cargo 1.88+ also auto-cleans entries unused 3 months (network) / 1 month (local) on its own |
| `go:build-cache` | `~/Library/Caches/go-build` | **`go clean -cache`** | |
| `go:mod-cache` | `$GOPATH/pkg/mod` | **`go clean -modcache`** | Modules are mounted read-only; a raw `rm -r` fails without `-modcacherw` — always use the command |
| `jvm:m2-repository` | `~/.m2/repository` | trash | `~/.m2/settings.xml` (credentials) sits next to this and is **never** touched; anything only `mvn install`ed locally and never published is lost |
| `jvm:ivy2-cache` / `jvm:sbt-boot` | `~/.ivy2/cache`, `~/.sbt/boot` | trash | **Only** these folders. `~/.ivy2/.credentials`, `~/.ivy2/local` (things you published locally) and `~/.sbt` settings and plugins sit next to them and are never touched. Before 1.3.0 the whole of `~/.ivy2` and `~/.sbt` was offered |

Project-level Rust (`target`), SPM (`.build`, `.swiftpm`), JVM
(`build`/`.gradle`/`.kotlin` next to a `build.gradle(.kts)`, or `target`
next to a `pom.xml`), .NET (`bin`/`obj`), Composer (`vendor` — git-tracked
protection matters a lot here, since some teams commit it on purpose), and
Terraform (`.terraform`) artifacts are all handled by
`rec_project_artifacts`.

## Docker / OrbStack / Colima and Homebrew (`ecosystem: "containers"` / `"system"`)

- `docker:vm-disk` — Docker Desktop's `Docker.raw` virtual disk is always
  `preserve`/report-only. It's sparse; its apparent size is not real usage,
  and it is never deleted or moved directly — space comes back only by
  pruning *inside* Docker.
- `docker:prune-safe` — `docker system prune -f`: dangling images, stopped
  containers, unused networks, unused build cache. Only removes things
  already unreferenced by anything running.
- `docker:prune-all-images` — `docker image prune -a -f`: wider than the
  safe prune, removes any image without a container even if the developer
  plans to reuse it. Call this out explicitly before approving.
- `docker:volumes` — **always** `preserve`/report-only, however large.
  Volumes can hold a database with no other backup. Listed by name so the
  developer can review and remove one themselves; never swept.
- `homebrew:cache` — Homebrew's own download cache; `brew cleanup -s` is
  the gentle default, run automatically on anything over 120 days.
- `homebrew:cleanup-prune-all` — `brew cleanup --prune=all -s`: every
  superseded Cellar version and cached download, not just the 120-day
  default. No rollback to the previous formula version after this runs —
  say that plainly before it's approved.

OrbStack and Colima manage their own disk image reclaim on their own
schedule (documented in their own FAQs); this plugin doesn't add bespoke
handling for either beyond what Docker-compatible commands above already
cover when they're running a Docker-compatible daemon.
