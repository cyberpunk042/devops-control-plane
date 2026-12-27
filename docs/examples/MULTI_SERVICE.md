# Example: several services

A mono-repo with two Python services, a web client and two Docker Compose stacks.

```text
my-platform/
├── project.yml
├── services/
│   ├── api/            pyproject.toml, uses FastAPI
│   ├── auth/           pyproject.toml
│   └── dashboard/      package.json, uses React
├── infra/
│   ├── gateway/        docker-compose.yml
│   └── monitoring/     docker-compose.yml
└── docs/
```

## project.yml

```yaml
version: 1
name: my-platform
description: Shop platform
repository: github.com/acme/my-platform

domains: [backend, frontend, infrastructure]

modules:
  - name: api
    path: services/api
    domain: backend
    stack: python

  - name: auth
    path: services/auth
    domain: backend
    stack: python

  - name: dashboard
    path: services/dashboard
    domain: frontend
    stack: node

  - name: gateway
    path: infra/gateway
    domain: infrastructure
    stack: docker-compose

  - name: monitoring
    path: infra/monitoring
    domain: infrastructure
    stack: docker-compose

environments:
  - name: dev
    default: true
  - name: staging
  - name: production
```

The stacks are built in: there is nothing else to add. `api` is declared as `python`, and becomes
`python-fastapi` because its dependencies mention FastAPI. `dashboard` becomes `node-react`.

## Work across services

```bash
controlplane detect                    # check the five modules
controlplane run test --dry-run        # see what would run
controlplane run test                  # api, auth and dashboard
controlplane run lint -m api -m auth   # only the Python services
controlplane run build                 # dashboard, gateway and monitoring
controlplane run up -m gateway         # start one Compose stack
```

A module takes part when its stack has the capability:

| Capability | `api`, `auth` | `dashboard` | `gateway`, `monitoring` |
|---|---|---|---|
| `test` | `pytest` | `npm test` | |
| `lint` | `ruff check .` | `npm run lint` | |
| `build` | | `npm run build` | `docker compose build` |
| `up` | | | `docker compose up -d` |

[STACKS.md](../STACKS.md) lists the capabilities of every stack.

## See also

- [project.yml](../CONFIGURATION.md): every setting
- [Vault and secrets](../VAULT.md): one `.env` file for each environment
