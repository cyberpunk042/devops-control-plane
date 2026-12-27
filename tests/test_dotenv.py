"""The .env format, and what must survive a change."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from devops_control_plane.core.services import dotenv
from devops_control_plane.core.services.backup.common import get_enc_key
from devops_control_plane.core.services.secrets import gh_ops
from devops_control_plane.core.services.vault.env_ops import add_keys, create_env, update_key


@pytest.mark.parametrize(("line", "value", "comment"), [
    ("A=1", "1", ""),
    ("A = 1 ", "1", ""),
    ("A=true  # Debug mode", "true", "# Debug mode"),
    ("A=a#b", "a#b", ""),
    ("A=#fff", "#fff", ""),
    ("A=   # nothing", "", "# nothing"),
    ('A="x # y"  # note', "x # y", "# note"),
    ("A='x'", "x", ""),
    ('A="x"y z"', 'x"y z', ""),
    ("A=k  # local-only", "k", "# local-only"),
    ("CONTENT_VAULT_ENC_KEY=k  # Made", "k  # Made", ""),
    ("CONTENT_VAULT_ENC_KEY=k  # local-only", "k", "# local-only"),
    ('CONTENT_VAULT_ENC_KEY="k  # local-only"', "k  # local-only", ""),
])
def test_parse_line(line: str, value: str, comment: str) -> None:
    parsed = dotenv.parse_line(line)
    assert parsed
    assert (parsed.value, parsed.comment) == (value, comment)


@pytest.mark.parametrize("value", ["", "x", "x y", "a#b", "a # b", "a=b", 'x"y z', "it's", 'q" #1'])
def test_a_written_value_is_read_back(value: str) -> None:
    parsed = dotenv.parse_line(dotenv.format_line("A", value))
    assert parsed and parsed.value == value


def test_a_change_keeps_the_rest_of_the_file(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("# ── App ──\nB=1  # local-only\n\n# note\nexport A=2  # why\nC=3\n")
    gh_ops.set_secret(tmp_path, "B", "new", target="local")
    gh_ops.set_secret(tmp_path, "A", "x y", target="local")
    gh_ops.remove_secret(tmp_path, "C", target="local")
    assert env.read_text() == (
        '# ── App ──\nB=new  # local-only\n\n# note\nexport A="x y"  # why\n'
    )


def test_a_new_value_stays_local_only(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("A=1  # local-only\nB=1  # local-only\n")
    update_key(env, "A", "2")
    add_keys(env, [{"key": "B", "value": "2"}])
    assert dotenv.local_only_keys(env) == {"A", "B"}


def test_the_generated_encryption_key_has_no_comment(tmp_path: Path) -> None:
    for n, sections in enumerate((["content_vault"], [])):
        root = tmp_path / str(n)
        root.mkdir()
        create_env(root / ".env", template_sections=sections)
        assert "#" not in get_enc_key(root)
        assert len(get_enc_key(root)) == 44


def test_push_uses_the_environment_and_skips_local_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / ".env").write_text("API_TOKEN=dev\n")
    (tmp_path / ".env.staging").write_text("API_TOKEN=stg  # note\nMY_SECRET=x  # local-only\n")
    calls = []

    def run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "gh":
            calls.append((cmd, kwargs.get("input")))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)  # set by GitHub Actions
    monkeypatch.setattr(gh_ops.shutil, "which", lambda _: "/usr/bin/gh")
    monkeypatch.setattr(gh_ops.subprocess, "run", run)
    gh_ops.push_secrets(
        tmp_path, sync_keys=["API_TOKEN", "MY_SECRET"], env_name="staging", save_to_env=False,
    )
    sent = [c for c in calls if c[0][1] == "secret"]
    assert sent == [(["gh", "secret", "set", "API_TOKEN", "--env", "staging"], "stg")]
