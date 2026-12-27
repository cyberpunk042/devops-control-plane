# Documentation sites

Turn folders into a website, and publish it on GitHub Pages.

![Each folder is built by its own builder, then merged and deployed](images/pages.svg)

A site is made of **segments**. Each one is a folder with its own **builder**, so that your guides
can use Docusaurus and your blog Hugo, on the same site.

## Build a site

```bash
controlplane pages builders                         # what is available here
controlplane pages add docs -b mkdocs -s docs       # declare a segment
controlplane pages build docs                       # build it
controlplane pages merge                            # assemble the site
```

The result is in `.pages/_merged/`. In the dashboard, use **Integrations → Pages**: it can also
install a builder, show the build as it runs and preview the result.

## Settings

Segments are kept in `project.yml`:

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

| Key | Meaning |
|---|---|
| `name` | Name of the segment, and of its folder in `.pages/` |
| `source` | Folder with the content |
| `builder` | One of the builders below |
| `path` | Address on the site |
| `config` | Settings of the builder |
| `root_segment` | Under `pages`: the segment to use as home page. Without it, an index page links to each segment |

## Builders

| Builder | Needs | Main settings |
|---|---|---|
| `raw` | Nothing: copies the files | |
| `mkdocs` | MkDocs | `theme`, `site_url`, `repo_url`, `plugins`, `markdown_extensions`, `extra_css`, `extra_javascript` |
| `hugo` | Hugo | `base_url`, `theme`, `menu`, `params` |
| `docusaurus` | Node.js 18 or later | Search, diagrams, maths and other features, chosen in the dashboard |
| `sphinx` | Sphinx | `theme`, `author`, `extensions`, `exclude_patterns` |
| `custom` | Your own command | `build_cmd`, `build_cwd`, `output_dir`, `preview_cmd`, `preview_port`, `env_vars` |

The control plane writes the builder's configuration file for you, in `.pages/<name>/`. Settings it
doesn't know go in a raw override: `mkdocs`, `hugo_extra` or `conf_extra`.

With `docusaurus`, a relative link to another page of the segment goes to that page, and a link to any
other file of the repository opens it on GitHub.

Builds run in stages:

| Builder | Stages |
|---|---|
| `raw` | Copy |
| `mkdocs`, `hugo`, `sphinx`, `custom` | Configure, build |
| `docusaurus` | Copy, convert to MDX, configure, install packages, build |

## Publish

**From GitHub Actions**, on each push to `main`:

```bash
controlplane pages ci
```

This writes `.github/workflows/deploy-pages.yml`. Then choose **GitHub Actions** as the source in the
repository's Pages settings.

The workflow installs the control plane, builds each segment and merges them, so nothing in `.pages/`
needs to be committed. If yours was written by version 0.2.0b2 or earlier, run `controlplane pages ci`
again: it only worked with a committed `.pages/`.

**From your machine:**

```bash
controlplane pages build docs --base-url /my-repo   # once for each segment
controlplane pages merge
controlplane pages deploy
```

`--base-url` is the path of the site: `/my-repo` for `https://me.github.io/my-repo`, or `""` for a
custom domain. Without it, Docusaurus and Hugo sites only work in the dashboard's preview.

> `deploy` replaces the whole `gh-pages` branch. Don't keep anything else there.

Encrypted files and [large files](CONTENT.md#large-files) are not decrypted or downloaded for you:
restore them before building, if the site needs them.

## Files

```text
.pages/                  not committed
├── docs/
│   ├── mkdocs.yml       generated configuration
│   └── build/           built segment
└── _merged/             complete site
    ├── docs/
    └── index.html       generated index
```

## Preview

The dashboard can start the builder's own preview server for up to three segments at once. Stop them
there when you have finished. A built segment is also served at `/pages/site/<segment>/`.

## API

| Request | Purpose |
|---|---|
| `GET /api/pages/segments`, `POST /api/pages/segments` | List or add segments |
| `PUT /api/pages/segments/<name>`, `DELETE /api/pages/segments/<name>` | Change or remove one |
| `GET /api/pages/builders` | Builders and their settings |
| `POST /api/pages/build/<name>`, `POST /api/pages/build-all` | Build |
| `POST /api/pages/build-stream/<name>` | Build with live progress |
| `GET /api/pages/build-status/<name>` | Last build |
| `POST /api/pages/merge`, `POST /api/pages/deploy` | Assemble and publish |
| `POST /api/pages/preview/<name>`, `DELETE /api/pages/preview/<name>` | Start or stop a preview |
| `POST /api/pages/ci` | Write the workflow |

## Add a builder

1. Create `devops_control_plane/core/services/pages_builders/mybuilder.py` with a subclass of
   `PageBuilder`.
2. Implement `info()`, `detect()`, `pipeline_stages()`, `run_stage()` and `output_dir()`.
   `config_schema()` adds settings to the dashboard, and `preview()` a preview server.
3. Add it to `_register_defaults()` in `pages_builders/__init__.py`.

## See also

- [Content](CONTENT.md): the files a site is built from
- [project.yml reference](CONFIGURATION.md): the rest of `project.yml`
