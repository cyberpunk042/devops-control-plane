# Architecture

How the control plane is organised, how data flows, and where to find the code.

![Interfaces call the core services, which read project.yml, write .state and call your tools](images/overview.svg)

## Layers

| Layer | Where | Role |
|---|---|---|
| **Interfaces** | `ui/cli/` with its menu, `ui/web/` | Read the input, call a service, show the result |
| **Services** | `core/services/` | All the business logic, one package for each domain |
| **Use cases and engine** | `core/use_cases/`, `core/engine/` | Detection, status and `run` |
| **Adapters** | `adapters/` | Run the actions of `run` with a tool |
| **Foundations** | `core/models/`, `core/config/`, `core/persistence/`, `core/reliability/`, `core/observability/` | Data models, configuration, state, retries, health |

Two rules hold them together:

- **Dependencies point inwards.** Interfaces call services. Services never import from `ui/`.
- **One implementation.** The command line and the dashboard call the same functions, so they give the
  same answers.

A feature that has to change three layers at once is a sign that its logic is in the wrong place.

## What happens in `controlplane run`

![Load, detect, plan, execute, record](images/run-flow.svg)

1. **Load** `project.yml` and the built-in stacks.
2. **Detect** the stack of each module.
3. **Plan** one action for each module whose stack has the capability.
4. **Execute** each action through its adapter, in the module's folder. The adapter returns a
   `Receipt`, and never raises an exception.
5. **Record** the results in `.state/current.json` and `.state/audit.ndjson`.

A failure in one module doesn't stop the others. The code starts in
`devops_control_plane/core/use_cases/run.py`.

## Other features

Docker, Kubernetes, Git, audit and the rest don't go through the engine. The interface calls the
domain's service, which runs the tool itself and returns plain data:

```text
controlplane docker status  ─┐
                             ├─>  core/services/docker/  ─>  docker
GET /api/docker/status      ─┘
```

In the dashboard, a **mediator** (`core/services/mediator/`) keeps results in memory, refreshes them
when files change, and tells the page through an event stream.

## Data

| Path | Contents |
|---|---|
| `project.yml` | The description of the project. See the [project.yml reference](CONFIGURATION.md) |
| `.state/current.json` | Last detection and last run |
| `.state/audit.ndjson` | Every action, one JSON object per line, only added to |
| `.state/` (the rest) | Caches, scores, saved installation plans, server log |
| `.ledger/` | Working copy of a separate Git branch for shared history and chat |
| `.pages/` | Site builds |

`.state/` can be deleted: it is created again. You lose the history and any saved plans.

## Source tree

```text
devops_control_plane/
├── main.py              command line entry point
├── core/
│   ├── models/          Project, Module, Stack, Action, Receipt, ProjectState
│   ├── config/          loading of project.yml and stacks
│   ├── data/            stacks, templates and catalogues
│   ├── services/        business logic, by domain
│   ├── use_cases/       detect, run, status, config check
│   ├── engine/          planning and execution of run
│   ├── persistence/     state file and audit log
│   ├── reliability/     circuit breaker and retry queue
│   └── observability/   health, metrics and logging
├── adapters/            shell, filesystem, git, docker, python, node, mock
└── ui/
    ├── cli/             one package for each command group
    └── web/             Flask application, see WEB_ADMIN.md
```

Outside the package: `tests/`, `docs/`, `scripts/`, and `manage.sh` for a checkout.

The main domains in `core/services/`:

| Domain | Packages |
|---|---|
| Understand | `audit`, `metrics`, `system_posture`, `quality`, `testing`, `security` |
| Operate | `git`, `ci`, `docker`, `k8s`, `terraform`, `dns`, `env`, `packages_svc`, `scripts` |
| Protect | `vault`, `secrets`, `content`, `backup` |
| Publish | `docs_svc`, `pages`, `pages_builders`, `artifacts`, `changelog` |
| Set up | `wizard`, `generators`, `tool_install` |
| Record | `ledger`, `trace`, `chat`, `timeline`, `events`, `mediator` |

[Core services](../devops_control_plane/core/services/README.md) describes them, and most
packages have their own README.

## Security

- The dashboard listens on `127.0.0.1`. A [password](WEB_ADMIN.md#password) is optional, and needed to open it to a network.
- Secrets are encrypted with AES-256-GCM. Passphrases stay in memory. See [Vault and secrets](VAULT.md).
- Lists of variables show masked values, on the command line and in the dashboard.
- Markdown is cleaned of scripts before the dashboard shows it, as files can come from anyone.

## Technology

| Part | Choice |
|---|---|
| Language | Python 3.11 or later |
| Command line | Click |
| Dashboard | Flask, Jinja2 and plain JavaScript, with no build step |
| Models | Pydantic 2 |
| Encryption | `cryptography` |
| Checks | Ruff, mypy, pytest, GitHub Actions |
| Package | Hatchling, published on PyPI from GitHub Actions |

## See also

- [Design](DESIGN.md): why it is built this way
- [Adapters](ADAPTERS.md) and [Stacks](STACKS.md): extend `run`
- [Web dashboard](WEB_ADMIN.md): inside the dashboard
