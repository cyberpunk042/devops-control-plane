# Quick start

From installation to a first command across your project.

## 1. Install

You need Python 3.11 or later on Linux, macOS or WSL.

```bash
uv tool install "devops-control-plane[web]"
```

Without [uv](https://docs.astral.sh/uv/), use pip in a separate environment:

```bash
python3 -m venv ~/.venvs/controlplane
~/.venvs/controlplane/bin/pip install "devops-control-plane[web]"
```

Check it:

```bash
controlplane --version
```

## 2. Set up your project

In your project's folder:

```bash
controlplane init
```

It lists the modules it finds, asks for a name, and writes `project.yml`. `--dry-run` only shows what it
would write, and `--yes` doesn't ask. An existing file is never replaced.

The [project.yml reference](CONFIGURATION.md) describes every setting. Check the file with
`controlplane config check`.

<details>
<summary>With the dashboard</summary>

```bash
controlplane web
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Without a `project.yml`, the dashboard starts on **Setup**:

![Setup wizard, first step: name, description, repository, domains and environments](images/setup.png)

1. **Welcome**: name the project and list its environments.
2. **Modules**: select **Auto-Detect Modules**. The modules found are added to the ones you listed
   yourself. Remove those you don't want to manage.
3. **Secrets, Content, Integrations**: optional, you can come back later.
4. **Review**: select **Finish** to write `project.yml`.

Nothing is saved before **Finish**.

</details>

## 3. See what was recognised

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

The name in brackets is the module's [stack](STACKS.md). It decides which commands the module can run.

## 4. Run something

```bash
controlplane run test --dry-run      # show the plan
controlplane run test                # run it in every module that has tests
controlplane run lint -m api -m web  # only in these modules
```

`run serve` starts the development server of one module, and runs until you press Ctrl+C.

`--mock` simulates success without running anything:

```console
$ controlplane run test --mock

⚡ [mock] test — acme-shop
   Modules: 5 | Actions: 3

   ✓ api
   ✓ worker
   ✓ web

   Result: 3/3 succeeded
```

Three of the five modules have a `test` action, so three actions run.

## 5. Look closer

```bash
controlplane status            # modules, environments, last operation
controlplane security scan     # secrets written in the code
controlplane testing status    # test frameworks and files
controlplane docker status     # Docker files and containers
```

Most commands accept `--json` after the command: `controlplane status --json`.

## Next

- [Web dashboard](WEB_ADMIN.md): what each tab does
- [project.yml](CONFIGURATION.md): all the settings
- [Vault and secrets](VAULT.md): protect your `.env` files
- [Documentation sites](PAGES.md): publish your docs
- [Development](DEVELOPMENT.md): work on the control plane itself
