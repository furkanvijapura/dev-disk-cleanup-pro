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
| `typescript:cache` | `~/Library/Caches/typescript` | regenerable | Type definitions the editor fetched for plain JS files |
| `pnpm:metadata-cache` | `~/Library/Caches/pnpm` | regenerable | Package metadata only; the store is `pnpm:store-prune` above |
| `prisma:engines` | `~/.cache/prisma` | expensive | Downloaded again by the next `prisma generate` |

Project-level JS artifacts (`node_modules`, `.next`, `.nuxt`, `.turbo`,
`.vite`, `.docusaurus`, `.vercel/output`, VuePress `.temp`/`.cache`,
`dist`, `build`, `out`, test-output directories, …) are handled by
`rec_project_artifacts`'s `node` rule, and a Gatsby site's `.cache` and
`public` by its `gatsby` rule (`public` only when git ignores it). A monorepo's hoisted root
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
| `pipenv:cache` / `pdm:cache` | `~/Library/Caches/pipenv`, `~/Library/Caches/pdm` | trash | |
| `pre-commit:cache` | `~/.cache/pre-commit` | trash | Each hook's environment is rebuilt the first time it runs again |
| `conda:clean:<install>` | `<install>/pkgs` (`~/miniconda3`, `~/anaconda3`, `~/miniforge3`, `~/mambaforge`, `~/opt/…`, or `$CONDA_EXE`'s install) | **`conda clean --all --yes`** | Never a raw delete: environments hard-link into `pkgs/`, and conda knows which packages are still in use. The size shown is the whole folder; the real saving is smaller. `envs/` is never touched. Skipped when the install has no `conda` executable |
| `cargo:registry-src` / `cargo:registry-cache` / `cargo:git-checkouts` | `~/.cargo/{registry,git}/...` | trash | Cargo 1.88+ also auto-cleans entries unused 3 months (network) / 1 month (local) on its own |
| `go:build-cache` | `~/Library/Caches/go-build` | **`go clean -cache`** | |
| `go:mod-cache` | `$GOPATH/pkg/mod` | **`go clean -modcache`** | Modules are mounted read-only; a raw `rm -r` fails without `-modcacherw` — always use the command |
| `jvm:m2-repository` | `~/.m2/repository` | trash | `~/.m2/settings.xml` (credentials) sits next to this and is **never** touched; anything only `mvn install`ed locally and never published is lost |
| `jvm:ivy2-cache` / `jvm:sbt-boot` | `~/.ivy2/cache`, `~/.sbt/boot` | trash | **Only** these folders. `~/.ivy2/.credentials`, `~/.ivy2/local` (things you published locally) and `~/.sbt` settings and plugins sit next to them and are never touched. Before 1.3.0 the whole of `~/.ivy2` and `~/.sbt` was offered |
| `coursier:cache` | `~/Library/Caches/Coursier` | trash | Used by sbt, Metals and Scala CLI |
| `composer:cache` / `composer:legacy-cache` | `~/Library/Caches/composer`, `~/.composer/cache` | trash | Only the cache folder; `auth.json` and global packages in `~/.composer` stay |

Project-level Rust (`target`), SPM (`.build`, `.swiftpm`), JVM
(`build`/`.gradle`/`.kotlin` next to a `build.gradle(.kts)`, or `target`
next to a `pom.xml`), .NET (`bin`/`obj`), Composer (`vendor` — git-tracked
protection matters a lot here, since some teams commit it on purpose), and
Terraform (`.terraform`) artifacts are all handled by
`rec_project_artifacts`, along with the backend rules below.

## Backend projects (`rec_project_artifacts`)

| Ecosystem | Marker | Artifacts | Notes |
|---|---|---|---|
| `python` | `pyproject.toml`, `setup.py`, `setup.cfg`, `requirements.txt`, `Pipfile`, `environment.yml` | `.venv`, `venv`, `env`, `.tox`, `.nox`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.pytype`, `htmlcov`, `*.egg-info`, `.ipynb_checkpoints`, `build`, `dist` | A virtualenv is offered only when it holds `pyvenv.cfg`, and as **expensive**: packages installed by hand and never written down in the project are lost. `*.egg-info` is expensive too (an editable install pointing at it breaks until reinstalled). `.ipynb_checkpoints` is **destructive**: Jupyter's "Revert to checkpoint" has nothing to go back to. `.env` (secrets) is never matched |
| `ruby` | `Gemfile` | `vendor/bundle`, `tmp/cache`, `coverage`, `public/packs`, `public/packs-test`, `log/development.log`, `log/test.log` | The two logs are offered even in an active project, but only above 50 MB |
| `composer` | `composer.json` | `vendor`, `storage/logs/laravel.log` | Laravel's log: same 50 MB rule |
| `elixir` | `mix.exs` | `_build`, `deps`, `.elixir_ls`, `cover` | |
| `scala-sbt` | `build.sbt` | `target`, `project/target`, `project/project`, `.bsp`, `.bloop`, `.metals` | |
| `cmake` | `CMakeLists.txt` | `cmake-build-*` (CLion), `build`, `out` | |

## Infra and cloud tools (`ecosystem: "infra"` and `rec_project_artifacts`)

| Candidate | Path | Risk | Notes |
|---|---|---|---|
| `terraform:plugin-cache` | `$TF_PLUGIN_CACHE_DIR` or `~/.terraform.d/plugin-cache` | expensive | Providers can be hundreds of MB each; blocked while `terraform`/`terragrunt` runs |
| `minikube:cache` | `~/.minikube/cache` | expensive | Only the download cache (ISO, preloaded images). Clusters in `~/.minikube/machines` are never touched |
| project `terragrunt` | `.terragrunt-cache` next to `terragrunt.hcl` | regenerable | Often several GB per module |
| project `aws-cdk` | `cdk.out` next to `cdk.json` | regenerable | `cdk synth` rebuilds it |
| project `serverless` | `.serverless` next to `serverless.yml/.yaml/.ts/.js` | regenerable | |
| project `aws-sam` | `.aws-sam` next to `samconfig.toml` / `template.yaml` | regenerable | |

## Docker / OrbStack / Colima and Homebrew (`ecosystem: "containers"` / `"system"`)

- `docker:vm-disk` — Docker Desktop's `Docker.raw` virtual disk is always
  `preserve`/report-only. It's sparse, so the audit shows the space it really uses on
  disk, and it is never deleted or moved directly — space comes back only by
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
