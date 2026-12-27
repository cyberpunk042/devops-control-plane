"""
The secret scan leaves made-up values out, and nothing else.
"""

from __future__ import annotations

import pytest
from click.testing import CliRunner

from devops_control_plane.core.services.security.posture import security_posture
from devops_control_plane.core.services.security.scan import scan_secrets
from devops_control_plane.main import cli

REAL_KEY = "AKIA" + "Q3ZK7WNB2XH5TJRM"
HEADER = "-----BEGIN " + "RSA PRIVATE KEY-----"
BODY = "MIIEowIBAAKCAQEAq3Zk7WnB2xH5tJrM9sLd4vYp8cGf1uEo6iTb0aRw/Kh+NgQz"


def _scan(root, text: str, name: str = "tests/test_x.py") -> tuple[int, int]:
    """(findings, examples) for a file with this text."""
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    result = scan_secrets(root)
    assert result["summary"]["total"] == len(result["findings"])
    return len(result["findings"]), result["summary"]["examples"]


@pytest.mark.parametrize("text", [
    "key = 'AKIAIOSFODNN7EXAMPLE'",
    "token = 'ghp_" + "1234567890abcdefABCDEF1234567890abcd'",
    "token = 'ghp_" + "x" * 36 + "'",
    "jwt = 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyMTIzIn0." + "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c'",
    f"text = '{HEADER}\\nMIIE...'",
    f"MARKER = '{HEADER}'\n" + "\n" * 8 + BODY,
    "password = 'changeme'",
])
def test_made_up_values(tmp_path, text):
    assert _scan(tmp_path, text) == (0, 1)


@pytest.mark.parametrize("text", [
    f"key = '{REAL_KEY}'",
    f"{HEADER}\n{BODY}\n",
    f"{HEADER}\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,0A1B\n\n{BODY}\n",
    f"key = '{HEADER}\\n{BODY}\\n'",
    "password = 'hunter2-hunter2'",
    # An example on the line doesn't hide what is next to it
    f"keys = ['AKIAIOSFODNN7EXAMPLE', '{REAL_KEY}']",
    f"password = 'changeme'; key = '{REAL_KEY}'",
])
def test_real_ones_are_found_in_tests_too(tmp_path, text):
    assert _scan(tmp_path, text) == (1, 0)


@pytest.mark.parametrize("text", [
    """echo "Confirm the password:" 10 68 "x\"""",
    """assert "root_password:" in html, "the body must send the field\"""",
    """PASSWORD="{root_password}\"""",
    """PASSWORD="${ROOT_PASSWORD}\"""",
])
def test_no_password_in_there(tmp_path, text):
    assert _scan(tmp_path, text) == (0, 0)


def test_examples_are_told_and_dont_count(tmp_path):
    _scan(tmp_path, "a = 'AKIAIOSFODNN7EXAMPLE'\nb = 'AKIAIOSFODNN7EXAMPLE'\n")
    (tmp_path / "project.yml").write_text("name: x\n")
    result = CliRunner().invoke(
        cli, ["--config", str(tmp_path / "project.yml"), "security", "scan"],
    )
    assert "No secrets found" in result.output
    assert "Example values, not counted: 2 line(s)" in result.output
    [check] = [c for c in security_posture(tmp_path)["checks"] if c["name"] == "Secret scanning"]
    assert check["passed"]
