"""Finding the folder that holds a project's code."""

from __future__ import annotations

import pytest

from devops_control_plane.core.config.source_layout import source_dir


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (["src/app.js"], "src"),
        (["src/app.py", "shop/__init__.py"], "src"),
        (["shop/__init__.py", "tests/__init__.py", "web/index.html"], "shop"),
        # Bytecode left behind after a package was renamed
        (["src/core/__pycache__/app.pyc", "shop/__init__.py"], "shop"),
        # Nothing to choose by
        (["shop/__init__.py", "billing/__init__.py"], "src"),
        ([], "src"),
    ],
)
def test_source_dir(tmp_path, files, expected):
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
    assert source_dir(tmp_path) == expected


def test_source_dir_without_a_project():
    assert source_dir(None) == "src"
