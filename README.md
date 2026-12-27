# DevOps Control Plane

**One place to see, run and set up everything in a software project.**

[![PyPI](https://img.shields.io/pypi/v/devops-control-plane?include_prereleases)](https://pypi.org/project/devops-control-plane/)
[![CI](https://github.com/cyberpunk042/devops-control-plane/actions/workflows/ci.yml/badge.svg)](https://github.com/cyberpunk042/devops-control-plane/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/cyberpunk042/devops-control-plane/blob/main/LICENSE)

Point it at a project, from a single service to a mono-repo. It recognises the technologies in each
module, then lets you test, build, audit, document and deploy them from a local web dashboard or the
command line.

![The dashboard: modules, integration status and installed tools of a project](https://raw.githubusercontent.com/cyberpunk042/devops-control-plane/main/docs/images/dashboard.png)

> **Beta.** Commands and configuration can still change between versions.

## Install

You need Python 3.11 or later on Linux, macOS or WSL. [uv](https://docs.astral.sh/uv/) installs it as
a standalone tool:

```bash
uv tool install "devops-control-plane[web]"
```

`[web]` adds the dashboard. Leave it out for the command line only.

<details>
<summary>With pip</summary>

Use a separate environment, so that its dependencies stay apart from your project's:

```bash
python3 -m venv ~/.venvs/controlplane
~/.venvs/controlplane/bin/pip install "devops-control-plane[web]"
```

The command is then `~/.venvs/controlplane/bin/controlplane`.

</details>

## Get started

In your project's folder:

```bash
controlplane init
```

It finds your modules and, once you agree, writes a `project.yml`, the file that describes your
project. Every command then works:

```console
$ controlplane detect

🔍 Detection: acme-shop
   Stacks loaded: 47
   Modules: 5/5 detected

   ✓ api [python-flask] v1.4.0 (python)  → services/api
   ✓ worker [go] v1.22 (go)  → services/worker
   ✓ web [node-react] v2.1.0 (javascript)  → web
   ✓ deploy [kubernetes] (yaml)  → infra/k8s
   ✓ docs [markdown]  → docs
```

One command then runs the right tool in every module: `pytest` for Python, `go test` for Go,
`npm test` for Node.

```bash
controlplane run test --dry-run   # show what would run
controlplane run test             # run it
```

`controlplane menu` lists every command, to choose instead of remembering. `controlplane web` starts the
dashboard on <http://127.0.0.1:8000>. Its **Setup** tab can also create or
change `project.yml`.

The [quick start](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/QUICKSTART.md) goes through this step by step.

> The dashboard can run commands on your machine. It listens on `127.0.0.1` only. Before you open it to
> a network, set a password with `controlplane config password` and use HTTPS.

## What it does

| | |
|---|---|
| **Recognise** | 47 built-in stacks: Python, Node, TypeScript, Go, Rust, Java, .NET, Ruby, PHP, Docker Compose, Kubernetes, Terraform, Helm and more |
| **Run** | Test, lint, format, build and other actions across modules, with a dry run and a record of each action |
| **Audit** | Dependencies, code health, repository history, risks and import graph, with complexity and quality scores |
| **Protect** | Encrypt `.env` files and documents with AES-256-GCM, switch environments, sync secrets to GitHub |
| **Integrate** | Git, GitHub, CI/CD, Docker, Kubernetes, Terraform and DNS |
| **Generate** | Dockerfiles, Compose files, Kubernetes manifests, Terraform, CI workflows, `.gitignore`, test templates |
| **Publish** | Documentation sites with Docusaurus, MkDocs, Hugo, Sphinx, plain files or your own command |
| **Equip** | Install missing tools with a plan for your system, and suggested remedies when a step fails |

<table>
<tr>
<td width="50%"><img src="https://raw.githubusercontent.com/cyberpunk042/devops-control-plane/main/docs/images/audit.png" alt="Audit tab with complexity and quality scores"><br><b>Audit</b>: scores, dependencies, structure and risks</td>
<td width="50%"><img src="https://raw.githubusercontent.com/cyberpunk042/devops-control-plane/main/docs/images/devops.png" alt="DevOps tab with security, testing and code quality cards"><br><b>DevOps</b>: security, tests, quality, packages</td>
</tr>
<tr>
<td><img src="https://raw.githubusercontent.com/cyberpunk042/devops-control-plane/main/docs/images/integrations.png" alt="Integrations tab with Git, GitHub, CI/CD and Docker cards"><br><b>Integrations</b>: Git, GitHub, CI/CD, Docker, Kubernetes</td>
<td><img src="https://raw.githubusercontent.com/cyberpunk042/devops-control-plane/main/docs/images/secrets.png" alt="Secrets tab with the environment variables of a project"><br><b>Secrets</b>: environments, encryption, GitHub sync</td>
</tr>
</table>

## How it works

![Three interfaces call the core services, which read project.yml, write .state and call your tools](https://raw.githubusercontent.com/cyberpunk042/devops-control-plane/main/docs/images/overview.svg)

It uses the tools you already have, such as `git`, `docker` and `pytest`. Your settings stay in
`project.yml`, and its working data in `.state/`, which git ignores.

## Commands

| Purpose | Commands |
|---|---|
| Project | `init` `detect` `status` `run` `health` `config` `menu` `web` |
| Code | `testing` `quality` `packages` `security` `audit` `metrics` `posture` |
| Delivery | `git` `changelog` `artifacts` `ci` `docker` `k8s` `terraform` `dns` `infra` |
| Secrets and files | `vault` `secrets` `content` `backup` |
| Documentation | `docs` `pages` |
| Automation | `scripts` |

`controlplane <command> --help` explains each one. Many accept `--json` for use in scripts.

## Documentation

| Start | Use | Understand and extend |
|---|---|---|
| [Quick start](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/QUICKSTART.md) | [Web dashboard](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/WEB_ADMIN.md) | [Architecture](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/ARCHITECTURE.md) |
| [project.yml](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/CONFIGURATION.md) | [Vault and secrets](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/VAULT.md) | [Design](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/DESIGN.md) |
| [Stacks](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/STACKS.md) | [Content](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/CONTENT.md) | [Adapters](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/ADAPTERS.md) |
| [Example: several services](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/examples/MULTI_SERVICE.md) | [Documentation sites](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/PAGES.md) | [Development](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/DEVELOPMENT.md) |
| | [Releases](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/CHANGELOGS.md), [audit](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/AUDIT.md) and [tool install](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/TOOL_INSTALL.md) | [Changelog](https://github.com/cyberpunk042/devops-control-plane/blob/main/CHANGELOG.md) |

## Contribute

```bash
git clone https://github.com/cyberpunk042/devops-control-plane.git
cd devops-control-plane
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
make check      # lint, types and tests
./manage.sh     # the menu, for this checkout
```

See the [development guide](https://github.com/cyberpunk042/devops-control-plane/blob/main/docs/DEVELOPMENT.md).

## License

[MIT](https://github.com/cyberpunk042/devops-control-plane/blob/main/LICENSE)
