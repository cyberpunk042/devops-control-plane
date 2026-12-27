# Changelog and releases

`CHANGELOG.md` tells the people who use your project what each version changed. The command line and the
dashboard's **Integrations → Git → Changelog** window do the same things.

## Write it

```bash
controlplane changelog init                                   # a first one, from the git history
controlplane changelog add "Invoices show the right total" -t fix
controlplane changelog show                                   # what isn't released yet
controlplane changelog remove "right total"                   # a part of the text is enough
```

You can also edit the file by hand. Only the lines concerned change, and what is added follows the
headings, the bullets and the line length that the file already has:

| Headings of the file | `-t feat` goes under | `-t fix` goes under |
|---|---|---|
| [Keep a Changelog](https://keepachangelog.com) | `### Added` | `### Fixed` |
| Written by a tool from the commits | `### Features` | `### Bug Fixes` |
| Started by the control plane | `### ✨ Features` | `### 🐛 Bug Fixes` |

The other types are `changed`, `deprecated`, `removed`, `security`, and those of
[Conventional Commits](https://www.conventionalcommits.org). `--breaking` marks a change that people have
to act on.

When you commit from the dashboard, **Add to CHANGELOG.md** adds the commit as an entry.

## Release a version

```bash
controlplane changelog release --dry-run     # see what would change
controlplane changelog release               # the next version, from the entries
controlplane changelog release 2.0.0         # or the one you choose
```

It shows the files, asks, and then:

1. Turns `[Unreleased]` into the version, with its date. Links that compare versions are updated.
2. Writes the version in `pyproject.toml`, `package.json` and `Cargo.toml` at the root of the project, in
   their lock files, and in `__version__` when it said the same. `--no-bump` leaves them.
3. Commits these files, and nothing else. `--no-commit` only changes them.
4. Creates the tag `v<version>`, unless `--no-tag`.

Nothing is pushed: it gives you the commands. If something is wrong, such as a tag that exists or a commit
refused by a hook, the files stay as they were.

The next version follows [Semantic Versioning](https://semver.org): a breaking change gives `2.0.0`, or
`0.3.0` before `1.0.0`. Something new gives `1.3.0`, and the rest `1.2.4`. After a pre-release such as
`1.0.0b2`, it's `1.0.0b3`.

## Publish it

[`controlplane artifacts publish`](ARTIFACTS.md#publish) sends the package. The notes of a GitHub release
are what `CHANGELOG.md` says of the version.
