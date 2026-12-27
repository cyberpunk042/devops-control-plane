# Development

Work on the control plane itself.

## Set up

You need Python 3.11 or later and Git. Node.js, Hugo or MkDocs are only needed to try their site
builders.

```bash
git clone https://github.com/cyberpunk042/devops-control-plane.git
cd devops-control-plane
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
make check
```

`-e` runs the code from your checkout, so changes apply at once.

## Everyday commands

| Command | Purpose |
|---|---|
| `make check` | Lint, types and tests, like CI |
| `make lint`, `make types`, `make test` | One of them |
| `make test-cov` | Tests with coverage |
| `make format` | Format the code |
| `./manage.sh` | `controlplane menu`, for this checkout |
| `./manage.sh web --auto` | Dashboard. **Space** restarts it after a change to Python code, **q** stops it |

## Where things are

| What | Where |
|---|---|
| Command line | `devops_control_plane/main.py` and `devops_control_plane/ui/cli/` |
| Dashboard | `devops_control_plane/ui/web/` |
| Business logic | `devops_control_plane/core/services/` |
| Data models | `devops_control_plane/core/models/` |
| Execution of `run` | `devops_control_plane/core/engine/` and `devops_control_plane/adapters/` |
| Stacks | `devops_control_plane/core/data/stacks/` |
| Tests | `tests/` |

[Architecture](ARCHITECTURE.md) explains how they fit together.

## Tests

```bash
make test
.venv/bin/pytest tests/test_vault.py
.venv/bin/pytest -k "detection and variant"
```

`tests/` has one file or more for each domain, for example `test_docker_generate.py` or
`test_k8s_validate.py`. `tests/integration/` covers whole scenarios, and `tests/tool_install/` the
installation recipes.

A change in behaviour comes with a test. Tests must not depend on the tools installed on your
machine, on the network or on your settings.

## Style

- **Ruff** checks the code, with the rules in `ruff.toml`. Lines have at most 99 characters.
- **mypy** checks the types, with the settings in `pyproject.toml`.
- Docstrings follow the Google style.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org):

  ```text
  feat(pages): add a preview for Sphinx
  fix(vault): keep the file when encryption fails
  docs: explain environments
  ```

## Add a feature

**A command.** Write the logic in `core/services/<domain>/`. Add a Click group in
`ui/cli/<domain>/`, register it in `main.py`, and test both.

**A dashboard page or card.** Add a route in `ui/web/routes/<domain>/` that calls the service, and
register its blueprint in `ui/web/server.py`. Add the HTML in `templates/partials/` and the
JavaScript in `templates/scripts/<domain>/`. See [Web dashboard](WEB_ADMIN.md#how-it-is-built).

**A stack, an adapter, a site builder or an installable tool.** See [Stacks](STACKS.md#add-or-change-a-stack),
[Adapters](ADAPTERS.md), [Documentation sites](PAGES.md#add-a-builder) and [Tool install](TOOL_INSTALL.md#in-the-code).

Keep one rule in mind: interfaces only parse input and show results. If the command line and the
dashboard would both need some code, it belongs in `core/services/`.

## Decisions

Decisions that aren't obvious are recorded in `docs/adr/`, one numbered file each with its context,
the decision and its consequences. [ADR-001](adr/001-python-version.md) is an example.

## Before a pull request

1. `make check` passes.
2. The documentation matches the change. [Writing documentation](README.md#writing-documentation) has the rules.
3. `CHANGELOG.md` has a line under **Unreleased**, if users will notice.

To publish a version, see [Releasing](RELEASING.md).
