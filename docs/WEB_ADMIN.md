# Web dashboard

A local web page to see and operate your project.

```bash
controlplane web                # http://127.0.0.1:8000
controlplane web --port 9000
controlplane web --mock         # simulate actions
```

If the port is taken, the server uses the next free one from its list and prints it. Press **Ctrl+C**
to stop. If a vault passphrase is in memory, the vault is locked first.

In a checkout of this repository, `./manage.sh web --auto` also restarts the server when you press
**Space**, and stops it with **q**.

> Anyone who can use the dashboard can run commands on your machine. Keep it on `127.0.0.1`, or
> [set a password](#password).

## Password

```bash
controlplane config password            # asks for it
controlplane config password --remove
```

It protects every dashboard you start on this computer, running ones too. Sessions last 30 days, and
changing the password ends them. **Log out** is in the ⚙️ menu. After 5 wrong passwords, an address waits
30 seconds.

- The password is kept hashed in `~/.config/controlplane/`, outside your projects.
- In a container, give it in the `CONTROLPLANE_WEB_PASSWORD` environment variable instead.
- Scripts can send it with each request: `curl -u :password http://127.0.0.1:8000/api/status`.
- The dashboard speaks HTTP, which others on the network can read. To open it to them, put it behind a
  reverse proxy with HTTPS.

## Dashboard

![Dashboard tab: project summary, integration status and toolchain status](images/dashboard.png)

What is ready, what is missing and what needs attention: modules, dependencies, integrations,
installed tools and a project grade.

## Setup

![Setup wizard with its six steps](images/setup.png)

Six steps create or change `project.yml`: Welcome, Modules, Secrets, Content, Integrations and
Review. Nothing is saved before **Finish**. A project without `project.yml` opens here.

## Secrets

![Secrets tab](images/secrets.png)

Variables of each environment, encryption, and GitHub secrets. See [Vault and secrets](VAULT.md).

## Content

![Content tab](images/content.png)

Documents, media, archives and chat, with editing and encryption. See [Content](CONTENT.md).

## Integrations

![Integrations tab](images/integrations.png)

| Card | What you can do |
|---|---|
| Git | Status, commit, [changelog and releases](CHANGELOGS.md), pull, push, log, stash, remotes, `.gitignore` |
| GitHub | Sign in, pull requests, repository settings |
| CI/CD | Runs and workflows, generate workflows |
| Docker | Containers, images, Compose, generate Dockerfiles |
| Kubernetes | Cluster, resources, Helm, generate and apply manifests |
| Terraform | Init, validate, plan, apply, workspaces, generate |
| Scripts | Run the project's scripts and keep their results |
| Pages | Build and publish [documentation sites](PAGES.md) |
| Artifacts | Build and publish release files. See [Artifacts](ARTIFACTS.md) |
| DNS and CDN | Look up records and certificates, generate configuration |

A missing tool can be installed from its card. See [Tool install](TOOL_INSTALL.md).

## DevOps

![DevOps tab](images/devops.png)

The health of the code: security posture, testing, code quality, packages, environments,
documentation, Kubernetes, Terraform, DNS and CDN. **Card Preferences** chooses which cards load
by themselves, on demand or not at all.

## Audit

![Audit tab](images/audit.png)

Complexity and quality scores, dependencies, structure, code health and risks. See
[Audit](AUDIT.md).

## Debugging

![Debugging tab: history of actions and scans](images/debugging.png)

| View | Contents |
|---|---|
| History | Every action and scan, by date or topic |
| Audit Log | Entries of `.state/audit.ndjson` |
| State, Health, Config | What the control plane knows about the project |
| Commands | Run a capability, such as `test`, in your modules. It shows the commands first, and asks |
| Traces | Recorded sequences of actions |
| Mediator | Internal cache and refresh activity |

**Commands** runs one thing at a time, and stops a command after 5 minutes, like `controlplane run`,
unless `project.yml` gives [another limit](CONFIGURATION.md#time-limit).
Servers and consoles, such as `serve`, need a terminal: the card gives the command to type there.
`controlplane web --mock` starts a dashboard that only simulates.

## How it is built

The dashboard is a Flask application with one page. It uses plain JavaScript, with no build step.

```text
devops_control_plane/ui/web/
├── server.py              application and registration of routes
├── routes/<domain>/       API of each domain, under /api
├── static/css/admin.css   styles
└── templates/
    ├── dashboard.html     the page, which includes the rest
    ├── partials/          HTML of each tab
    └── scripts/<domain>/  JavaScript of each tab
```

Three rules keep it maintainable:

1. **No business logic in templates or routes.** They call `core/services/`, like the command line.
2. **One package of routes per domain.**
3. **Files in `scripts/` share one scope.** They are JavaScript with an `.html` extension, included
   in the page by Jinja2. Prefix names with their domain, and aim for less than 700 lines in new files.

The page receives updates from the server through one event stream, `GET /api/events`.

[The web package](../devops_control_plane/ui/web/README.md) and the README of each folder give the
details.

## See also

- [Architecture](ARCHITECTURE.md): where the dashboard fits
- [project.yml reference](CONFIGURATION.md#dashboard-server): port, host and log file
