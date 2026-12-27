# project.yml

`project.yml` describes your project. It sits in the project's main folder, and commands find it from
any subfolder. `controlplane init` and the dashboard's **Setup** tab write it, and you can edit it by hand.

```bash
controlplane config check
```

## Example

```yaml
version: 1
name: acme-shop
description: Example online shop
repository: github.com/acme/acme-shop

domains: [service, ops, docs]

modules:
  - name: api
    path: services/api
    domain: service
    stack: python-flask
    description: Orders and catalogue API
  - name: web
    path: web
    stack: node-react
  - name: deploy
    path: infra/k8s
    domain: ops
    stack: kubernetes

environments:
  - name: development
    default: true
  - name: staging
  - name: production

content_folders: [docs, media]
```

Only `name` is required.

## Project

| Key | Default | Meaning |
|---|---|---|
| `version` | `1` | Version of the file format |
| `name` | required | Project name |
| `description` | empty | One line shown in the dashboard |
| `repository` | empty | For example `github.com/acme/acme-shop` |
| `domains` | `[service]` | Names used to group modules, as a list of words |

## Modules

A module is a folder with its own technology.

| Key | Default | Meaning |
|---|---|---|
| `name` | required | Used by `controlplane run -m <name>` |
| `path` | required | Folder, relative to `project.yml` |
| `stack` | detected | A name from the [stack list](STACKS.md). Declare it when files can't tell, for example for a library |
| `domain` | `service` | One of your `domains` |
| `description` | empty | Free text |

```bash
controlplane config module add services/api
controlplane config module remove api
```

`add` recognises the stack, unless you give it with `--stack`. Both change only the lines of that module:
your comments and layout stay. No folder is touched.

The dashboard can add version decisions to a module: `version_strategy` (`latest` or
`compatibility`), `version_note`, `version_plan` and `deferral`.

## Environments

| Key | Default | Meaning |
|---|---|---|
| `name` | required | For example `staging` |
| `description` | empty | Free text |
| `default` | `false` | The environment used when none is chosen |

```bash
controlplane config env add staging
controlplane config env add production --default
controlplane config env remove staging      # its .env files stay
```

With two or more environments, the Secrets tab works with one file each: `.env.staging`,
`.env.production`. See [Vault and secrets](VAULT.md#environments).

## Time limit

Commands started by `controlplane run`, or by the dashboard's Commands card, are stopped after 5 minutes.
To change it, in seconds, or `0` for no limit:

```yaml
run:
  timeout: 1800
```

`controlplane run build --timeout 3600` changes it once. Servers and consoles have no limit.

## Dashboard server

```yaml
web:
  port: 8000
  fallback_ports: [8001, 8002, 8080, 8888, 9000]
  host: 127.0.0.1
  log_file: .state/web.log
```

These are the defaults. If the port is taken, the server tries the fallback ports in order.
`controlplane web --port` and `--host` override them.

> The dashboard can run commands. Keep `host` on `127.0.0.1`, or [set a password](WEB_ADMIN.md#password).

The dashboard refuses requests that come from another website. It answers to `localhost`, to IP
addresses and to the name in `host`. To open it under another name, such as behind a reverse proxy or
as a service in Kubernetes, allow that name and restart:

```yaml
web:
  allowed_hosts: [dashboard.example.internal]
```

## Artifacts

```yaml
artifacts:
  targets:
    - name: bundle
      builder: script
      build_cmd: ./bundle.sh
      output_dir: dist/
```

`controlplane artifacts add` writes it. See [Artifacts](ARTIFACTS.md).

## Content

```yaml
content_folders: [docs, media]

smart_folders:
  - name: code-docs
    label: Code documentation
    target: code-docs
    sources:
      - path: services/
        pattern: "**/README.md"
```

- `content_folders`: folders shown in the Content tab. By default, those that exist among `docs`,
  `content`, `media`, `assets` and `archive`.
- `smart_folders`: a virtual folder that gathers matching files from several places. See
  [Content](CONTENT.md#smart-folders).

## Documentation sites

```yaml
pages:
  deploy_branch: gh-pages
  segments:
    - name: docs
      source: docs
      builder: mkdocs
      path: /docs
      config:
        theme: material
```

See [Documentation sites](PAGES.md).

## Links

```yaml
external:
  ci: github-actions
  registry: ghcr.io/acme
  monitoring: https://status.example.com
  extra:
    wiki: https://wiki.example.com
```

For information only.

## Files the control plane creates

| Path | Contents | Commit it? |
|---|---|---|
| `project.yml` | This configuration | Yes |
| `.state/` | Last results, audit log, caches | No |
| `.ledger/` | Working copy of the shared history branch | No |
| `.pages/` | Site builds | No |
| `.artifacts/` | Results of artifact builds | No |
| `*.vault` | Encrypted secret files | Your choice: unreadable without the passphrase |
| `.env.active` | Name of the active environment | No |

`.state/` and `.artifacts/` ignore themselves. The `.env` files written by the control plane are added to `.gitignore`, unless
a rule covers them already.

What you save in the dashboard only changes the values concerned in `project.yml`: your comments and
layout stay. YAML aliases (`*name`) are the exception. A file that uses them may be written again, and then
only keeps the comments at its top.
