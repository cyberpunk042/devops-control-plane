# Content

Browse, edit, encrypt and optimise the documents and media of a project.

![Content tab showing a document, its outline and the actions available on it](images/content.png)

## Folders

The tab shows the folders listed in `project.yml`:

```yaml
content_folders: [docs, media]
```

Without this setting, it shows those that exist among `docs`, `content`, `media`, `assets` and
`archive`. **Show All Folders** opens the rest of the project.

## Views

| View | Purpose |
|---|---|
| **Docs** | Files as a list, with an outline and a glossary beside them |
| **Media** | Images, video and audio as a gallery |
| **Archive** | Backups of a folder, kept in its `.backup/` folder |
| **Chat** | Discussion threads that can point to files, commits and runs |

Text and Markdown files can be edited in place. Images, video, audio and PDF files are shown.
In a preview, paths to other files of the project become links.

## Backups

The **Archive** view makes and restores them, and so does the command line:

```bash
controlplane backup create docs docs/guides docs/index.md     # kept in docs/.backup/
controlplane backup list docs
controlplane backup restore docs/.backup/<name>.tar.gz --dry-run
controlplane backup restore docs/.backup/<name>.tar.gz docs/guides
```

`restore` shows which files are new and which would be replaced, and asks before it replaces any.
`--keep-existing` only adds the missing ones. `--decrypt` and `--encrypt` change the files on the way.
Emptying the folder first is only in the dashboard.

## Encryption

Each file is encrypted on its own, and gets the `.enc` extension.

```bash
controlplane content encrypt docs/contract.pdf   # asks for a passphrase
controlplane content inspect docs/contract.pdf.enc
controlplane content decrypt docs/contract.pdf.enc
```

The dashboard uses the key in `CONTENT_VAULT_ENC_KEY`, in your `.env` file, and offers to create it.

| Property | Value |
|---|---|
| Encryption | AES-256-GCM |
| Key | PBKDF2-SHA256, 480,000 iterations |
| Check | SHA-256 of the original, verified after decryption |

> The file's name and type stay readable in the encrypted file. Only its content is hidden.

The layout of an encrypted file is:

```text
COVAULT_v1 | name length (2) | name | type length (2) | type | sha256 (32) | salt (16) | iv (12) | tag (16) | data
```

## Optimisation

Files uploaded in the dashboard are optimised. On the command line:

```bash
controlplane content optimize media/banner.jpg
```

| Type | Result |
|---|---|
| Images above 100 KB | WebP, at most 2048 pixels on the longest side |
| Video above 10 MB | H.264, at most 1080p. Needs `ffmpeg` |
| Text above 100 KB | gzip |

## Large files

After optimisation, files above 2 MB go to a `.large/` folder that Git ignores, and can be
uploaded to a GitHub release named `content-vault`. This needs the [GitHub CLI](https://cli.github.com).

```bash
controlplane content release list        # files in the release
controlplane content release inventory   # compare with your copy
controlplane content release restore     # download the missing ones
```

## Smart folders

A smart folder gathers files from several places, for example every `README.md` next to the code:

```yaml
smart_folders:
  - name: code-docs
    label: Code documentation
    target: docs
    sources:
      - path: services/
        pattern: "**/README.md"
```

The files stay where they are, grouped by module. A [site segment](PAGES.md) can include them.

## API

All paths start with `/api/content`.

| Purpose | Requests |
|---|---|
| Read | `GET /api/content/list`, `GET /api/content/folders`, `GET /api/content/all-folders`, `GET /api/content/preview`, `GET /api/content/metadata`, `GET /api/content/download` |
| Navigate | `GET /api/content/outline`, `GET /api/content/glossary`, `GET /api/content/peek-refs` |
| Change | `POST /api/content/save`, `POST /api/content/upload`, `POST /api/content/rename`, `POST /api/content/move`, `POST /api/content/delete`, `POST /api/content/create-folder` |
| Encrypt | `POST /api/content/encrypt`, `POST /api/content/decrypt`, `GET /api/content/enc-key-status`, `POST /api/content/setup-enc-key` |
| Optimise | `GET /api/content/optimize-status`, `POST /api/content/optimize-cancel` |
| Large files | `GET /api/content/release-status`, `GET /api/content/release-inventory`, `POST /api/content/restore-large` |
| Smart folders | `GET /api/smart-folders`, `GET /api/smart-folders/discover`, `GET /api/smart-folders/<name>/tree` |

## See also

- [Vault and secrets](VAULT.md): protect `.env` files, with another format
- [Documentation sites](PAGES.md): publish these folders as a site
