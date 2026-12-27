# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0b5] - 2026-12-27

### Security
- **A Markdown file, such as the README of a project you didn't write, could run scripts in the dashboard
  and read your secrets.** So could a file with a crafted name, once clicked. Neither runs any more. All
  earlier versions are affected
- HTML and SVG files opened from the **Content** tab no longer run as a part of the dashboard
- The dashboard's requests to check an `.env` file or to run a test only accept files of the project
- `marked` now comes with the package, and the libraries still downloaded are checked against a checksum
- `.env.<name>`, `.env.active`, backups and `.state/` are kept out of git as they are written. In a project
  that only ignored `.env`, the next `controlplane git commit` included them. If you use environments,
  check with `git ls-files '.env*' .state .backup` that none was committed
- Changing the value of a key marked `# local-only` removed the mark, so the key could then be sent to
  GitHub. The mark, and other comments at the end of the line, now stay
- Sending keys to a GitHub environment used the values of the active environment instead of its own
- Secrets are no longer passed to `gh` as arguments, which other users of the computer could see
- `vault keys` and `infra env` hide values shorter than 12 characters entirely

### Added
- `controlplane init` creates `project.yml` from the modules it finds, without the dashboard. `--dry-run`
  shows what it would write, `--yes` doesn't ask, and an existing file is never replaced
- `controlplane config password` sets a password for the dashboard. Without one, the dashboard warns when
  it listens on a network
- `controlplane artifacts` finds, adds, builds and publishes what a project distributes, as the dashboard
  does. **+ Target** in the dashboard now works too
- `controlplane changelog` shows, adds and removes entries of `CHANGELOG.md`, in the style of the file, and
  `changelog release` dates a version, writes it in the project's files, commits and tags. The dashboard's
  changelog window does the same
- `artifacts publish --to crates-io` and `--to rubygems`, also in the dashboard
- `run --timeout`, or `run.timeout` in `project.yml`, changes the 5 minutes given to each command
- `controlplane menu` lists every command, asks for what it needs and runs it. `./manage.sh` now opens the
  same menu, whose tests, lint and dashboard entries are no longer simulated
- `backup restore` puts the files of a backup back. It shows what is new and what would be replaced, and
  asks first. `--keep-existing` only adds missing files, and it can restore only some files or folders
- `config module add` and `remove`, `config env add` and `remove` change `project.yml` without touching its
  comments and layout
- The **Commands** card of the dashboard runs commands for real, after showing them and asking, and shows
  why one failed. `web --mock` keeps the simulation
- `run serve`, and other commands that keep running or read the keyboard, use the terminal until Ctrl+C.
  They were stopped after 5 minutes, without showing anything. In a stack of your own, set
  `interactive: true`
- `detect` lists the modules it found that `project.yml` doesn't have
- Commands started by `run` receive the chosen environment as `DCP_ENV`
- A folder of plain Markdown files is recognized as documentation. `run build` and `run serve` use MkDocs
  when there is a `mkdocs.yml`, and `run lint` works on Markdown

### Fixed
- An audit waiting to be saved was lost when git couldn't save it, for example without a name and an email,
  and the dashboard said nothing. It now stays, and the dashboard says why or asks for the name
- Files whose name has an apostrophe open in the dashboard
- A mistake in `project.yml` shows a message instead of a Python traceback, in JSON with `--json`, and the
  dashboard shows it too. `modules:` or `environments:` with nothing after it is accepted
- Files and the debug data can be read and edited without internet access, in a plain text box
- Buttons that did nothing: **Close Test Browser**, the workflow button of the Pages card, **Install
  git-filter-repo**, **View templates** and **Dispatch All**
- The chat's sync window no longer says "undefined ahead"
- `scripts info`, `content inspect` and `pages` print errors as JSON with `--json`
- Adding an entry or committing from the dashboard erased what `CHANGELOG.md` had under headings such as
  `### Added`. The file is no longer written again as a whole
- Saving in the dashboard, from the setup wizard to site segments, no longer erases the comments and the
  layout of `project.yml`
- Releasing a version from the dashboard only commits the files of the release, and doesn't tag when the
  commit fails. After a beta, it suggests the next beta
- **Gen Changelog** and **Gen README** said they had written a file, without writing it, and
  `docs generate changelog --write` replaced a changelog written by hand
- The version of a project is read from the right section of `pyproject.toml` and `Cargo.toml`
- `secrets set` no longer rewrites `.env` in alphabetical order without its comments and sections
- A comment at the end of a line in `.env` is no longer read as a part of the value. `CONTENT_VAULT_ENC_KEY`
  is the exception, so that files already encrypted can still be opened: `vault create` used to write a
  comment there, and now writes it on the line above
