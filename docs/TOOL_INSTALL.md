# Tool install

Install the command-line tools a project needs, such as `kubectl`, `terraform` or `trivy`, in a way
that fits your system.

![Detect, resolve, plan, run and verify. On failure, choose a remedy and retry](images/tool-install.svg)

## In the dashboard

Missing tools have an **Install** button, for example in the Dashboard's **Toolchain Status**. You see
the plan before it runs, then each step as it happens. If a step fails, the dashboard explains the
error and suggests remedies.

## On the command line

```bash
controlplane audit install --list             # every tool, by category
controlplane audit install kubectl --dry-run  # show the plan
controlplane audit install kubectl            # run it
controlplane audit plans                      # plans that stopped before the end
controlplane audit resume PLAN_ID
```

> Some steps run as administrator and ask for your password. Read the plan first. In scripts, set the
> `SUDO_PASSWORD` environment variable rather than using `--sudo-password`, which stays in your
> shell's history.

## How it works

1. **Detect.** System, distribution, processor, package managers, network and hardware.
2. **Resolve.** Each tool has a **recipe** with several methods, such as `apt`, `brew`, `pip`, a
   download or a build from source. The best one available here is chosen, with its dependencies.
   Some recipes ask you to choose, for example between versions.
3. **Plan.** The steps are ordered by dependency and rated by risk.
4. **Run.** Progress is saved in `.state/`, so a plan can resume after a restart.
5. **Verify.** The tool must answer with its version.

When a step fails, the error is compared with known causes: a missing library, an old compiler, a
full disk, a refused permission. Each cause has its remedies, and you choose which one to apply.

## Tool sheets

[tool_install/tools/](tool_install/tools/) has a sheet for each tool studied in depth: its methods, its
dependencies and how its failures are handled.

## In the code

`devops_control_plane/core/services/tool_install/`:

| Folder | Role |
|---|---|
| `detection/` | What this machine is and has |
| `resolver/` | From a tool to a plan |
| `domain/` | Ordering, risk, rollback, error analysis. No side effects |
| `execution/` | Steps, downloads, backups, saved plans |
| `orchestration/` | The whole sequence, with live progress |
| `data/recipes/` | Recipes, by category |
| `data/remediation_handlers/` | Remedies by installation method |
| `data/tool_failure_handlers/` | Remedies for one tool |

To add a tool, add its recipe to the right category in `data/recipes/`, then run:

```bash
.venv/bin/pytest tests/tool_install tests/test_remediation_coverage.py
```

[tool_install/README.md](../devops_control_plane/core/services/tool_install/README.md) and the README
of each folder explain the formats.

## API

| Request | Purpose |
|---|---|
| `POST /api/audit/install-plan` | Make a plan |
| `POST /api/audit/install-plan/execute` | Run it, with live progress |
| `GET /api/audit/install-plan/pending`, `POST /api/audit/install-plan/resume` | Continue a plan |
| `POST /api/audit/install-plan/cancel` | Stop one |
| `POST /api/audit/remediate` | Apply a remedy |
| `GET /api/tools/status` | Installed and missing tools |

## See also

- [AUDIT.md](AUDIT.md): where missing tools are found
- [STACKS.md](STACKS.md): the tools each stack uses
