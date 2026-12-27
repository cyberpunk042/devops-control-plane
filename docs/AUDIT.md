# Audit

Understand a project's technologies, structure, health and risks. The audit is in the dashboard's
**Audit** tab.

![Audit tab: complexity and quality scores, then system, dependencies and structure](images/audit.png)

## Layers

![L0 detection and L1 classification load with the tab, L2 deep analysis runs on demand](images/audit-layers.svg)

| Card | Layer | What it shows |
|---|---|---|
| System Profile | L0 | System, hardware, installed tools |
| Dependencies & Libraries | L1 | Declared packages, by ecosystem and purpose |
| Structure & Modules | L1 | Components, entry points, infrastructure |
| Clients & Services | L1 | Databases, APIs and services the code connects to |
| Code Health | L2 | Complexity, nesting, documentation and naming, file by file |
| Repo Health | L2 | Commits, branches, size and history |
| Risks & Issues | L2 | Findings by severity, from secrets to missing safeguards |
| Import Graph & Coupling | L2 | How modules depend on each other |

L2 cards run when you ask, because they read the code. **Enrich** adds their results to the scores.

## Scores

Both scores go from 1 to 10. Each one is a weighted average that the card shows in full.

**Complexity**: how much there is to manage. High isn't bad.

| Factor | Weight |
|---|---|
| Ecosystems in use | 25% |
| Dependencies | 20% |
| Modules | 15% |
| Infrastructure layers | 15% |
| External services | 15% |
| Links between ecosystems | 10% |

**Quality**: how well it is looked after.

| Factor | Before L2 | With L2 |
|---|---|---|
| Documentation | 20% | 15% |
| Testing | 20% | 15% |
| Tooling: lint, format, types | 20% | 15% |
| Security tooling | 20% | 10% |
| Structure | 20% | 10% |
| Code health | | 15% |
| Risks | | 15% |
| Repository health | | 5% |

The score history is kept in `.state/audit_scores.json`, to show the trend.

## Findings

Open a card for the details. To dismiss a false positive, select it and explain why: this adds a
comment to the line in your code, so that the decision is visible to everyone.

A result can be **saved** to the project's shared history, a separate Git branch, or discarded.

## On the command line

The `audit` command [installs tools](TOOL_INSTALL.md). For checks in a terminal or in CI, use:

```bash
controlplane security scan        # secrets written in the code
controlplane security posture     # security score
controlplane quality check        # linters, types and formatting
controlplane testing coverage
controlplane packages audit       # known vulnerabilities
```

## API

| Request | Purpose |
|---|---|
| `GET /api/audit/system`, `GET /api/audit/dependencies`, `GET /api/audit/structure`, `GET /api/audit/clients` | L0 and L1 |
| `GET /api/audit/code-health`, `GET /api/audit/repo`, `GET /api/audit/risks`, `GET /api/audit/structure-analysis` | L2 |
| `GET /api/audit/scores`, `GET /api/audit/scores/enriched`, `GET /api/audit/scores/history` | Scores |
| `POST /api/audit/scan`, `GET /api/audit/scan/<task_id>` | Run a scan in the background |
| `GET /api/audits/pending`, `POST /api/audits/save`, `POST /api/audits/discard`, `GET /api/audits/saved` | Saved results |

## In the code

`devops_control_plane/core/services/audit/`:

| Files | Role |
|---|---|
| `l0_*.py`, `l1_*.py`, `l2_*.py` | The layers |
| `parsers/` | One parser for each family of languages |
| `catalog.py` | Known libraries and their purpose |
| `scoring.py` | Factors and weights |
| `models.py` | Shape of the results |

[The audit package](../devops_control_plane/core/services/audit/README.md) gives the details. The
original [design](AUDIT_ARCHITECTURE.md) and [plan](AUDIT_PLAN.md) are kept as historical documents.