- `# local-only` after `CONTENT_VAULT_ENC_KEY` is no longer read as a part of the key by the chat, backups
  and the dashboard. What was encrypted while the key had this mark needs the key written as
  `CONTENT_VAULT_ENC_KEY="<key>  # local-only"`
- `git status` works before the first commit
- Publishing to PyPI no longer shows the token to other users of the computer, and finds it in `.env`
- Publishing to npm works with `NPM_TOKEN` alone
- A GitHub release with missing files is reported as failed
- Destinations that can't be used yet, such as Docker Hub, are no longer offered as ready
- Adding or removing an artifact target keeps the comments of `project.yml`
- The **Commands** card shows modules whose stack is detected, not only those with a stack in `project.yml`
- `run` stops everything a command started when its time is up. A server could stay behind
- `run --dry-run` and **Preview** are no longer recorded as the last operation, nor in the audit log
- `run -m` names a module that doesn't exist, and `run --json` exits with an error when nothing could run
- Restoring a backup reports files that couldn't be decrypted or encrypted, instead of restoring them as
  they were, and keeps permissions such as executable. A damaged backup is refused before the folder is
  emptied
- `run --env` refuses an environment that isn't in `project.yml`, and defaults to the project's own.
  `status` marks the active one; its `--env` option did nothing and was removed
- `quality generate config python` writes a valid `ruff.toml`
- `pages add` refuses an unknown builder or a missing folder, and `pages remove` an unknown segment
- `dns generate` refuses what isn't a domain name, and unknown mail providers
- `secrets generate` says when `ssh-keygen` or `openssl` is missing, instead of crashing
- `secrets envs cleanup` fails when there is nothing to clean up, or when GitHub refused
- `testing coverage` says what is missing, such as pytest-cov, and exits with an error
- `security scan` skips Rust's `target/` and other folders marked as caches
- Links in the generated class reports work for headings with a dot
- Setup wizard: **Auto-Detect Modules** works before `project.yml` exists. It scans the project and adds
  what it finds to the modules you listed, instead of replacing them. It could also show the modules of
  another project
- `packages install`, `update`, `list`, `outdated` and `audit`, and the dependencies window, work on the
  Python environment of the project. They used the control plane's own, so the project never got its
  packages. Without an environment, they say how to create one
- `packages outdated` no longer lists the project itself when PyPI has another package with its name
- `packages install` uses the Gradle wrapper of the project, and a command that takes too long is
  reported instead of crashing
- `docker generate compose`, the Compose wizard and the setup wizard use the project's Compose file, under
  any of its four names, instead of writing a second one that Docker Compose ignores
- `docker generate compose` gives each service its own port and image, sets `NODE_ENV` for Node only, and
  leaves out documentation and libraries
- `quality check`, `lint`, `typecheck`, `test` and `format` exit with an error when a check fails, with
  `--json` too, so scripts and CI notice
- `packages outdated` and `packages audit` report a check that couldn't be done, instead of "All packages up
  to date" or "No vulnerabilities". `cargo outdated` works in workspaces, and `npm audit` no longer counts
  each vulnerability twice
- `docs links` checks every Markdown file instead of the first 100. It understands links with a title,
  spaces or parentheses, HTML anchors and repeated headings, skips examples in code, and lists links to
  other repositories separately
- Generated workflows, from the commands and the wizards, run on the project's default branch and check its
  real source folder, instead of `main` and `src/`
- `run` shows why a command failed, from both its outputs (`-v` shows all of it), and `run --dry-run` shows
  the commands that would run
- `testing run` shows the reason of each failure and import error, says when pytest is missing, and no longer
  reports 0 passed when a test failed
- `run`, `quality` and `testing` find the tools of the project's virtual environment first
- `.gitignore` and `.dockerignore` advice keeps `Cargo.lock` and the Gradle and Maven wrappers, and lists the
  folders of the build tool in use
- Rust tests are counted, wherever they are, and `testing status` and `testing inventory` agree
- `quality` commands, the dashboard and the health score only use the tools for the project's stacks: a Rust
  project isn't asked for a type-checker, nor checked with Ruff
- The risk report lists a low number of tests again, and the CI wizard sees stacks that aren't declared in
  `project.yml`
- Docusaurus sites build without a repository address: the GitHub link is left out
- The secret scan no longer reports made-up values such as `AKIAIOSFODNN7EXAMPLE`, or a private key header
  without a key. It says how many it left out. A real key in a test is still reported
