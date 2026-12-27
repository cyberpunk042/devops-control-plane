# Example: this repository

The control plane is described by its own [project.yml](../../project.yml), so you can try it on
itself.

```bash
git clone https://github.com/cyberpunk042/devops-control-plane.git
cd devops-control-plane
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"

.venv/bin/controlplane detect
.venv/bin/controlplane run lint
.venv/bin/controlplane web
```

It shows:

- **Several modules** in one Python package, each with its own folder and domain
- **Declared variants**: `python-lib` can't be guessed from files, so `project.yml` names it
- **Smart folders**: the `README.md` files next to the code become one documentation tree
- **A documentation site**: the `docs/` folder is published with the `docusaurus` builder

To test a change, prefer `make check`: it runs the same checks as CI. See
[DEVELOPMENT.md](../DEVELOPMENT.md).
