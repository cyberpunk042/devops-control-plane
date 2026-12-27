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

Tokens come from the environment, or from the project's `.env`.