- The health score finds the README and license in any letter case, only asks Python projects for
  `pyproject.toml`, and asks for a lock file only where one is usual; dependency advice no longer names Python
  tools in other projects
- Docker Compose is seen as installed when it is a plugin of Docker, and as missing when only the old
  `docker-compose` is there, which the dashboard doesn't use
- Dependencies window: installing or removing packages of another language no longer runs pip

## [0.2.0b4] - 2026-12-27

### Security
- **While the dashboard was open, a page on any other website could use it: run commands, change
  files, and read secrets.** It now refuses requests from other sites. All earlier versions are affected
- The dashboard only answers to `localhost`, IP addresses and the name in `web.host`. To open it under
  another name, add it to the new `web.allowed_hosts`
- A name or token in the address of the git remote is no longer copied into Docusaurus sites

### Fixed
- Docusaurus sites: links to a folder's README work in smart folders, and links to files that aren't
  part of the site open them on GitHub. Links in code examples are left as written
- Docusaurus sites have an icon
- `security scan` checks hidden folders such as `.github` and `.vscode`, and hidden files in the
  dashboard too
- `k8s status` and `k8s validate` no longer crash on a manifest with an empty field, such as `metadata:`
- `pages build`, `merge`, `deploy` and `ci` exit with an error when they fail with `--json` too
- `posture invalidate` works without the dashboard
- Projects with only a `Pipfile` are installed with pipenv. With only a `setup.cfg`, the error says what
  to add
- `POST /api/vault/import` restores files that aren't text, and reports the variables it removes as
  `removed` instead of `kept`
- The `Dockerfile` builds, and runs the dashboard for the project mounted in `/project`

### Added
- `vault import`, to restore a copy made with `vault export`

## [0.2.0b3] - 2026-12-27

### Fixed
- The GitHub Pages workflow builds the site from a fresh checkout. **Run `controlplane pages ci` again**
  if yours was written by an earlier version
- `pages build` works for smart folders, and for Docusaurus without the `[web]` extra
- Git status no longer cuts the first letter of the first changed file, or counts it as staged

### Added
- `pages build --base-url`, to publish a site outside the dashboard

## [0.2.0b2] - 2026-12-27

### Fixed
- Switching environment no longer loses values: `.env` is saved on the first switch, and edits made in
  the dashboard or before locking are kept
- `vault unlock` and `vault status` work on locked files
- Auto-lock no longer encrypts `.env` with the passphrase of the previous environment after a switch
- `vault export` saves a file, and `--json` can be redirected
- `security scan` checks every file instead of the first 500, and names those too large to check.
  The activity log shows the number of findings instead of always 0
- Without a `project.yml`, the message suggests `controlplane web` instead of a command that doesn't exist
- `metrics health` and `metrics report` work on the command line, instead of failing most checks,
  and the health score sees the git remote and `.env` files
- `k8s validate` no longer reports an error on `kustomization.yaml`
- Documentation sites keep links whose text is a file name, and links to a section of a page
- Spring projects with a `build.gradle.kts` are recognised
- `--json` prints only JSON for `pages build`, `pages deploy`, `k8s validate`, `docs links`,
  `metrics health`, `security scan` and `security posture`

### Documentation
- New README and quick start, based on the package published on PyPI, with captures and diagrams
- New reference for `project.yml`
- Guides corrected against the code: commands, API, stacks, vault, content, sites and audit

## [0.2.0b1] - 2026-12-27

First beta meant to be installed with `uv` or `pip`, instead of run from a checkout.

### Added
- `devops-control-plane` command, the same as `controlplane`
- Workflow that tests the built package, and publishes it to PyPI for a `v*` tag

### Changed
- **Breaking:** the Python module is now `devops_control_plane` instead of `src`, which hid a
  project's own `src` folder. Run `python -m devops_control_plane.main`, and repeat
  `pip install -e .` in an existing checkout
- Audits, diagrams, coverage and `mypy` find a project's source folder when it isn't `src`
- Encryption (`cryptography`) is always installed: vault commands failed without it
- The package no longer contains tests, and the source archive only what it needs

### Fixed
- `controlplane web` explains how to add the dashboard when Flask is missing
- Restarting from the dashboard works without `manage.sh`
- The GitHub token and the WSL tunnel use the managed project's folder, not the install folder

## Before 0.2.0b1

### 🐛 Bug Fixes
- tracking
- git sync tracking
- git sync tracking
- quick
