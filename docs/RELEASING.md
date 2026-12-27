# Releasing

How to publish the package to [PyPI](https://pypi.org), so that `uv` and `pip` can install it by name.

## Once: let GitHub publish to PyPI

The workflow uses PyPI's trusted publishing, so there is no token to store.

1. Sign in to PyPI and open **Your account → Publishing**.
2. Add a pending publisher for GitHub:

   | Field | Value |
   |---|---|
   | PyPI project name | `devops-control-plane` |
   | Owner | `cyberpunk042` |
   | Repository | `devops-control-plane` |
   | Workflow | `release.yml` |
   | Environment | `pypi` |

3. In the GitHub repository, open **Settings → Environments** and create `pypi`. Add yourself as a
   required reviewer to approve each publication.

## Each release

1. On a branch, set the version and date it in `CHANGELOG.md`. This changes `pyproject.toml` and
   `devops_control_plane/__init__.py` too, and commits the three. Betas end in `b1`, `b2`, and so on:

   ```bash
   controlplane changelog release 0.2.0b1 --no-tag
   ```

2. Merge the branch to `main`.
3. Tag the merge commit. This starts the publication:

   ```bash
   git tag v0.2.0b1 && git push origin v0.2.0b1
   ```

PyPI never accepts the same version twice, even after deleting it. To fix a release, publish a new one.

## Installing a beta

`pip` and `uv` skip betas by default once a stable version exists. To ask for one:

```bash
uv tool install --prerelease allow "devops-control-plane[web]"
pip install --pre "devops-control-plane[web]"
```

## Checking a build locally

```bash
uv build
scripts/check-package.sh dist/*.whl
```
