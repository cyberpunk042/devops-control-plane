# Artifacts

An artifact is what your project builds to distribute: a package, a container image, a bundle. The
dashboard's **Integrations → Artifacts** card and the command line do the same things.

## Build

```bash
controlplane artifacts detect             # what this project can build
controlplane artifacts add pip-package    # one of those, added to project.yml
controlplane artifacts build              # all targets, or the ones you name
controlplane artifacts list               # with their last build
```

For anything else, say how to build it:

```bash
controlplane artifacts add bundle --builder script --command ./bundle.sh --output dist/
```

The builders are `makefile`, `pip`, `script`, `docker`, `npm`, `cargo`, `go`, `maven`, `gradle`, `dotnet`,
`mix` and `gem`.

`controlplane artifacts remove <name>` takes a target out of `project.yml`. What it built stays.

## Publish

```bash
controlplane artifacts publish pip-package                  # where it can go
controlplane artifacts publish pip-package --to testpypi
```

It shows the files and the version, and asks before publishing. All files of the output folder go, older
versions too: empty it before building, or choose with `--file`.

| Destination | Needs |
|---|---|
| `github-release` | The [GitHub CLI](https://cli.github.com), signed in. Creates and pushes the tag, unless it exists |
| `pypi`, `testpypi` | `twine`, and `PYPI_TOKEN` or `TEST_PYPI_TOKEN` |
| `npm` | `npm`, and `NPM_TOKEN` or a signed in `npm` |
| `crates-io` | `cargo`, and `CARGO_REGISTRY_TOKEN` or a signed in `cargo` |
| `rubygems` | `gem`, and `GEM_HOST_API_KEY` or a signed in `gem` |

Tokens come from the environment, or from the project's `.env`.

- `npm` and `cargo` pack the sources themselves, whatever was built. `cargo` refuses changes that aren't
  committed, and a crate with `publish = false` is refused.
- Only the gems of the version are published, unless you choose with `--file`. If RubyGems asks for a
  one-time code, give it in `GEM_HOST_OTP_CODE`, or use a key that doesn't need one.
- The notes of a GitHub release are what [`CHANGELOG.md`](CHANGELOGS.md) says of the version, or else the
  commits since the last one. `--notes` replaces them.
