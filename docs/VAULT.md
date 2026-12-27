# Vault and secrets

Encrypt your `.env` files, switch between environments and send secrets to GitHub.

![Locking encrypts .env into .env.vault, unlocking restores it](images/vault.svg)

## In the dashboard

Open the **Secrets** tab.

![Secrets tab: vault bar, environments, then the variables grouped by section](images/secrets.png)

| Action | What happens |
|---|---|
| **Lock** | Asks for a passphrase of your choice, writes `.env.vault`, then erases `.env` |
| **Unlock** | Restores `.env` with the same passphrase |
| Edit a value | Changes the `.env` file. The values of secrets are masked until you show them |
| Environment names | Choose which environment's file you see. To make one active, use **DevOps → Environment** |

The server keeps the passphrase in memory after you lock or unlock. The vault then locks by itself
after 30 minutes without activity, and when the server stops.

> There is no way to recover a lost passphrase. Keep it in a password manager.

## On the command line

```bash
controlplane vault detect                # find secret files in the project
controlplane vault keys                  # list the variables, with masked values
controlplane vault add-key NAME VALUE    # add a variable to .env
controlplane vault lock .env             # encrypt it, asks for the passphrase
controlplane vault status .env           # locked or not
controlplane vault unlock .env           # restore it
```

To back up your secrets or move them to another machine, copy `.env.vault`: it is encrypted, and
opens with the same passphrase.

`controlplane vault export .env` saves a copy with a different password, in `.env.export.json`.
`controlplane vault import .env.export.json` restores it. It shows which variables change, and asks
before it replaces a file.

## Environments

With several `environments` in `project.yml`, each one has its own file:

| File | Role |
|---|---|
| `.env` | The active environment, the file your applications read |
| `.env.<name>` | The values of one environment, such as `.env.staging` |
| `.env.active` | The name of the active environment |

```bash
controlplane vault activate staging
controlplane vault activate development
```

Switching saves `.env` under the name of the active environment, then copies the new one over it. In
the dashboard, use **DevOps → Environment**.

No change is lost on the way:

- On the first switch, `.env` has no known name yet. It is saved as the default environment of
  `project.yml` if that file doesn't exist, otherwise as `.env.backup`.
- If both `.env` and `.env.<name>` changed since the last switch, the newest is used and the other is
  kept in `.env.<name>.backup`.

> **Version 0.2.0b1 doesn't have these protections.** Copy `.env` to `.env.<name>` yourself before
> switching, and unlock from the dashboard: `vault unlock` doesn't work there.

## GitHub secrets

These need the [GitHub CLI](https://cli.github.com), signed in with `gh auth login`.

```bash
controlplane secrets status
controlplane secrets set API_TOKEN "value" --target both      # .env and GitHub
controlplane secrets set API_TOKEN "value" -t github -e staging
controlplane secrets list
controlplane secrets generate --type password -l 32
```

GitHub never returns the value of a secret, so values go from your machine to GitHub only.

## Security

| Property | Value |
|---|---|
| Encryption | AES-256-GCM, which also detects changes to the file |
| Key | PBKDF2-SHA256 from your passphrase: 100,000 iterations, 600,000 for exports |
| Random values | 16-byte salt and 12-byte IV, new for each lock |
| Erasing | The original is overwritten 3 times, then deleted |
| Passphrase | In the server's memory only, never written to disk |
| Wrong passphrases | 3 failures wait 30 seconds, 6 wait 5 minutes, 10 wait 15 minutes |

On SSDs and on file systems that copy on write, overwriting can't guarantee that the old data is
gone. If a secret has leaked, change it.

## API

All paths start with `/api/vault`.

| Request | Purpose |
|---|---|
| `GET /api/vault/status` | Locked or not, and the auto-lock delay |
| `POST /api/vault/lock`, `POST /api/vault/unlock` | Body: `{"passphrase": "..."}` |
| `POST /api/vault/register` | Give the passphrase without locking, to allow auto-lock |
| `POST /api/vault/auto-lock` | Change the delay. `0` disables it |
| `GET /api/vault/keys` | Variables with masked values |
| `POST /api/vault/add-keys`, `POST /api/vault/update-key`, `POST /api/vault/delete-key` | Edit variables |
| `GET /api/vault/active-env`, `POST /api/vault/activate-env` | Environments |
| `POST /api/vault/export`, `POST /api/vault/import` | Portable copies |

Add `?env=<name>` to work on `.env.<name>`.

## See also

- [Content](CONTENT.md): encrypt documents and media, in another format
- [project.yml reference](CONFIGURATION.md#environments): declare environments
