# Stacks

A **stack** tells the control plane how to recognise a technology and what it can do with it. The
`python` stack, for example, looks for a `pyproject.toml`, runs `pytest` for tests and `ruff` for
lint.

```bash
controlplane detect             # the stack of each module
controlplane run test --dry-run # the modules it would run in
```

47 stacks are built in: 22 base stacks, and 25 variants for frameworks and kinds of project.

## Languages

| Stack | Recognised by | Capabilities |
|---|---|---|
| `c` | `CMakeLists.txt` or `configure.ac` or `meson.build` | install, build, test, clean, lint, format |
| `cpp` | `CMakeLists.txt` or `Makefile` or `meson.build`, with `CMakeLists.txt` containing `CXX` | install, build, test, clean, lint, format |
| `dotnet` | `Directory.Build.props` or `global.json` or `nuget.config` | install, lint, format, test, build, clean |
| `elixir` | `mix.exs` | install, lint, format, test, build, types |
| `go` | `go.mod` | install, lint, format, test, build, vet |
| `java-gradle` | `build.gradle` or `build.gradle.kts` | install, lint, test, build, clean |
| `java-maven` | `pom.xml` | install, lint, test, build, clean, verify |
| `node` | `package.json` | install, lint, format, test, build |
| `php` | `composer.json` | install, lint, format, test, serve |
| `python` | `pyproject.toml` or `setup.py` or `setup.cfg` or `requirements.txt` or `Pipfile` | install, lint, format, test, types |
| `ruby` | `Gemfile` or `Rakefile` | install, lint, format, test, console |
| `rust` | `Cargo.toml` | install, lint, format, test, build, check |
| `swift` | `Package.swift` | install, build, test, clean, format, lint |
| `typescript` | `tsconfig.json` and `package.json` | install, lint, format, test, build, compile, types |
| `zig` | `build.zig` or `build.zig.zon` | build, test, format, clean |

`c` also accepts a `Makefile`, when no other stack matches.

## Infrastructure

| Stack | Recognised by | Capabilities |
|---|---|---|
| `docker-compose` | `docker-compose.yml` or `docker-compose.yaml` or `compose.yml` or `compose.yaml` | up, down, build, logs, status |
| `kubernetes` | `kustomization.yaml` or `kustomization.yml` or `skaffold.yaml` | lint, apply, diff, status, build, delete |
| `helm` | `Chart.yaml` | install, lint, test, build, status |
| `terraform` | `main.tf` or `terraform.tf` or `versions.tf` | install, lint, format, plan, apply, status |

## Documentation and interfaces

| Stack | Recognised by | Capabilities |
|---|---|---|
| `markdown` | `mkdocs.yml` or `docusaurus.config.js` or `docusaurus.config.ts` | lint, format, build, serve |
| `static-site` | `index.html` | lint, format, test, serve |
| `protobuf` | `buf.yaml` or `buf.gen.yaml` or `buf.work.yaml` | lint, format, build, test |

## Variants

A variant has everything its base stack has, and adds or replaces capabilities. `python-flask`, for
example, is `python` with a `serve` command.

| Variant | Recognised by | Adds |
|---|---|---|
| `dotnet-aspnet` | Declare it yourself | serve |
| `dotnet-blazor` | Declare it yourself | serve |
| `elixir-phoenix` | `mix.exs` containing `phoenix` | serve, migrate, routes |
| `go-cli` | `go.mod` containing `spf13/cobra` | Nothing |
| `go-fiber` | `go.mod` containing `gofiber` | serve |
| `go-gin` | `go.mod` containing `gin-gonic` | serve |
| `go-lib` | Declare it yourself | Nothing |
| `java-gradle-spring` | `build.gradle` containing `spring-boot` | serve, test |
| `java-maven-spring` | `pom.xml` containing `spring-boot` | serve, test |
| `node-express` | `package.json` containing `express` | serve |
| `node-lib` | Declare it yourself | prepublish |
| `node-nextjs` | `next.config.js` or `next.config.mjs` or `next.config.ts` | build, dev, serve |
| `node-react` | `package.json` containing `react` | dev |
| `python-cli` | `pyproject.toml` containing `[project.scripts]` | run |
| `python-django` | `manage.py`, with `manage.py` containing `django` | install, serve, migrate, shell |
| `python-fastapi` | `pyproject.toml` or `requirements.txt` containing `fastapi` | install, serve |
| `python-flask` | `pyproject.toml` or `requirements.txt` containing `flask` | install, serve |
| `python-lib` | Declare it yourself | Nothing |
| `ruby-rails` | `config/routes.rb`, with `Gemfile` containing `rails` | serve, console, migrate |
| `ruby-sinatra` | `Gemfile` containing `sinatra` | serve |
| `rust-actix` | `Cargo.toml` containing `actix-web` | serve |
| `rust-axum` | `Cargo.toml` containing `axum` | serve |
| `rust-cli` | `Cargo.toml` containing `clap` | Nothing |
| `rust-lib` | `Cargo.toml` containing `[lib]` | Nothing |
| `typescript-lib` | Declare it yourself | prepublish |

