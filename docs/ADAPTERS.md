# Adapters

An **adapter** runs actions with one kind of tool. When you use `controlplane run`, the engine sends
each `Action` to the `AdapterRegistry`, which passes it to the right adapter and collects a
`Receipt`.

![Load, detect, plan, execute through an adapter, then record the receipts](images/run-flow.svg)

Adapters are for `controlplane run`. The other features, such as Docker or Kubernetes, call their
tools from `core/services/`.

Adapters **never raise exceptions**. All failures are captured in the `Receipt`.

## Built-in Adapters

| Adapter | Module | Tool | Description |
|---|---|---|---|
| `shell` | `devops_control_plane.adapters.shell.command` | `sh` | Execute arbitrary shell commands |
| `filesystem` | `devops_control_plane.adapters.shell.filesystem` | — | File and directory operations |
| `git` | `devops_control_plane.adapters.vcs.git` | `git` | Version control operations (status, commit, push, pull, log, branch, diff) |
| `docker` | `devops_control_plane.adapters.containers.docker` | `docker` | Container and Docker Compose operations (ps, images, build, up, down, logs) |
| `python` | `devops_control_plane.adapters.languages.python` | `python3` | Python toolchain (version, run, venv, pip install) |
| `node` | `devops_control_plane.adapters.languages.node` | `node` | Node.js toolchain (version, run, install, npm scripts) with auto-detect for npm/yarn/pnpm |

They are registered in `devops_control_plane/core/use_cases/run.py`. The `is_available()` method of
each adapter checks that its tool is installed.

## The Adapter Protocol

Every adapter extends the `Adapter` ABC from `devops_control_plane/adapters/base.py`:

```python
import shutil

from devops_control_plane.adapters.base import Adapter, ExecutionContext
from devops_control_plane.core.models.action import Receipt


class MyAdapter(Adapter):
    """Custom adapter implementation."""

    @property
    def name(self) -> str:
        return "my-adapter"

    def is_available(self) -> bool:
        """Check if the underlying tool exists."""
        return shutil.which("my-tool") is not None

    def validate(self, context: ExecutionContext) -> tuple[bool, str]:
        """Validate the action before execution."""
        command = context.action.params.get("command", "")
        if not command:
            return False, "Missing required param: 'command'"
        return True, ""

    def execute(self, context: ExecutionContext) -> Receipt:
        """Execute the action. NEVER raise — capture errors in Receipt."""
        try:
            result = do_something(context.action.params)
            return Receipt.success(
                adapter=self.name,
                action_id=context.action.id,
                output=result,
            )
        except Exception as e:
            return Receipt.failure(
                adapter=self.name,
                action_id=context.action.id,
                error=str(e),
            )
```

### Required Methods

| Method | Purpose |
|---|---|
| `name` (property) | Unique identifier, matches `adapter:` field in stack capabilities |
| `is_available()` | Quick check if the tool exists (e.g., `shutil.which("git")`) |
| `validate(context)` | Pre-flight validation, returns `(ok, error_message)` |
| `execute(context)` | Run the action, return a `Receipt` |

## ExecutionContext

The context object passed to `validate()` and `execute()`:

| Field | Type | Description |
|---|---|---|
| `action` | `Action` | The action to execute (contains `id`, `adapter`, `params`) |
| `project_root` | `str` | Absolute path to project root |
| `environment` | `str` | Target environment name (e.g., "dev") |
| `module_path` | `str | None` | Relative path to the module |
| `dry_run` | `bool` | If True, validate but don't execute |
| `params` | `dict` | Same as `action.params` (convenience shortcut) |
| `working_dir` | `str` (property) | Resolved `project_root/module_path` |

## Receipt

Actions return a `Receipt` with the result:

```python
# Success
Receipt.success(adapter="git", action_id="...", output="branch=main, dirty=False")

# Failure (NEVER raise — use this instead)
Receipt.failure(adapter="git", action_id="...", error="not a git repository")

# Skip (e.g., dry run)
Receipt.skip(adapter="git", action_id="...", reason="dry run")
```

Receipt fields: `status` ("ok" | "failed" | "skipped"), `output`, `error`,
`duration_ms`, `metadata`, `started_at`, `ended_at`.

## Registering an Adapter

Register your adapter with the `AdapterRegistry`:

```python
from devops_control_plane.adapters.registry import AdapterRegistry

registry = AdapterRegistry()
registry.register(MyAdapter())

# The adapter is selected when action.adapter == "my-adapter"
```

To make it available to `controlplane run`, add it in `devops_control_plane/core/use_cases/run.py`.

In a stack definition, reference your adapter by name:

```yaml
capabilities:
  - name: deploy
    adapter: my-adapter       # Matches MyAdapter.name
    command: "deploy --env $DCP_ENV"
```

`DCP_ENV` holds the environment chosen with `controlplane run --env`, or the project's default one.

## Stack Capability Compatibility

All built-in adapters support a **raw command fallback**: if the action's
`params` contain a `command` key (as stack capabilities do), the adapter
will execute that command string directly via `subprocess`. This means you
can reference any adapter in a stack capability without needing structured
`operation` params — the adapter handles both patterns.

## Circuit Breaker Integration

An `AdapterRegistry` created with `circuit_breakers=CircuitBreakerRegistry()` stops calling an adapter
after 5 failures in a row, and tries again after 30 seconds. In between, it returns a failed receipt.

`controlplane run` doesn't use one: each run is a new process, and a failure in one module doesn't
stop the others.

## Testing Adapters

Use mock mode or direct instantiation:

```python
from devops_control_plane.adapters.registry import AdapterRegistry
from devops_control_plane.core.models.action import Action

def test_my_adapter():
    adapter = MyAdapter()
    registry = AdapterRegistry()
    registry.register(adapter)

    action = Action(
        id="test-1",
        adapter="my-adapter",
        capability="test",
        params={"command": "echo hello"},
    )

    receipt = registry.execute_action(
        action, project_root="/tmp", environment="dev",
    )
    assert receipt.ok
```

For mock mode testing:

```python
registry = AdapterRegistry(mock_mode=True)
# All actions return success without executing
```
