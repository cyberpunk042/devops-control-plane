"""What to do without a project.yml must be a command that exists."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from devops_control_plane.core.config.loader import ConfigError, load_project
from devops_control_plane.core.use_cases import status
from devops_control_plane.main import cli


def test_hints_name_a_real_command(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(status, "find_project_file", lambda *_: None)
    monkeypatch.setattr(
        "devops_control_plane.core.config.loader.find_project_file", lambda *_: None,
    )
    with pytest.raises(ConfigError) as error:
        load_project()

    for message in (str(error.value), status.get_status().error):
        command = re.search(r"'controlplane (\w+)'", message)
        assert command and command[1] in cli.commands, message