## How a module gets its stack

![Rules that match are kept, then the declared stack, the priority and the name decide](images/stack-detection.svg)

1. The stack declared in `project.yml` decides, as long as its family matches the files. A declared
   variant is kept. A declared base stack can be refined: `python` becomes `python-flask` when Flask
   is found.
2. Otherwise the highest `priority` wins, then the family in alphabetical order, then variants
   before their base stack.

Files can't tell a library from an application, so declare the `-lib` variants yourself, except
`rust-lib`:

```yaml
modules:
  - name: common
    path: libs/common
    stack: python-lib
```

Detection only reads files. It never changes your project.

## Versions

| Stack | Where the version is read |
|---|---|
| Python | `version` in `pyproject.toml` |
| Node, TypeScript | `version` in `package.json` |
| Go | `go` line of `go.mod`: the version of Go, not of the module |
| Rust | `version` in `Cargo.toml` |
| Elixir | `version` in `mix.exs` |
| Helm | `version` in `Chart.yaml` |

## Add or change a stack

Stacks are part of the package, in
`devops_control_plane/core/data/stacks/<name>/stack.yml`. A project can't bring its own: add yours to
this repository. Each file is loaded without further registration.

```yaml
name: python
description: "Python project"
domain: service

detection:
  files_any_of:
    - pyproject.toml
    - requirements.txt

requires:
  - adapter: python
    min_version: "3.8"

capabilities:
  - name: test
    adapter: shell
    command: "pytest"
    description: "Run tests"
```

| Field | Meaning |
|---|---|
| `name` | Required. The same as the folder |
| `parent` | Base stack, for a variant |
| `domain` | `service`, `library`, `ops` or `docs` |
| `requires` | Tools it needs, for information |

**Detection.** Every rule present must match.

| Field | Matches when |
|---|---|
| `files_any_of` | One of these files exists |
| `files_all_of` | All of these files exist |
| `content_contains` | Each file contains its text |
| `content_any_of` | At least one file contains its text, in any letter case |
| `fallback_files` | One of these exists and no stack matched. For files that are too common, like a `Makefile` |
| `mostly_suffixes` | More than half of the files end this way and no other rule of any stack matched. Images don't count |
| `priority` | Not a rule: the highest wins when several stacks match. `0` by default |

In a variant, `files_any_of` and `content_any_of` replace those of the parent. `files_all_of` and
`content_contains` add to them. A variant without rules of its own is never detected, only declared.

**Capabilities.**

| Field | Meaning |
|---|---|
| `name` | Required. Use the common names, `install`, `lint`, `format`, `test`, `build`, so that one command works across modules |
| `command` | Required. Runs in the module's folder |
| `adapter` | `shell` by default. See [Adapters](ADAPTERS.md) |
| `description` | Shown to people |
| `interactive` | `true` for a server or a console: `run` gives it the terminal, without a time limit |

Then run the detection tests:

```bash
.venv/bin/pytest tests/test_detection.py
```

## See also

- [project.yml reference](CONFIGURATION.md#modules): declare modules
- [Example: several services](examples/MULTI_SERVICE.md)
